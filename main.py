"""SUNSEE v3.0.2 — Main Application Entrypoint.
- Unified Single-Stage Frameless App Shell (Home <-> Meeting <-> Settings in one rounded window).
- Unified Dynamic Capsule Overlay (Standby hint + Live speech waveform + AI thinking in ONE pill).
- Closed-Loop Meeting Engine (Silero VAD breath segmentation + WASAPI System Loopback + Local Archive).
"""
from __future__ import annotations

import ctypes
import logging
from pathlib import Path
import sys
import threading
import time
import yaml

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox
from dashboard_ui import is_autostart_enabled, set_autostart_enabled
import pyperclip

from app_shell import SunseeAppWindow
from asr_engine import AudioCaptureManager, LocalSenseVoiceEngine
from capsule_ui import BreathingCapsuleOverlay, UiSignals, SunseeTrayController
from llm_refiner import TextRefiner
from meeting_recorder import MeetingRecorder
from platform_bridge import (
    DEFAULT_TRIGGER_KEY,
    GlobalHotkeyListener,
    IS_WIN,
    describe_trigger_spec,
    get_bundle_resource_dir,
    get_foreground_app_info,
    get_user_data_dir,
    grab_selected_text_non_destructive,
    inject_unicode_text,
    is_foreground_window_elevated,
    is_process_elevated,
    play_soft_cue,
    relaunch_as_admin,
)

BUNDLE_DIR = get_bundle_resource_dir()
BASE_DIR = get_user_data_dir()
CONFIG_PATH = BASE_DIR / "config.yaml"
HOTWORDS_PATH = BASE_DIR / "hotwords.yaml"
MODELS_DIR = BUNDLE_DIR / "models"
LOG_PATH = BASE_DIR / "sunsee.log"

logging.basicConfig(
    filename=str(LOG_PATH),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    encoding="utf-8",
)


class SunseeApp:
    def __init__(self, qt_app: QApplication):
        self.qt_app = qt_app
        self.cfg = self._load_config()
        self._cfg_mtime = CONFIG_PATH.stat().st_mtime if CONFIG_PATH.exists() else 0.0

        self.signals = UiSignals()
        self.capsule = BreathingCapsuleOverlay(
            get_cfg=self.get_config,
            on_open_home=self.open_home,
            on_close=self._close_capsule,
            on_quit_app=self.shutdown,
        )
        self.signals.state_changed.connect(self.capsule.set_capsule_state)
        self.signals.level_updated.connect(self.capsule.push_level)

        asr_cfg = self.cfg.get("asr", {})
        self.asr = LocalSenseVoiceEngine(
            models_dir=MODELS_DIR,
            language=str(asr_cfg.get("language", "auto")),
            use_itn=bool(asr_cfg.get("use_itn", True)),
            num_threads=int(asr_cfg.get("num_threads", 4)),
        )

        audio_cfg = self.cfg.get("audio", {})
        self.audio = AudioCaptureManager(
            preferred_keywords=list(audio_cfg.get("preferred_device_keywords", ["NVIDIA Broadcast", "MS-580USB"])),
            sample_rate=int(audio_cfg.get("sample_rate", 16000)),
            on_level_cb=lambda lvl: self.signals.level_updated.emit(lvl),
            selected_device=str(audio_cfg.get("selected_device", "")),
            on_device_changed_cb=self._on_audio_device_changed,
        )
        self.audio.start_background_stream()
        logging.info("Audio stream initialized on device: %s (index=%s)", self.audio.device_name, self.audio.device_index)

        self.refiner = TextRefiner(HOTWORDS_PATH)
        self.meeting = MeetingRecorder(
            base_dir=BASE_DIR,
            audio=self.audio,
            asr=self.asr,
            refiner=self.refiner,
            get_cfg=self.get_config,
        )

        self._smart_triggered = False
        self._active_proc = ""
        self._active_title = ""
        self._selected_context = ""
        self._busy_lock = threading.Lock()

        self.tray = SunseeTrayController(
            app=self.qt_app,
            project_dir=BASE_DIR,
            get_cfg=self.get_config,
            save_cfg=self.save_config,
            get_mic_name=lambda: self.audio.device_name,
            on_open_dashboard=self.open_home,
            on_open_meeting=self.open_meeting,
            on_open_settings=self.open_settings,
            on_open_capsule=self.open_dictation_capsule,
            on_quit=self.shutdown,
            on_theme_changed=lambda m: self.shell.apply_theme_mode(mode=m, save=False),
        )
        self.signals.toast_requested.connect(self.tray.notify)

        self.hotkey = GlobalHotkeyListener(
            get_trigger_key=lambda: str(self.get_config().get("hotkey", {}).get("trigger_key", DEFAULT_TRIGGER_KEY)),
            is_allowed_cb=self._is_hotkey_allowed,
            on_press_cb=self._on_press,
            on_release_cb=self._on_release,
        )
        self.hotkey.start()

        self.shell = SunseeAppWindow(
            project_dir=BASE_DIR,
            icon=self.tray.icon,
            get_cfg=self.get_config,
            save_cfg=self.save_config,
            get_mic_name=lambda: self.audio.device_name,
            get_history=lambda: list(self.tray.history),
            reload_hotwords_cb=lambda: setattr(self.refiner, "_last_mtime", 0.0),
            start_key_capture_cb=self.hotkey.start_key_capture,
            meeting_recorder=self.meeting,
            on_activate_dictation_capsule=self.open_dictation_capsule,
            on_palette_changed=self.capsule.apply_palette,
            on_quit_app=self.shutdown,
            switch_mic_cb=self._switch_mic,
            relaunch_admin_cb=self._relaunch_as_admin,
            notify_tray=self.tray.notify,
        )

        self._show_flag = BASE_DIR / ".show_dashboard"
        self._ipc_timer = QTimer()
        self._ipc_timer.setInterval(350)
        self._ipc_timer.timeout.connect(self._check_show_signal)
        self._ipc_timer.start()
        logging.info("SUNSEE v3.0.2 ready. Trigger key=%s", self.cfg.get("hotkey", {}).get("trigger_key", DEFAULT_TRIGGER_KEY))

    def _load_config(self) -> dict:
        if not CONFIG_PATH.exists():
            return {}
        try:
            return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
        except Exception as exc:
            logging.error("Failed loading config: %s", type(exc).__name__)
            return {}

    def get_config(self) -> dict:
        if CONFIG_PATH.exists():
            mtime = CONFIG_PATH.stat().st_mtime
            if mtime > self._cfg_mtime:
                self._cfg_mtime = mtime
                self.cfg = self._load_config()
        return self.cfg

    def save_config(self) -> None:
        try:
            CONFIG_PATH.write_text(
                yaml.safe_dump(self.cfg, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            self._cfg_mtime = CONFIG_PATH.stat().st_mtime
            if hasattr(self, "capsule") and self.capsule.isVisible():
                self.capsule.refresh_binding()
        except Exception as exc:
            logging.error("Failed saving config: %s", type(exc).__name__)

    def _is_hotkey_allowed(self) -> bool:
        cfg = self.get_config()
        gg = cfg.get("game_guard", {})
        if gg.get("enabled", True):
            proc, _ = get_foreground_app_info()
            blacklist = {str(x).lower() for x in (gg.get("process_blacklist") or [])}
            if proc and proc in blacklist:
                return False
        return True

    def _on_press(self, ctrl_held: bool) -> None:
        cfg = self.get_config()
        default_smart = cfg.get("mode", {}).get("default_mode", "direct") == "smart"
        self._smart_triggered = bool(ctrl_held or default_smart)
        self._active_proc, self._active_title = get_foreground_app_info()
        self._selected_context = ""

        self.audio.begin_utterance()

        if self._smart_triggered:
            self.signals.state_changed.emit("smart_listening", "AI 逻辑重构聆听…")
            sel = grab_selected_text_non_destructive()
            if sel and len(sel) <= 2500:
                self._selected_context = sel
                self.signals.state_changed.emit("smart_listening", "划词指令聆听…")
        else:
            self.signals.state_changed.emit("listening", "聆听中…")

        if cfg.get("audio", {}).get("sound_Cue", True):
            threading.Thread(target=play_soft_cue, daemon=True).start()

    def _on_release(self, held_ms: float) -> None:
        samples = self.audio.finish_utterance()
        cfg = self.get_config()
        min_ms = float(cfg.get("hotkey", {}).get("min_press_ms", 320))

        if held_ms < min_ms or samples.size == 0:
            self.signals.state_changed.emit("idle", "")
            return

        self.signals.state_changed.emit("thinking", "整理中")
        with self._busy_lock:
            try:
                raw_text, asr_ms = self.asr.transcribe(samples, self.audio.sample_rate)
                logging.info("ASR (%.1f ms, held %.0f ms)", asr_ms, held_ms)

                if not raw_text:
                    self.signals.state_changed.emit("warn", "未检测到人声")
                    return

                punc_style = str(cfg.get("mode", {}).get("punctuation_style", "standard"))
                if self._smart_triggered:
                    spoken_sec = len(samples) / float(self.audio.sample_rate)
                    final_text, note = self.refiner.smart_rewrite(
                        raw_text=raw_text,
                        llm_cfg=cfg.get("llm", {}),
                        proc_name=self._active_proc,
                        win_title=self._active_title,
                        selected_text=self._selected_context,
                        spoken_seconds=spoken_sec,
                        punc_style=punc_style,
                    )
                    logging.info("Smart rewrite finished")
                    if note == "fallback_no_key":
                        self.signals.toast_requested.emit(
                            "SUNSEE (已按原话热词直出)",
                            "尚未配置 AI 改写接口，请在设置「AI 改写大脑」中配置。",
                        )
                else:
                    cleaned_direct = self.refiner.fast_clean(raw_text)
                    final_text = self.refiner.apply_punctuation_style(
                        cleaned_direct, punc_style, self._active_proc
                    )

                if final_text:
                    self.tray.add_history(final_text)
                    time.sleep(0.02)
                    uac_blocked = IS_WIN and (not is_process_elevated()) and is_foreground_window_elevated()
                    sent_ok = False if uac_blocked else inject_unicode_text(final_text)
                    if sent_ok:
                        self.signals.state_changed.emit("done", "已输入")
                    else:
                        try:
                            pyperclip.copy(final_text)
                        except Exception:
                            pass
                        self.signals.state_changed.emit("warn", "已复制 (管理员窗口)")
                        if not getattr(self, "_uac_notified_once", False):
                            self._uac_notified_once = True
                            self.signals.toast_requested.emit(
                                "目标为管理员权限窗口，文字已自动复制",
                                "可直接按 Ctrl+V 粘贴；若需直接上屏，可在「设置 → 通用」点击「以管理员身份重启」。",
                            )
                else:
                    self.signals.state_changed.emit("idle", "")
            except Exception as exc:
                logging.error("Utterance failed: %s", type(exc).__name__)
                self.signals.state_changed.emit("warn", "识别异常")

    def _on_audio_device_changed(self, new_name: str) -> None:
        logging.info("Audio input switched/reconnected to: %s", new_name)
        if hasattr(self, "shell") and self.shell.isVisible():
            QTimer.singleShot(0, self.shell.load_overview_data)

    def _switch_mic(self, selected_device: str) -> str:
        return self.audio.switch_device(selected_device)

    def _relaunch_as_admin(self) -> None:
        if relaunch_as_admin(str(Path(__file__).resolve())):
            self.shutdown()

    def _close_capsule(self) -> None:
        self.capsule.dismiss_standby()
        self.shell._on_close_clicked()

    def setup_login(self) -> None:
        if "--silent" in sys.argv:
            return
        cfg = self.get_config()
        ui = cfg.setdefault("ui", {})
        enabled = is_autostart_enabled()
        if not enabled and not ui.get("login_prompt_seen"):
            key = describe_trigger_spec(cfg.get("hotkey", {}).get("trigger_key", DEFAULT_TRIGGER_KEY))
            answer = QMessageBox.question(
                self.shell, "登录后自动启动 SUNSEE？",
                f"在输入框按住{key}说话，松开即可输入。\n\n是否在登录系统后自动在后台待命？可在「通用与外观」中更改。",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            enabled = answer == QMessageBox.Yes
        if enabled:
            try:
                set_autostart_enabled(True, BASE_DIR)
            except OSError as exc:
                QMessageBox.warning(self.shell, "开机自启设置失败", str(exc))
                return
        if not ui.get("login_prompt_seen"):
            ui["login_prompt_seen"] = True
            self.save_config()
        self.shell.settings_panel.load_overview_data()

    def open_home(self, _unused: int = 0) -> None:
        self.capsule.dismiss_standby()
        self.shell.show_view(SunseeAppWindow.VIEW_HOME)

    def open_dictation_capsule(self) -> None:
        self.shell.hide()
        ui = self.get_config().setdefault("ui", {})
        first = not ui.get("voice_guide_seen", False)
        self.capsule.enter_standby_mode(first_use=first)
        if first and self.capsule.isVisible() and self.capsule._standby_pinned:
            ui["voice_guide_seen"] = True
            self.save_config()

    def open_meeting(self) -> None:
        self.capsule.dismiss_standby()
        self.shell.show_view(SunseeAppWindow.VIEW_MEETING)

    def open_settings(self, page_index: int = 0) -> None:
        self.shell.show_view(SunseeAppWindow.VIEW_SETTINGS, settings_tab=page_index)

    def _check_show_signal(self) -> None:
        if self._show_flag.exists():
            try:
                self._show_flag.unlink()
            except Exception:
                pass
            self.open_home()

    def shutdown(self) -> None:
        logging.info("Shutting down SUNSEE...")
        self._ipc_timer.stop()
        self.meeting.stop()
        self.hotkey.stop()
        self.audio.close()
        self.capsule.dismiss_standby()
        self.shell.hide()
        self.tray.tray.hide()
        self.qt_app.quit()


_LOCK_FH = None


def _acquire_single_instance_lock() -> bool:
    global _LOCK_FH
    if IS_WIN:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        _LOCK_FH = kernel32.CreateMutexW(None, False, "Global\\VOX_ShengXi_SingleInstance_Mutex")
        return ctypes.get_last_error() != 183
    else:
        import fcntl
        lock_file = BASE_DIR / "instance.lock"
        fh = open(lock_file, "w", encoding="utf-8")
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            _LOCK_FH = fh
            return True
        except OSError:
            fh.close()
            return False


def main() -> int:
    if not _acquire_single_instance_lock():
        if "--silent" in sys.argv:
            return 0
        try:
            (BASE_DIR / ".show_dashboard").write_text("1", encoding="utf-8")
        except Exception:
            pass
        return 0

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("SUNSEE")

    controller = SunseeApp(app)
    if "--silent" not in sys.argv:
        controller.open_home()
    QTimer.singleShot(0, controller.setup_login)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())