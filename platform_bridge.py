"""Cross-platform OS Bridge Router for SUNSEE · 声息 (Windows + macOS).
Exposes a unified interface across win32_bridge (Windows 10/11) and mac_bridge (macOS Apple Silicon / Intel),
plus AppData user-config isolation for frozen releases (so upgrades NEVER wipe API keys or hotwords!),
UAC admin-window detection & 1-click elevation, desktop shortcut helper, and chime playback.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"
DEFAULT_TRIGGER_KEY = "rmenu" if IS_MAC else "mbutton"

if IS_MAC:
    from mac_bridge import (
        GlobalHotkeyListener,
        describe_trigger_spec,
        format_trigger_spec,
        get_foreground_app_info,
        grab_selected_text_non_destructive,
        inject_unicode_text as _mac_inject_unicode_text,
        is_accessibility_trusted,
        open_macos_accessibility_settings,
        parse_trigger_spec,
    )

    def inject_unicode_text(text: str) -> bool:
        _mac_inject_unicode_text(text)
        return True

    def is_process_elevated() -> bool:
        return True

    def is_foreground_window_elevated() -> bool:
        return False

    def relaunch_as_admin(script_path: str = "") -> bool:
        return False
else:
    from win32_bridge import (
        GlobalHotkeyListener,
        describe_trigger_spec,
        format_trigger_spec,
        get_foreground_app_info,
        grab_selected_text_non_destructive,
        inject_unicode_text,
        is_foreground_window_elevated,
        is_process_elevated,
        parse_trigger_spec,
        relaunch_as_admin,
    )

    def is_accessibility_trusted(prompt: bool = False) -> bool:
        return True

    def open_macos_accessibility_settings() -> None:
        pass


def get_bundle_resource_dir() -> Path:
    """Directory holding bundled read-only assets (models/, assets/, default config.yaml, default hotwords.yaml)."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        if IS_MAC:
            res_dir = exe_dir.parent / "Resources"
            if (res_dir / "models").exists():
                return res_dir
        return exe_dir
    return Path(__file__).resolve().parent


def get_user_data_dir() -> Path:
    """Directory for mutable user configs (config.yaml, hotwords.yaml, meetings/, sunsee.log).
    - Source / dev mode (or portable.flag / --offline-check): stays right in the project folder so developer data is untouched.
    - Frozen Windows release (SUNSEE.exe): isolated in %LOCALAPPDATA%\\SUNSEE so unzipping a new version NEVER overwrites
      the user's API Key, hotwords, or meeting archives!
    - macOS: ~/Library/Application Support/SUNSEE (existing VOX-ShengXi installations keep their data directory).
    """
    bundle_dir = get_bundle_resource_dir()
    if IS_MAC:
        support = Path.home() / "Library" / "Application Support"
        legacy = support / "VOX-ShengXi"
        app_sup = legacy if legacy.is_dir() else support / "SUNSEE"
        app_sup.mkdir(parents=True, exist_ok=True)
        for fname in ("config.yaml", "hotwords.yaml"):
            dst = app_sup / fname
            src = bundle_dir / fname
            if not dst.exists() and src.exists():
                shutil.copy2(src, dst)
        return app_sup

    if IS_WIN and getattr(sys, "frozen", False):
        if "--offline-check" in sys.argv or (bundle_dir / "portable.flag").exists():
            return bundle_dir
        local_app = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        user_dir = local_app / "SUNSEE"
        user_dir.mkdir(parents=True, exist_ok=True)
        for fname in ("config.yaml", "hotwords.yaml"):
            dst = user_dir / fname
            src = bundle_dir / fname
            if not dst.exists() and src.exists():
                shutil.copy2(src, dst)
        return user_dir

    return bundle_dir


def create_desktop_shortcut(project_dir: Path) -> tuple[bool, str]:
    """Create a SUNSEE shortcut on Windows Desktop with the finalized 05B solar-orange icon."""
    if not IS_WIN:
        return (False, "仅 Windows 需要创建桌面快捷方式")
    try:
        bundle_dir = get_bundle_resource_dir()
        if getattr(sys, "frozen", False):
            target = str(Path(sys.executable).resolve())
            args = ""
            work_dir = str(Path(target).parent)
        else:
            pyw = project_dir / ".venv" / "Scripts" / "pythonw.exe"
            target = str(pyw if pyw.exists() else Path(sys.executable).resolve())
            args = f'"{project_dir / "main.py"}"'
            work_dir = str(project_dir)

        ico = bundle_dir / "assets" / "sunsee.ico"
        if not ico.exists():
            ico = project_dir / "vox.ico"

        ps_cmd = (
            "$d = [Environment]::GetFolderPath('Desktop'); "
            "$lnk = Join-Path $d 'SUNSEE.lnk'; "
            "$w = New-Object -ComObject WScript.Shell; "
            "$s = $w.CreateShortcut($lnk); "
            f"$s.TargetPath = '{target}'; "
            f"$s.Arguments = '{args}'; "
            f"$s.WorkingDirectory = '{work_dir}'; "
            f"$s.IconLocation = '{ico}'; "
            "$s.Description = 'SUNSEE · 声息'; "
            "$s.Save()"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_cmd],
            check=True,
            timeout=8,
        )
        return (True, "已在桌面生成 SUNSEE 快捷方式。")
    except Exception as exc:
        return (False, f"创建快捷方式失败：{exc}")


def open_file_in_os(path: Path) -> None:
    if IS_WIN:
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif IS_MAC:
        subprocess.Popen(["open", "-t", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def play_soft_cue() -> None:
    """Play a gentle 35ms start cue on press."""
    if IS_WIN:
        try:
            import winsound
            winsound.Beep(740, 35)
        except Exception:
            pass
    elif IS_MAC:
        try:
            tink = "/System/Library/Sounds/Tink.aiff"
            if os.path.exists(tink):
                subprocess.Popen(
                    ["afplay", "-v", "0.30", tink],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        except Exception:
            pass
