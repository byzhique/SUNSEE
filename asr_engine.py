"""Always-hot ring-buffered audio recorder + local SenseVoice-Small + Silero VAD engine.
- Keeps a tiny 250ms ring buffer while idle or starts stream instantaneously so the first syllable is NEVER clipped.
- Zero GPU VRAM usage (runs on Ryzen 7 9700X CPU in ~60ms).
"""
from __future__ import annotations

from collections import deque
from pathlib import Path
import re
import sys
import threading
import time
from typing import Callable, Optional
import numpy as np
import sounddevice as sd
import sherpa_onnx


class AudioCaptureManager:
    """Streams 16kHz mono float32 audio from preferred device (NVIDIA Broadcast -> MS-580USB -> default)
    with a 250ms pre-roll ring buffer so press-and-talk never clips the first word.
    """

    def __init__(
        self,
        preferred_keywords: list[str],
        sample_rate: int = 16000,
        on_level_cb: Optional[Callable[[float], None]] = None,
        selected_device: str = "",
        on_device_changed_cb: Optional[Callable[[str], None]] = None,
    ):
        self.preferred_keywords = preferred_keywords
        self.sample_rate = sample_rate
        self.on_level_cb = on_level_cb
        self.selected_device = (selected_device or "").strip()
        self.on_device_changed_cb = on_device_changed_cb

        self.device_index: Optional[int] = None
        self.device_name: str = "系统默认麦克风"

        self._lock = threading.Lock()
        self._recording = False
        self._closed = False
        self._last_callback_ts = time.monotonic()
        # 250ms pre-roll at 50ms blocks = 5 blocks
        self._preroll: deque[np.ndarray] = deque(maxlen=5)
        self._frames: list[np.ndarray] = []
        self._stream: Optional[sd.InputStream] = None
        self._meeting_sink: Optional[Callable[[np.ndarray], None]] = None
        self._watchdog_thread: Optional[threading.Thread] = None

    @staticmethod
    def list_input_devices() -> list[str]:
        """Return deduplicated human-readable microphone names available on the system."""
        try:
            devices = sd.query_devices()
            hostapis = sd.query_hostapis()
        except Exception:
            return []
        target_api = "CORE AUDIO" if sys.platform == "darwin" else "MME"
        pref_api_idx = next(
            (i for i, h in enumerate(hostapis) if target_api in h.get("name", "").upper()),
            None,
        )
        seen: list[str] = []
        for prefer_only in (True, False):
            for dev in devices:
                if dev.get("max_input_channels", 0) <= 0:
                    continue
                if prefer_only and pref_api_idx is not None and dev.get("hostapi") != pref_api_idx:
                    continue
                name = str(dev.get("name", "")).strip()
                if not name or "microsoft 声音映射器" in name.lower() or "sound mapper" in name.lower() or "主声音捕获" in name:
                    continue
                if name not in seen:
                    seen.append(name)
            if seen:
                break
        return seen

    def set_meeting_sink(self, sink: Optional[Callable[[np.ndarray], None]]) -> None:
        with self._lock:
            self._meeting_sink = sink

    def select_best_device(self) -> tuple[Optional[int], str]:
        devices = sd.query_devices()
        hostapis = sd.query_hostapis()
        target_api = "CORE AUDIO" if sys.platform == "darwin" else "MME"
        pref_api_idx = next(
            (i for i, h in enumerate(hostapis) if target_api in h.get("name", "").upper()),
            None,
        )

        candidates = [
            (idx, dev)
            for idx, dev in enumerate(devices)
            if dev.get("max_input_channels", 0) > 0
        ]

        # 1. Explicit user-selected microphone takes top priority (if currently plugged in)
        sel = (self.selected_device or "").strip()
        if sel and sel.lower() != "auto":
            sel_low = sel.lower()
            for exact in (True, False):
                for prefer_api in (True, False):
                    for idx, dev in candidates:
                        name = str(dev.get("name", "")).strip()
                        matched = (name.lower() == sel_low) if exact else (sel_low in name.lower())
                        if matched:
                            if prefer_api and pref_api_idx is not None and dev.get("hostapi") != pref_api_idx:
                                continue
                            self.device_index = idx
                            self.device_name = name
                            return (idx, name)

        # 2. Automatic preferred-keywords priority
        for kw in self.preferred_keywords:
            kw_low = kw.lower()
            for prefer_api in (True, False):
                for idx, dev in candidates:
                    name = dev.get("name", "")
                    if kw_low in name.lower():
                        if prefer_api and pref_api_idx is not None and dev.get("hostapi") != pref_api_idx:
                            continue
                        self.device_index = idx
                        self.device_name = name
                        return (idx, name)

        try:
            default_in = sd.default.device[0]
            if default_in is not None and default_in >= 0:
                self.device_index = int(default_in)
                self.device_name = devices[self.device_index].get("name", "Default Mic")
                return (self.device_index, self.device_name)
        except Exception:
            pass
        self.device_index = None
        self.device_name = "系统默认麦克风"
        return (None, "系统默认麦克风")

    def switch_device(self, selected_device: str) -> str:
        """Live-switch microphone without restarting the app."""
        self.selected_device = (selected_device or "").strip()
        self.select_best_device()
        self._open_stream(self.device_index)
        if self.on_device_changed_cb:
            try:
                self.on_device_changed_cb(self.device_name)
            except Exception:
                pass
        return self.device_name

    def start_background_stream(self) -> None:
        self._closed = False
        self.select_best_device()
        self._open_stream(self.device_index)
        if self._watchdog_thread is None or not self._watchdog_thread.is_alive():
            self._watchdog_thread = threading.Thread(target=self._watchdog_loop, daemon=True)
            self._watchdog_thread.start()

    def _watchdog_loop(self) -> None:
        """Self-healing heartbeat: auto-recovers audio stream after USB hot-plug, Bluetooth switch, or PC sleep/wake."""
        while not self._closed:
            time.sleep(3.0)
            if self._closed:
                break
            with self._lock:
                recording_now = self._recording
                age = time.monotonic() - self._last_callback_ts
            stream = self._stream
            unhealthy = (stream is None) or (not getattr(stream, "active", False)) or (age > 3.5)
            if unhealthy and not recording_now:
                try:
                    if stream is not None:
                        try:
                            stream.stop()
                            stream.close()
                        except Exception:
                            pass
                        self._stream = None
                    try:
                        sd._terminate()
                        sd._initialize()
                    except Exception:
                        pass
                    old_name = self.device_name
                    self.select_best_device()
                    self._open_stream(self.device_index)
                    if self.device_name != old_name and self.on_device_changed_cb:
                        self.on_device_changed_cb(self.device_name)
                except Exception:
                    pass

    def _open_stream(self, dev_idx: Optional[int]) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

        blocksize = int(self.sample_rate * 0.05)  # 50ms chunks

        def callback(indata, frames, time_info, status):
            mono = indata[:, 0].copy()
            with self._lock:
                self._last_callback_ts = time.monotonic()
                if self._meeting_sink is not None:
                    try:
                        self._meeting_sink(mono)
                    except Exception:
                        pass
                if self._recording:
                    self._frames.append(mono)
                    if self.on_level_cb:
                        rms = float(np.sqrt(np.mean(np.square(mono))))
                        # Normalize typical speech RMS (0.005 ~ 0.15) to 0.0 ~ 1.0
                        level = min(1.0, rms * 9.5)
                        self.on_level_cb(level)
                else:
                    self._preroll.append(mono)

        try:
            self._last_callback_ts = time.monotonic()
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                device=dev_idx,
                channels=1,
                dtype="float32",
                blocksize=blocksize,
                callback=callback,
            )
            self._stream.start()
        except Exception:
            if dev_idx is not None:
                self._open_stream(None)

    def begin_utterance(self) -> None:
        with self._lock:
            self._frames = list(self._preroll)
            self._preroll.clear()
            self._recording = True

    def finish_utterance(self) -> np.ndarray:
        # Brief 120ms tail capture so fast key release doesn't chop the last consonant
        time.sleep(0.12)
        with self._lock:
            self._recording = False
            if not self._frames:
                return np.zeros(0, dtype=np.float32)
            audio = np.concatenate(self._frames)
            self._frames.clear()
            return audio

    def close(self) -> None:
        self._closed = True
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None


class LocalSenseVoiceEngine:
    """Offline ASR + VAD powered by sherpa-onnx SenseVoice-Small (int8) & Silero VAD."""

    def __init__(self, models_dir: Path, language: str = "auto", use_itn: bool = True, num_threads: int = 4):
        self.models_dir = models_dir
        sv_folder = models_dir / "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"
        model_path = sv_folder / "model.int8.onnx"
        if not model_path.exists():
            model_path = sv_folder / "model.onnx"
        tokens_path = sv_folder / "tokens.txt"
        vad_path = models_dir / "silero_vad.onnx"

        self.recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            model=str(model_path),
            tokens=str(tokens_path),
            num_threads=num_threads,
            use_itn=use_itn,
            language=language,
            debug=False,
        )

        self.vad_path = vad_path if vad_path.exists() else None

    def has_human_speech(self, samples: np.ndarray, sample_rate: int = 16000) -> bool:
        if samples.size < int(sample_rate * 0.2):
            return False

        # Quick energy gate first
        peak = float(np.max(np.abs(samples)))
        if peak < 0.006:
            return False

        if self.vad_path is None:
            return True

        vad_cfg = sherpa_onnx.VadModelConfig()
        vad_cfg.silero_vad.model = str(self.vad_path)
        vad_cfg.silero_vad.threshold = 0.35
        vad_cfg.silero_vad.min_silence_duration = 0.25
        vad_cfg.silero_vad.min_speech_duration = 0.15
        vad_cfg.sample_rate = sample_rate

        vad = sherpa_onnx.VoiceActivityDetector(vad_cfg, buffer_size_in_seconds=30)
        window = 512
        for start in range(0, len(samples), window):
            chunk = samples[start : start + window]
            if len(chunk) < window:
                chunk = np.pad(chunk, (0, window - len(chunk)))
            vad.accept_waveform(chunk.tolist())
            if not vad.empty():
                return True
        vad.flush()
        return not vad.empty()

    def transcribe(self, samples: np.ndarray, sample_rate: int = 16000) -> tuple[str, float]:
        """Returns (raw_text, elapsed_ms)."""
        t0 = time.perf_counter()
        if not self.has_human_speech(samples, sample_rate):
            return ("", (time.perf_counter() - t0) * 1000.0)

        stream = self.recognizer.create_stream()
        stream.accept_waveform(sample_rate, samples.tolist())
        self.recognizer.decode_stream(stream)
        text = stream.result.text.strip()
        # Strip any SenseVoice emotion/event tags like <|zh|><|NEUTRAL|><|Speech|> if present
        text = re.sub(r"<\|[^|>]+\|>", "", text).strip()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return (text, elapsed_ms)
