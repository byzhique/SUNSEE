"""macOS Native Quartz / Cocoa Low-Level Integration for SUNSEE · 声息 (mac_bridge.py):
1. Foreground app & window detection via NSWorkspace (WeChat, Pages, Mail, Cursor, etc.)
2. Pure Unicode text injection via Quartz CGEventKeyboardSetUnicodeString — 100% zero clipboard pollution!
3. Non-destructive selected-text capture via NSPasteboard snapshot + Cmd+C + restore (Mode 3 rewrite)
4. Global press-and-hold Keyboard & Mouse Hook via Quartz CGEventTap:
   - Properly handles kCGEventFlagsChanged for modifier hotkeys (Right Option ⌥, Right Command ⌘, Fn/Globe, CapsLock, Right Control ⌃)
   - Handles regular keys (F1~F12, `~, Space, etc.) and Mouse Side/Middle buttons
   - Supports interactive game-style keybind capture (click & press any key/mouse button, ESC cancels)
5. macOS Accessibility (AXIsProcessTrustedWithOptions) check & 1-click System Settings helper.
"""
from __future__ import annotations

import subprocess
import threading
import time
from typing import Callable, Optional

import pyperclip

try:
    import Quartz
    from AppKit import NSPasteboard, NSPasteboardTypeString, NSWorkspace
    from ApplicationServices import AXIsProcessTrusted, AXIsProcessTrustedWithOptions
    HAS_MAC_NATIVE = True
except Exception:
    HAS_MAC_NATIVE = False

# macOS Virtual Keycodes (Carbon / HIToolbox kVK_*)
# Note: "rmenu" is mapped to Right Option (⌥, keycode 61) so shared config.yaml works out-of-the-box on both OSes!
MAC_VK_MAPPING: dict[str, int] = {
    "rmenu": 61,        # Right Option (⌥)
    "roption": 61,      # Right Option (⌥)
    "lmenu": 58,        # Left Option (⌥)
    "rcmd": 54,         # Right Command (⌘)
    "lcmd": 55,         # Left Command (⌘)
    "fn": 63,           # Fn / Globe key (🌐)
    "capital": 57,      # CapsLock
    "rcontrol": 62,     # Right Control (⌃)
    "lcontrol": 59,     # Left Control (⌃)
    "rshift": 60,       # Right Shift (⇧)
    "lshift": 56,       # Left Shift (⇧)
    "oem_3": 50,        # ` ~ key
    "space": 49,
    "tab": 48,
    "f1": 122, "f2": 120, "f3": 99, "f4": 118,
    "f5": 96,  "f6": 97,  "f7": 98, "f8": 100,
    "f9": 101, "f10": 109, "f11": 103, "f12": 111,
    # Synthetic codes (>= 0x1000) for Mouse Middle & Side buttons
    "mbutton": 0x1002,
    "xbutton1": 0x1003,
    "xbutton2": 0x1004,
}

# Modifier keycodes that fire kCGEventFlagsChanged instead of KeyDown/KeyUp on macOS, paired with their CGEventFlags mask
MODIFIER_FLAG_MASKS: dict[int, int] = {
    61: 0x00080000,   # Right Option (NX_ALTERNATEMASK; distinguished via keycode 61)
    58: 0x00080000,   # Left Option
    54: 0x00100000,   # Right Command (NX_COMMANDMASK; distinguished via keycode 54)
    55: 0x00100000,   # Left Command
    62: 0x00040000,   # Right Control (NX_CONTROLMASK)
    59: 0x00040000,   # Left Control
    60: 0x00020000,   # Right Shift (NX_SHIFTMASK)
    56: 0x00020000,   # Left Shift
    57: 0x00010000,   # CapsLock (NX_ALPHASHIFTMASK)
    63: 0x00800000,   # Fn / SecondaryFn (kCGEventFlagMaskSecondaryFn)
}

MAC_VK_FRIENDLY_NAMES: dict[int, str] = {
    61: "右 Option 键 (Right ⌥)",
    58: "左 Option 键 (Left ⌥)",
    54: "右 Command 键 (Right ⌘)",
    55: "左 Command 键 (Left ⌘)",
    63: "Fn / 地球键 (🌐)",
    57: "CapsLock 键 (⇪)",
    62: "右 Control 键 (Right ⌃)",
    59: "左 Control 键 (Left ⌃)",
    60: "右 Shift 键 (Right ⇧)",
    56: "左 Shift 键 (Left ⇧)",
    50: "~ 波浪键 (`)",
    49: "Space (空格键)",
    48: "Tab 键",
    122: "F1 键", 120: "F2 键", 99: "F3 键", 118: "F4 键",
    96: "F5 键",  97: "F6 键",  98: "F7 键", 100: "F8 键",
    101: "F9 键", 109: "F10 键", 103: "F11 键", 111: "F12 键",
    0x1002: "鼠标中键 (滚轮按下)",
    0x1003: "鼠标后退侧键 (XButton1)",
    0x1004: "鼠标前进侧键 (XButton2)",
}


def is_accessibility_trusted(prompt: bool = False) -> bool:
    if not HAS_MAC_NATIVE:
        return True
    try:
        if prompt:
            return bool(AXIsProcessTrustedWithOptions({"AXTrustedCheckOptionPrompt": True}))
        return bool(AXIsProcessTrusted())
    except Exception:
        return True


def open_macos_accessibility_settings() -> None:
    try:
        subprocess.Popen([
            "open",
            "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
        ])
    except Exception:
        pass


def parse_trigger_spec(spec: str) -> int:
    s = str(spec or "rmenu").strip().lower()
    if s in MAC_VK_MAPPING:
        return MAC_VK_MAPPING[s]
    if s.startswith("macvk:"):
        raw = s[6:].strip()
        try:
            return int(raw, 16) if raw.startswith("0x") else int(raw)
        except ValueError:
            return MAC_VK_MAPPING["rmenu"]
    return MAC_VK_MAPPING["rmenu"]


def format_trigger_spec(vk_code: int) -> str:
    for name, code in MAC_VK_MAPPING.items():
        if code == vk_code and name != "roption":
            return name
    return f"macvk:0x{vk_code:02X}"


def describe_trigger_spec(spec: str) -> str:
    vk = parse_trigger_spec(spec)
    return MAC_VK_FRIENDLY_NAMES.get(vk, f"自定义按键 (KeyCode {vk})")


def get_foreground_app_info() -> tuple[str, str]:
    """Return (app_name_lower, bundle_id_or_title) of the frontmost macOS application."""
    if not HAS_MAC_NATIVE:
        return ("", "")
    try:
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        if not app:
            return ("", "")
        name = str(app.localizedName() or "").lower()
        bundle = str(app.bundleIdentifier() or "")
        return (name, bundle)
    except Exception:
        return ("", "")


def is_ctrl_pressed(flags: int = 0) -> bool:
    return bool(flags & 0x00040000)  # kCGEventFlagMaskControl


def inject_unicode_text(text: str) -> None:
    """Inject arbitrary UTF-16 Unicode text directly at the macOS cursor via Quartz CGEvent.
    Zero clipboard pollution!
    """
    if not text or not HAS_MAC_NATIVE:
        return

    # Send in chunks of 16 characters so Electron/WebKit/Cocoa input buffers never drop characters
    chunk_len = 16
    for idx in range(0, len(text), chunk_len):
        chunk = text[idx : idx + chunk_len]
        if chunk == "\n":
            ev_down = Quartz.CGEventCreateKeyboardEvent(None, 36, True)  # Return key = 36
            ev_up = Quartz.CGEventCreateKeyboardEvent(None, 36, False)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev_down)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev_up)
            continue

        ev_down = Quartz.CGEventCreateKeyboardEvent(None, 0, True)
        Quartz.CGEventSetFlags(ev_down, 0)
        Quartz.CGEventKeyboardSetUnicodeString(ev_down, len(chunk), chunk)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev_down)

        ev_up = Quartz.CGEventCreateKeyboardEvent(None, 0, False)
        Quartz.CGEventSetFlags(ev_up, 0)
        Quartz.CGEventKeyboardSetUnicodeString(ev_up, len(chunk), chunk)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev_up)

        if idx + chunk_len < len(text):
            time.sleep(0.008)


def _send_cmd_c() -> None:
    if not HAS_MAC_NATIVE:
        return
    # kVK_ANSI_C = 8 with Command flag
    cmd_flag = Quartz.kCGEventFlagMaskCommand
    down = Quartz.CGEventCreateKeyboardEvent(None, 8, True)
    Quartz.CGEventSetFlags(down, cmd_flag)
    up = Quartz.CGEventCreateKeyboardEvent(None, 8, False)
    Quartz.CGEventSetFlags(up, cmd_flag)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, down)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, up)


def grab_selected_text_non_destructive() -> str:
    """Snapshot NSPasteboard string, trigger Cmd+C to inspect highlighted text, and restore pasteboard."""
    if not HAS_MAC_NATIVE:
        return ""
    try:
        pb = NSPasteboard.generalPasteboard()
        old_str = pb.stringForType_(NSPasteboardTypeString)
        old_change = pb.changeCount()
    except Exception:
        old_str = None
        old_change = -1

    time.sleep(0.015)
    _send_cmd_c()
    time.sleep(0.075)

    grabbed = ""
    try:
        pb = NSPasteboard.generalPasteboard()
        if pb.changeCount() != old_change:
            val = pb.stringForType_(NSPasteboardTypeString)
            if val:
                grabbed = str(val).strip()
            # Restore previous string
            pb.clearContents()
            if old_str is not None:
                pb.setString_forType_(old_str, NSPasteboardTypeString)
    except Exception:
        pass

    return grabbed


class GlobalHotkeyListener:
    """macOS Quartz CGEventTap listener supporting press-and-hold on modifier keys
    (Right Option ⌥, Right Command ⌘, Fn, CapsLock), standard keys, and Mouse side/middle buttons.
    Automatically re-enables tap if macOS temporarily disables it on timeout, and retries if Accessibility
    permission is granted while the app is open!
    """

    def __init__(
        self,
        get_trigger_key: Callable[[], str],
        is_allowed_cb: Callable[[], bool],
        on_press_cb: Callable[[bool], None],
        on_release_cb: Callable[[float], None],
    ):
        self._get_trigger_key = get_trigger_key
        self._is_allowed_cb = is_allowed_cb
        self._on_press_cb = on_press_cb
        self._on_release_cb = on_release_cb

        self._is_down = False
        self._down_ts = 0.0
        self._capture_cb: Optional[Callable[[Optional[str]], None]] = None
        self._stop_flag = False
        self._thread: Optional[threading.Thread] = None
        self._run_loop_ref = None
        self._tap_ref = None

    def start_key_capture(self, callback: Callable[[Optional[str]], None]) -> None:
        self._is_down = False
        self._capture_cb = callback

    def cancel_key_capture(self) -> None:
        self._capture_cb = None

    def start(self) -> None:
        if not HAS_MAC_NATIVE:
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop_flag = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_flag = True
        if HAS_MAC_NATIVE and self._run_loop_ref is not None:
            try:
                Quartz.CFRunLoopStop(self._run_loop_ref)
            except Exception:
                pass

    def _loop(self) -> None:
        # Prompt macOS Accessibility trust dialog on first launch if not yet trusted
        is_accessibility_trusted(prompt=True)

        while not self._stop_flag:
            mask = (
                Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown)
                | Quartz.CGEventMaskBit(Quartz.kCGEventKeyUp)
                | Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged)
                | Quartz.CGEventMaskBit(Quartz.kCGEventOtherMouseDown)
                | Quartz.CGEventMaskBit(Quartz.kCGEventOtherMouseUp)
            )

            tap = Quartz.CGEventTapCreate(
                Quartz.kCGSessionEventTap,
                Quartz.kCGHeadInsertEventTap,
                Quartz.kCGEventTapOptionDefault,
                mask,
                self._tap_callback,
                None,
            )
            if tap is None:
                # User hasn't toggled Accessibility switch yet; retry every 2s cleanly!
                time.sleep(2.0)
                continue

            self._tap_ref = tap
            source = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
            self._run_loop_ref = Quartz.CFRunLoopGetCurrent()
            Quartz.CFRunLoopAddSource(self._run_loop_ref, source, Quartz.kCFRunLoopCommonModes)
            Quartz.CGEventTapEnable(tap, True)
            Quartz.CFRunLoopRun()
            break

    def _tap_callback(self, proxy, event_type, event, refcon):
        # Re-enable tap if macOS disabled it due to timeout
        if event_type in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
            if self._tap_ref is not None:
                Quartz.CGEventTapEnable(self._tap_ref, True)
            return event

        flags = int(Quartz.CGEventGetFlags(event))

        # Handle Mouse Middle / Side Buttons
        if event_type in (Quartz.kCGEventOtherMouseDown, Quartz.kCGEventOtherMouseUp):
            btn_num = int(Quartz.CGEventGetIntegerValueField(event, Quartz.kCGMouseEventButtonNumber))
            # macOS button 2 = middle, 3 = back (xbutton1), 4 = forward (xbutton2)
            syn_vk = {2: 0x1002, 3: 0x1003, 4: 0x1004}.get(btn_num)
            if syn_vk is None:
                return event

            if self._capture_cb is not None and event_type == Quartz.kCGEventOtherMouseDown:
                cb = self._capture_cb
                self._capture_cb = None
                spec = format_trigger_spec(syn_vk)
                threading.Thread(target=cb, args=(spec,), daemon=True).start()
                return None

            target_vk = parse_trigger_spec(self._get_trigger_key())
            if syn_vk == target_vk:
                if event_type == Quartz.kCGEventOtherMouseDown and not self._is_down:
                    if not self._is_allowed_cb():
                        return event
                    self._is_down = True
                    self._down_ts = time.perf_counter()
                    threading.Thread(target=self._on_press_cb, args=(is_ctrl_pressed(flags),), daemon=True).start()
                    return None
                elif event_type == Quartz.kCGEventOtherMouseUp and self._is_down:
                    self._is_down = False
                    held_ms = (time.perf_counter() - self._down_ts) * 1000.0
                    threading.Thread(target=self._on_release_cb, args=(held_ms,), daemon=True).start()
                    return None
            return event

        keycode = int(Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode))

        # 1. Interactive Key Capture Mode
        if self._capture_cb is not None:
            if event_type == Quartz.kCGEventKeyDown:
                cb = self._capture_cb
                self._capture_cb = None
                if keycode == 53:  # ESC cancels
                    threading.Thread(target=cb, args=(None,), daemon=True).start()
                else:
                    threading.Thread(target=cb, args=(format_trigger_spec(keycode),), daemon=True).start()
                return None
            elif event_type == Quartz.kCGEventFlagsChanged and keycode in MODIFIER_FLAG_MASKS:
                mask = MODIFIER_FLAG_MASKS[keycode]
                if bool(flags & mask):  # Capture on modifier press
                    cb = self._capture_cb
                    self._capture_cb = None
                    threading.Thread(target=cb, args=(format_trigger_spec(keycode),), daemon=True).start()
                    return None

        target_vk = parse_trigger_spec(self._get_trigger_key())

        # 2. Modifier Key Press-and-Hold (Right Option ⌥, Right Command ⌘, Fn, CapsLock, Right Control)
        if event_type == Quartz.kCGEventFlagsChanged and keycode == target_vk and keycode in MODIFIER_FLAG_MASKS:
            mask = MODIFIER_FLAG_MASKS[keycode]
            now_pressed = bool(flags & mask)
            if now_pressed and not self._is_down:
                if not self._is_allowed_cb():
                    return event
                self._is_down = True
                self._down_ts = time.perf_counter()
                smart = is_ctrl_pressed(flags) if target_vk not in (59, 62) else False
                threading.Thread(target=self._on_press_cb, args=(smart,), daemon=True).start()
                return event
            elif (not now_pressed) and self._is_down:
                self._is_down = False
                held_ms = (time.perf_counter() - self._down_ts) * 1000.0
                threading.Thread(target=self._on_release_cb, args=(held_ms,), daemon=True).start()
                return event

        # 3. Regular Non-Modifier Key Press-and-Hold (F1~F12, `~, etc.)
        if target_vk not in MODIFIER_FLAG_MASKS and keycode == target_vk:
            if event_type == Quartz.kCGEventKeyDown:
                is_autorepeat = bool(Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventAutorepeat))
                if not is_autorepeat and not self._is_down:
                    if not self._is_allowed_cb():
                        return event
                    self._is_down = True
                    self._down_ts = time.perf_counter()
                    threading.Thread(target=self._on_press_cb, args=(is_ctrl_pressed(flags),), daemon=True).start()
                return None
            elif event_type == Quartz.kCGEventKeyUp and self._is_down:
                self._is_down = False
                held_ms = (time.perf_counter() - self._down_ts) * 1000.0
                threading.Thread(target=self._on_release_cb, args=(held_ms,), daemon=True).start()
                return None

        return event