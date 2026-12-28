"""SUNSEE v3.0 Closed-Loop Meeting Recorder & AI Minutes Engine.
Solves all 3 consumer meeting requirements:
1. Silero VAD Smart Breath Segmentation: cuts naturally on speaker pauses (>=0.52s) instead of
   chopping sentences mid-word, using the user's interval (5s/10s/15s/30s) as max_speech_duration fallback.
2. Windows System Audio Loopback (WASAPI via PyAudioWPatch): captures remote participants in
   Tencent Meeting / Feishu / Zoom / WeChat calls even on headphones, labeling [我] vs [对方].
3. Automatic Local Persistence: saves every sentence & AI summary incrementally to <BASE_DIR>/meetings/*.json
   so zero notes are ever lost on close or crash.
"""
from __future__ import annotations

import datetime
import json
import os
import tempfile
import logging
from pathlib import Path
import sys
import threading
import time
from typing import Callable

import httpx
import numpy as np
import sounddevice as sd
from PySide6.QtCore import QObject, Signal, Slot
import sherpa_onnx

from asr_engine import AudioCaptureManager, LocalSenseVoiceEngine
from llm_refiner import TextRefiner

try:
    if sys.platform == "win32":
        import pyaudiowpatch as _pyaudio_wp
    else:
        _pyaudio_wp = None
except Exception:
    _pyaudio_wp = None


MINUTES_SYSTEM_PROMPT = """你是一位干练、克制的专业会议秘书。请根据以下会议转写记录，整理出一份清晰、准确、可直接发给团队的中文会议纪要。

输出要求（使用简洁 Markdown）：
## 会议摘要
用 2-4 句话概括核心议题与整体结论。

## 关键结论与要点
- 用项目符号列出讨论的核心观点、数据或已达成的决策（建议用“主题：内容”格式，不要编造原文没有的内容）。

## 待办事项
- 列出后续需要跟进的任务；如果原文提到了负责人或时间点，一并写明。如果没有明确待办，写“- 暂无明确待办”。

注意：
1. 自动忽略口水词、重复口误和寒暄；
2. 保持事实严谨，绝不凭空杜撰；
3. 直接输出纪要正文，不要加多余开场白。"""


def _resample_to_16k(mono: np.ndarray, src_rate: int) -> np.ndarray:
    if src_rate == 16000 or mono.size == 0:
        return mono
    if src_rate == 48000:
        n = (mono.size // 3) * 3
        return mono[:n].reshape(-1, 3).mean(axis=1).astype(np.float32)
    if src_rate == 96000:
        n = (mono.size // 6) * 6
        return mono[:n].reshape(-1, 6).mean(axis=1).astype(np.float32)
    if src_rate == 32000:
        n = (mono.size // 2) * 2
        return mono[:n].reshape(-1, 2).mean(axis=1).astype(np.float32)
    out_len = max(1, int(round(mono.size * 16000.0 / float(src_rate))))
    x_old = np.linspace(0.0, 1.0, num=mono.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=out_len, endpoint=False)
    return np.interp(x_new, x_old, mono).astype(np.float32)


class _VadChannelBuffer:
    """Feeds 16kHz float32 audio into Silero VAD (or energy fallback) to yield complete natural sentences."""

    def __init__(self, vad_model_path: Path | None, max_speech_sec: float = 10.0):
        self.vad_model_path = vad_model_path
        self.max_speech_sec = max(4.0, float(max_speech_sec))
        self._rem = np.zeros(0, dtype=np.float32)
        self._vad: sherpa_onnx.VoiceActivityDetector | None = None
        self._fallback_buf: list[np.ndarray] = []
        self._fallback_dur = 0.0
        self._rebuild_vad()

    def _rebuild_vad(self) -> None:
        if self.vad_model_path is None or not self.vad_model_path.exists():
            self._vad = None
            return
        cfg = sherpa_onnx.VadModelConfig()
        cfg.silero_vad.model = str(self.vad_model_path)
        cfg.silero_vad.threshold = 0.38
        cfg.silero_vad.min_silence_duration = 0.52
        cfg.silero_vad.min_speech_duration = 0.22
        cfg.silero_vad.max_speech_duration = self.max_speech_sec
        cfg.sample_rate = 16000
        self._vad = sherpa_onnx.VoiceActivityDetector(cfg, buffer_size_in_seconds=90)

    def set_max_speech_sec(self, sec: float) -> None:
        new_val = max(4.0, float(sec))
        if abs(new_val - self.max_speech_sec) > 0.5:
            self.max_speech_sec = new_val
            if self._vad is not None and not self._vad.is_speech_detected():
                self._rebuild_vad()

    def reset(self) -> None:
        self._rem = np.zeros(0, dtype=np.float32)
        self._fallback_buf.clear()
        self._fallback_dur = 0.0
        if self._vad is not None:
            self._vad.reset()

    def push_and_pop(self, samples_16k: np.ndarray) -> list[np.ndarray]:
        out: list[np.ndarray] = []
        if samples_16k.size == 0:
            return out

        if self._vad is None:
            self._fallback_buf.append(samples_16k)
            self._fallback_dur += samples_16k.size / 16000.0
            if self._fallback_dur >= self.max_speech_sec:
                out.append(np.concatenate(self._fallback_buf))
                self._fallback_buf.clear()
                self._fallback_dur = 0.0
            return out

        buf = np.concatenate((self._rem, samples_16k)) if self._rem.size else samples_16k
        win = 512
        idx = 0
        while idx + win <= buf.size:
            self._vad.accept_waveform(buf[idx : idx + win].tolist())
            idx += win
            while not self._vad.empty():
                seg = np.array(self._vad.front.samples, dtype=np.float32)
                self._vad.pop()
                if seg.size >= int(16000 * 0.25):
                    out.append(seg)
        self._rem = buf[idx:].copy()
        return out

    def flush_all(self) -> list[np.ndarray]:
        out: list[np.ndarray] = []
        if self._vad is None:
            if self._fallback_buf:
                out.append(np.concatenate(self._fallback_buf))
                self._fallback_buf.clear()
                self._fallback_dur = 0.0
            return out

        if self._rem.size > 0:
            padded = np.pad(self._rem, (0, max(0, 512 - self._rem.size)))
            self._vad.accept_waveform(padded[:512].tolist())
            self._rem = np.zeros(0, dtype=np.float32)
        self._vad.flush()
        while not self._vad.empty():
            seg = np.array(self._vad.front.samples, dtype=np.float32)
            self._vad.pop()
            if seg.size >= int(16000 * 0.25):
                out.append(seg)
        return out


class _SystemLoopbackStream:
    """Captures Windows WASAPI default speaker/headphone loopback audio into 16kHz float32 chunks."""

    def __init__(self, on_samples_16k: Callable[[np.ndarray], None]):
        self.on_samples_16k = on_samples_16k
        self._pa = None
        self._stream = None
        self._running = False
        self.device_name = ""

    @staticmethod
    def _mac_device():
        try:
            for index, device in enumerate(sd.query_devices()):
                if device["name"] == "BlackHole 2ch" and device["max_input_channels"] >= 2:
                    return index, int(device["default_samplerate"])
        except sd.PortAudioError:
            return None
        return None

    @staticmethod
    def is_supported() -> bool:
        if sys.platform == "darwin":
            return _SystemLoopbackStream._mac_device() is not None
        return _pyaudio_wp is not None

    def start(self) -> bool:
        if sys.platform == "darwin" and not self._running:
            device = self._mac_device()
            if device is None:
                return False
            index, rate = device

            def capture(data, frames, timing, status):
                self.on_samples_16k(_resample_to_16k(data.mean(axis=1), rate))

            try:
                self._stream = sd.InputStream(device=index, channels=2, dtype="float32",
                                              samplerate=rate, blocksize=rate // 50, callback=capture)
                self._stream.start()
                self._running = True
                return True
            except (sd.PortAudioError, ValueError):
                self.stop()
                return False
        if _pyaudio_wp is None or self._running:
            return self._running
        try:
            self._pa = _pyaudio_wp.PyAudio()
            lb = self._pa.get_default_wasapi_loopback()
            src_rate = int(lb.get("defaultSampleRate", 48000))
            channels = max(1, int(lb.get("maxInputChannels", 2)))
            self.device_name = str(lb.get("name", "系统扬声器")).replace("[Loopback]", "").strip()

            def _cb(in_data, frame_count, time_info, status):
                if self._running and in_data:
                    arr = np.frombuffer(in_data, dtype=np.float32)
                    if channels > 1 and arr.size >= channels:
                        n = (arr.size // channels) * channels
                        mono = arr[:n].reshape(-1, channels).mean(axis=1)
                    else:
                        mono = arr.copy()
                    s16 = _resample_to_16k(mono, src_rate)
                    self.on_samples_16k(s16)
                return (None, _pyaudio_wp.paContinue)

            frames_per_buf = max(512, int(src_rate * 0.05))
            self._stream = self._pa.open(
                format=_pyaudio_wp.paFloat32,
                channels=channels,
                rate=src_rate,
                input=True,
                input_device_index=int(lb["index"]),
                frames_per_buffer=frames_per_buf,
                stream_callback=_cb,
            )
            self._running = True
            self._stream.start_stream()
            logging.info("System loopback started on %s (%d Hz, %d ch)", self.device_name, src_rate, channels)
            return True
        except Exception as exc:
            logging.warning("System loopback unavailable: %s", exc)
            self.stop()
            return False

    def stop(self) -> None:
        self._running = False
        if self._stream is not None:
            try:
                if self._pa is not None:
                    self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        if self._pa is not None:
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None


def _atomic_save(path: Path, payload: dict) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        with temp.open("w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _summarize(text: str, request: Callable[[str, str], str]) -> str:
    limit = 24000
    while len(text) > limit:
        notes = []
        start = 0
        while start < len(text):
            end = min(start + limit, len(text))
            if end < len(text):
                boundary = text.rfind("\n", start + limit // 2, end)
                if boundary >= 0:
                    end = boundary + 1
            notes.append(request("提炼本段会议记录，保留人名、数据、决策、改口、待办和期限，控制在2000字内。", text[start:end]))
            start = end
        merged = "\n\n".join(notes)
        if len(merged) >= len(text):
            raise ValueError("分段摘要过长，请更换模型重试")
        text = merged
    return request(MINUTES_SYSTEM_PROMPT, text)


class MeetingRecorder(QObject):
    _summary_finished = Signal(int, str, bool, str)
    save_failed = Signal()
    loopback_failed = Signal()
    chunk_added = Signal(str, str, str)   # (timestamp HH:MM:SS, speaker ""|"我"|"对方", text)
    state_changed = Signal(str)           # idle | recording | paused | summarizing
    elapsed_updated = Signal(int)         # seconds elapsed
    minutes_ready = Signal(bool, str)     # (ok, markdown_or_error)
    archives_changed = Signal()           # emitted whenever saved meeting list updates

    def __init__(
        self,
        base_dir: Path,
        audio: AudioCaptureManager,
        asr: LocalSenseVoiceEngine,
        refiner: TextRefiner,
        get_cfg: Callable[[], dict],
    ):
        super().__init__()
        self._summary_id = 0
        self._summary_pending = False
        self._summary_finished.connect(self._finish_summary)
        self._saving = threading.RLock()
        self._save_error = False
        self.base_dir = base_dir
        self.meetings_dir = base_dir / "meetings"
        self.meetings_dir.mkdir(parents=True, exist_ok=True)

        self.audio = audio
        self.asr = asr
        self.refiner = refiner
        self.get_cfg = get_cfg

        self._lock = threading.Lock()
        self._mic_raw_q: list[np.ndarray] = []
        self._sys_raw_q: list[np.ndarray] = []

        self._interval_sec = 10
        self._loopback_enabled = _SystemLoopbackStream.is_supported()

        self._mic_vad = _VadChannelBuffer(self.asr.vad_path, self._interval_sec)
        self._sys_vad = _VadChannelBuffer(self.asr.vad_path, self._interval_sec)
        self._loopback = _SystemLoopbackStream(self._on_sys_audio_block)

        self._state = "idle"
        self._elapsed_sec = 0.0
        self._worker_thread: threading.Thread | None = None
        self._stop_evt = threading.Event()

        self.session_id: str = ""
        self.started_at_str: str = ""
        self.title: str = ""
        # Each entry: (ts, speaker, text)
        self.entries: list[tuple[str, str, str]] = []
        self.minutes_text: str = ""

    @staticmethod
    def is_loopback_supported() -> bool:
        return _SystemLoopbackStream.is_supported()

    def set_loopback_enabled(self, enabled: bool) -> None:
        self._loopback_enabled = bool(enabled) and _SystemLoopbackStream.is_supported()
        if self._state == "recording":
            if self._loopback_enabled:
                self._start_loopback()
            else:
                self._loopback.stop()

    def _start_loopback(self) -> None:
        if not self._loopback.start():
            self._loopback_enabled = False
            self.loopback_failed.emit()

    def is_loopback_enabled(self) -> bool:
        return self._loopback_enabled

    def set_interval(self, seconds: int) -> None:
        self._interval_sec = max(5, min(60, int(seconds)))
        self._mic_vad.set_max_speech_sec(self._interval_sec)
        self._sys_vad.set_max_speech_sec(self._interval_sec)

    def get_interval(self) -> int:
        return self._interval_sec

    def get_state(self) -> str:
        if self._summary_pending and self._state == "idle":
            return "summarizing"
        return self._state

    def _on_mic_audio_block(self, mono: np.ndarray) -> None:
        with self._lock:
            if self._state == "recording":
                self._mic_raw_q.append(mono)

    def _on_sys_audio_block(self, mono_16k: np.ndarray) -> None:
        with self._lock:
            if self._state == "recording" and self._loopback_enabled:
                self._sys_raw_q.append(mono_16k)

    def start(self, clear_previous: bool = False) -> None:
        if self.get_state() in ("recording", "summarizing"):
            return
        if clear_previous or self._state == "idle" or not self.session_id:
            self._summary_pending = False
            self._summary_id += 1
            now = datetime.datetime.now()
            self.session_id = now.strftime("%Y%m%d_%H%M%S_%f")
            self.started_at_str = now.strftime("%Y-%m-%d %H:%M")
            self.title = ""
            self.entries.clear()
            self.minutes_text = ""
            self._elapsed_sec = 0.0
            self._mic_vad.reset()
            self._sys_vad.reset()

        with self._lock:
            self._mic_raw_q.clear()
            self._sys_raw_q.clear()

        self._state = "recording"
        self._stop_evt.clear()
        self.audio.set_meeting_sink(self._on_mic_audio_block)
        if self._loopback_enabled:
            self._start_loopback()
        self.state_changed.emit("recording")

        if self._worker_thread is None or not self._worker_thread.is_alive():
            self._worker_thread = threading.Thread(target=self._run_loop, daemon=True)
            self._worker_thread.start()

    def pause(self) -> None:
        if self._state != "recording":
            return
        self.audio.set_meeting_sink(None)
        self._loopback.stop()
        self._join_worker()
        self._drain_queues(flush_all=True)
        self._state = "paused"
        self._persist_session()
        self.state_changed.emit("paused")

    def resume(self) -> None:
        if self._state != "paused":
            return
        self.start(clear_previous=False)

    def stop(self) -> None:
        if self._state == "idle":
            return
        was_recording = self._state == "recording"
        self.audio.set_meeting_sink(None)
        self._loopback.stop()
        self._join_worker()
        if was_recording:
            self._drain_queues(flush_all=True)
        self._state = "idle"
        self._persist_session()
        self.state_changed.emit(self.get_state())

    def _join_worker(self) -> None:
        self._stop_evt.set()
        if self._worker_thread:
            self._worker_thread.join()

    def _run_loop(self) -> None:
        last_tick = time.monotonic()
        while not self._stop_evt.wait(0.18):
            now = time.monotonic()
            if self._state == "recording":
                self._elapsed_sec += now - last_tick
                self.elapsed_updated.emit(int(self._elapsed_sec))
                self._drain_queues(flush_all=False)
            last_tick = now

    def _drain_queues(self, flush_all: bool = False) -> None:
        with self._lock:
            mic_blocks = list(self._mic_raw_q)
            sys_blocks = list(self._sys_raw_q)
            self._mic_raw_q.clear()
            self._sys_raw_q.clear()

        dual_mode = self._loopback_enabled
        mic_label = "我" if dual_mode else ""

        if mic_blocks:
            segs = self._mic_vad.push_and_pop(np.concatenate(mic_blocks))
            for seg in segs:
                self._transcribe_segment(seg, mic_label)
        if sys_blocks:
            segs = self._sys_vad.push_and_pop(np.concatenate(sys_blocks))
            for seg in segs:
                self._transcribe_segment(seg, "对方")

        if flush_all:
            for seg in self._mic_vad.flush_all():
                self._transcribe_segment(seg, mic_label)
            for seg in self._sys_vad.flush_all():
                self._transcribe_segment(seg, "对方")

    def _transcribe_segment(self, samples: np.ndarray, speaker: str) -> None:
        if samples.size < int(16000 * 0.28):
            return
        rms = float(np.sqrt(np.mean(np.square(samples))))
        if rms < 0.0025:
            return
        try:
            raw_text, _ = self.asr.transcribe(samples, 16000)
            cleaned = self.refiner.fast_clean(raw_text).strip() if raw_text else ""
            if cleaned:
                ts = datetime.datetime.now().strftime("%H:%M:%S")
                self.entries.append((ts, speaker, cleaned))
                if not self.title:
                    short = cleaned.replace("\n", " ").strip()
                    self.title = short[:16] + ("…" if len(short) > 16 else "")
                self._persist_session()
                self.chunk_added.emit(ts, speaker, cleaned)
        except Exception as exc:
            logging.error("Meeting ASR failed: %s", type(exc).__name__)

    def _persist_session(self) -> None:
        with self._saving:
            self._save_archive()

    def _save_archive(self) -> None:
        if not self.session_id or (not self.entries and not self.minutes_text.strip()):
            return
        try:
            payload = {
                "session_id": self.session_id,
                "started_at": self.started_at_str,
                "title": self.title or "未命名会议",
                "duration_sec": int(self._elapsed_sec),
                "entries": [
                    {"ts": ts, "speaker": spk, "text": txt}
                    for ts, spk, txt in self.entries
                ],
                "minutes": self.minutes_text,
            }
            out_file = self.meetings_dir / f"{self.session_id}.json"
            _atomic_save(out_file, payload)
            self._save_error = False
            self.archives_changed.emit()
        except Exception as exc:
            if not self._save_error:
                self._save_error = True
                self.save_failed.emit()
            logging.warning("Failed saving meeting archive: %s", exc)

    def list_archives(self) -> list[dict]:
        items: list[dict] = []
        for p in sorted(self.meetings_dir.glob("*.json"), reverse=True):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                items.append({
                    "session_id": data.get("session_id", p.stem),
                    "started_at": data.get("started_at", ""),
                    "title": data.get("title", "会议记录"),
                    "count": len(data.get("entries") or []),
                    "has_minutes": bool(str(data.get("minutes", "")).strip()),
                })
            except Exception:
                continue
        return items

    def load_archive(self, session_id: str) -> dict | None:
        if self.get_state() != "idle":
            return None
        p = self.meetings_dir / f"{session_id}.json"
        if not p.exists():
            return None
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if self._state == "idle":
                self.session_id = str(data.get("session_id", session_id))
                self.started_at_str = str(data.get("started_at", ""))
                self.title = str(data.get("title", ""))
                self._elapsed_sec = float(data.get("duration_sec", 0))
                self.entries = [
                    (str(e.get("ts", "")), str(e.get("speaker", "")), str(e.get("text", "")))
                    for e in (data.get("entries") or [])
                ]
                self.minutes_text = str(data.get("minutes", ""))
            return data
        except Exception:
            return None

    def delete_archive(self, session_id: str) -> None:
        p = self.meetings_dir / f"{session_id}.json"
        if p.exists():
            try:
                p.unlink()
                self.archives_changed.emit()
            except Exception:
                pass

    def build_full_transcript(self) -> str:
        lines = []
        for ts, spk, txt in self.entries:
            tag = f" {spk}：" if spk else " "
            lines.append(f"[{ts}]{tag}{txt}")
        return "\n".join(lines)

    def generate_minutes_async(self) -> None:
        transcript = self.build_full_transcript().strip()
        if not transcript:
            self.minutes_ready.emit(False, "当前还没有可用的转写内容，请先录制一段会议语音。")
            return

        self._summary_id += 1
        self._summary_pending = True
        job = self._summary_id
        session = self.session_id
        if self._state == "idle":
            self.state_changed.emit("summarizing")

        try:
            cfg = self.get_cfg()
            llm = cfg.get("llm", {})
            prov = str(llm.get("active_provider", "cloud")).lower()
            sub = llm.get(prov, {})
            base_url = str(sub.get("base_url", "")).rstrip("/")
            api_key = str(sub.get("api_key", "")).strip()
            model = str(sub.get("model", "")).strip()
        except Exception:
            self._finish_summary(job, session, False, "请检查 AI 服务配置。")
            return

        if prov != "local" and not api_key:
            self._finish_summary(job, session, False, "转写已保留。生成纪要需在设置中填写自己的接口密钥，或选择本地模型。")
            return

        def worker():
            try:
                headers = {"Content-Type": "application/json"}
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"

                with httpx.Client(timeout=45.0, trust_env=(prov != "local")) as client:
                    def request(prompt: str, text: str) -> str:
                        payload = {
                            "model": model,
                            "messages": [
                                {"role": "system", "content": prompt},
                                {"role": "user", "content": text},
                            ],
                            "temperature": 0.2,
                        }
                        response = client.post(f"{base_url}/chat/completions", json=payload, headers=headers)
                        response.raise_for_status()
                        result = response.json()["choices"][0]["message"]["content"].strip()
                        if not result or response.json()["choices"][0].get("finish_reason") == "length":
                            raise ValueError("模型返回的纪要为空或不完整")
                        return result

                    out = _summarize(transcript, request)
                self._summary_finished.emit(job, session, True, out)
            except Exception as exc:
                self._summary_finished.emit(job, session, False, f"生成纪要失败：{exc}")

        threading.Thread(target=worker, daemon=True).start()

    @Slot(int, str, bool, str)
    def _finish_summary(self, job: int, session: str, ok: bool, result: str) -> None:
        if job != self._summary_id:
            return
        self._summary_pending = False
        if session != self.session_id:
            self.state_changed.emit(self._state)
            return
        if ok:
            self.minutes_text = result
            self._persist_session()
        self.state_changed.emit(self._state)
        self.minutes_ready.emit(ok, result)

    def export_to_file(self, path: Path) -> None:
        dt_str = self.started_at_str or datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        heading = f"# SUNSEE 会议纪要 ({dt_str})\n"
        parts = [heading]
        if self.minutes_text.strip():
            parts.append(self.minutes_text.strip())
            parts.append("\n---\n")
        parts.append("## 完整逐字记录\n")
        parts.append(self.build_full_transcript() or "（无记录）")
        path.write_text("\n\n".join(parts) + "\n", encoding="utf-8")