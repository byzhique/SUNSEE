"""Win32 low-level integration for SUNSEE · 声息:
1. Active foreground process detection & Game Guard
2. Pure Unicode text injection via SendInput (KEYEVENTF_UNICODE) — 100% zero clipboard pollution!
3. Clipboard transaction snapshot & restore (used only for Mode 3: grabbing selected text to rewrite)
4. Global Low-Level Keyboard & Mouse Hook (WH_KEYBOARD_LL / WH_MOUSE_LL) supporting Right Alt, CapsLock, F9, Mouse XButtons.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
import time
from typing import Callable, Optional
import psutil
import pyperclip

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# Virtual-Key Codes & Friendly Display Names
VK_MAPPING = {
    "rmenu": 0xA5,      # Right Alt
    "lmenu": 0xA4,      # Left Alt
    "capital": 0x14,    # CapsLock
    "rcontrol": 0xA3,   # Right Ctrl
    "lcontrol": 0xA2,   # Left Ctrl
    "rshift": 0xA1,     # Right Shift
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73,
    "f5": 0x74, "f6": 0x75, "f7": 0x76, "f8": 0x77,
    "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    "oem_3": 0xC0,      # `~ 波浪键
    "insert": 0x2D,
    "pause": 0x13,
    "scroll": 0x91,
    "mbutton": 0x04,    # Mouse Middle Button
    "xbutton1": 0x05,   # Mouse Back
    "xbutton2": 0x06,   # Mouse Forward
}

VK_FRIENDLY_NAMES: dict[int, str] = {
    0xA5: "右 Alt (Right Alt)",
    0xA4: "左 Alt (Left Alt)",
    0x14: "CapsLock (大写锁定)",
    0xA3: "右 Ctrl (Right Ctrl)",
    0xA2: "左 Ctrl (Left Ctrl)",
    0xA1: "右 Shift (Right Shift)",
    0xA0: "左 Shift (Left Shift)",
    0x20: "Space (空格键)",
    0x09: "Tab 键",
    0xC0: "~ 波浪键 (`)",
    0x2D: "Insert 键",
    0x2E: "Delete 键",
    0x24: "Home 键",
    0x23: "End 键",
    0x21: "PageUp 键",
    0x22: "PageDown 键",
    0x13: "Pause 键",
    0x91: "ScrollLock 键",
    0x04: "鼠标中键 (滚轮按下)",
    0x05: "鼠标后退侧键 (XButton1)",
    0x06: "鼠标前进侧键 (XButton2)",
    **{0x70 + i: f"F{i + 1} 键" for i in range(12)},
    **{0x30 + i: f"数字键 {i}" for i in range(10)},
    **{0x41 + i: f"字母键 {chr(65 + i)}" for i in range(26)},
    **{0x60 + i: f"小键盘 {i}" for i in range(10)},
}


def parse_trigger_spec(spec: str) -> int:
    """Convert config trigger_key (e.g. 'rmenu' or 'vk:0xA3' or 'vk:163') into a Win32 Virtual-Key int."""
    s = str(spec or "mbutton").strip().lower()
    if s in VK_MAPPING:
        return VK_MAPPING[s]
    if s.startswith("vk:"):
        raw = s[3:].strip()
        try:
            return int(raw, 16) if raw.startswith("0x") else int(raw)
        except ValueError:
            return 0x04
    return 0x04


def format_trigger_spec(vk_code: int) -> str:
    for name, code in VK_MAPPING.items():
        if code == vk_code:
            return name
    return f"vk:0x{vk_code:02X}"


def describe_trigger_spec(spec: str) -> str:
    vk = parse_trigger_spec(spec)
    return VK_FRIENDLY_NAMES.get(vk, f"自定义按键 (VK 0x{vk:02X})")

VK_CONTROL = 0x11
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_SHIFT = 0x10
VK_C = 0x43
VK_V = 0x56

# SendInput structures
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

ULONG_PTR = wintypes.WPARAM


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


def get_foreground_app_info() -> tuple[str, str]:
    """Return (process_name_lower, window_title) of the currently focused window."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ("", "")

    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    title = buf.value

    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    proc_name = ""
    if pid.value:
        try:
            proc_name = psutil.Process(pid.value).name().lower()
        except Exception:
            proc_name = ""
    return (proc_name, title)


def is_ctrl_pressed() -> bool:
    return bool(
        (user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
        or (user32.GetAsyncKeyState(VK_LCONTROL) & 0x8000)
        or (user32.GetAsyncKeyState(VK_RCONTROL) & 0x8000)
    )


def inject_unicode_text(text: str) -> bool:
    """Inject arbitrary UTF-16 text directly into the focused cursor via Win32 SendInput.
    Does NOT touch or overwrite the user's clipboard!
    Returns False if SendInput was blocked (e.g. UIPI when focused window runs as Administrator).
    """
    if not text:
        return True

    # Encode as UTF-16LE code units so emojis & CJK characters work seamlessly
    utf16_bytes = text.encode("utf-16-le")
    code_units = [
        int.from_bytes(utf16_bytes[i : i + 2], "little")
        for i in range(0, len(utf16_bytes), 2)
    ]

    inputs = []
    for unit in code_units:
        if unit == 0x000D:
            continue
        if unit == 0x000A:
            # Shift+Enter or Enter depending on standard newline
            down = INPUT(type=INPUT_KEYBOARD)
            down.union.ki = KEYBDINPUT(wVk=0x0D, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
            up = INPUT(type=INPUT_KEYBOARD)
            up.union.ki = KEYBDINPUT(wVk=0x0D, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
            inputs.extend([down, up])
            continue

        down = INPUT(type=INPUT_KEYBOARD)
        down.union.ki = KEYBDINPUT(
            wVk=0, wScan=unit, dwFlags=KEYEVENTF_UNICODE, time=0, dwExtraInfo=0
        )
        up = INPUT(type=INPUT_KEYBOARD)
        up.union.ki = KEYBDINPUT(
            wVk=0,
            wScan=unit,
            dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
            time=0,
            dwExtraInfo=0,
        )
        inputs.extend([down, up])

    if not inputs:
        return True

    # Send in chunks of 120 events to prevent input buffer overflow in Electron/CEF apps
    chunk_size = 120
    total_sent = 0
    for idx in range(0, len(inputs), chunk_size):
        chunk = inputs[idx : idx + chunk_size]
        arr = (INPUT * len(chunk))(*chunk)
        sent = user32.SendInput(len(chunk), ctypes.byref(arr), ctypes.sizeof(INPUT))
        total_sent += int(sent or 0)
        if idx + chunk_size < len(inputs):
            time.sleep(0.008)
    return total_sent > 0


def is_process_elevated() -> bool:
    """Return True if SUNSEE itself is running with Administrator privileges."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def is_foreground_window_elevated() -> bool:
    """Return True if the currently focused window belongs to an elevated (Administrator) process."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return False
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return False

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    TOKEN_QUERY = 0x0008
    TokenElevation = 20

    kernel32_api = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32_api = ctypes.WinDLL("advapi32", use_last_error=True)

    h_proc = kernel32_api.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not h_proc:
        # Access denied (5) from non-elevated caller indicates higher-privilege / protected process
        return ctypes.get_last_error() == 5

    try:
        h_tok = wintypes.HANDLE()
        if not advapi32_api.OpenProcessToken(h_proc, TOKEN_QUERY, ctypes.byref(h_tok)):
            return ctypes.get_last_error() == 5
        try:
            elevated = wintypes.DWORD(0)
            ret_len = wintypes.DWORD(0)
            ok = advapi32_api.GetTokenInformation(
                h_tok,
                TokenElevation,
                ctypes.byref(elevated),
                ctypes.sizeof(elevated),
                ctypes.byref(ret_len),
            )
            return bool(ok and elevated.value != 0)
        finally:
            kernel32_api.CloseHandle(h_tok)
    finally:
        kernel32_api.CloseHandle(h_proc)


def relaunch_as_admin(script_path: str = "") -> bool:
    """Trigger Windows UAC prompt to relaunch SUNSEE with Administrator privileges."""
    import sys as _sys
    from pathlib import Path as _Path
    if getattr(_sys, "frozen", False):
        exe = str(_Path(_sys.executable).resolve())
        params = ""
        cwd = str(_Path(exe).parent)
    else:
        exe_candidate = _Path(_sys.executable).resolve()
        pythonw = exe_candidate.with_name("pythonw.exe")
        exe = str(pythonw if pythonw.exists() else exe_candidate)
        main_py = script_path or str(_Path(__file__).resolve().parent / "main.py")
        params = f'"{main_py}"'
        cwd = str(_Path(main_py).parent)

    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, cwd, 1)
    return int(ret) > 32


def _send_vk_combo(modifier_vk: int, key_vk: int) -> None:
    events = []
    for vk, flags in [
        (modifier_vk, 0),
        (key_vk, 0),
        (key_vk, KEYEVENTF_KEYUP),
        (modifier_vk, KEYEVENTF_KEYUP),
    ]:
        inp = INPUT(type=INPUT_KEYBOARD)
        inp.union.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
        events.append(inp)
    arr = (INPUT * len(events))(*events)
    user32.SendInput(len(events), ctypes.byref(arr), ctypes.sizeof(INPUT))


def grab_selected_text_non_destructive() -> str:
    """Temporarily snapshot text clipboard, send Ctrl+C to see if user highlighted text,
    and immediately restore original clipboard text.
    """
    try:
        old_clip = pyperclip.paste()
    except Exception:
        old_clip = ""

    sentinel = ""
    try:
        pyperclip.copy(sentinel)
    except Exception:
        return ""

    time.sleep(0.02)
    _send_vk_combo(VK_CONTROL, VK_C)
    time.sleep(0.07)

    try:
        grabbed = pyperclip.paste()
    except Exception:
        grabbed = ""

    # Restore previous clipboard
    try:
        if old_clip:
            pyperclip.copy(old_clip)
    except Exception:
        pass

    return grabbed.strip() if grabbed and grabbed != sentinel else ""


# Low-Level Hook definitions
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_XBUTTONDOWN = 0x020B
WM_XBUTTONUP = 0x020C
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_QUIT = 0x0012


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = ctypes.c_ssize_t
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL


class GlobalHotkeyListener:
    """Listens for press-and-hold on Right Alt (or CapsLock / F9 / Mouse XButton)
    using native Win32 hooks without third-party admin-only hook libraries.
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
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._kb_hook = None
        self._ms_hook = None
        self._kb_proc_ref = None
        self._ms_proc_ref = None

    def start_key_capture(self, callback: Callable[[Optional[str]], None]) -> None:
        """Game-style keybind capture: next physical key or mouse side/middle button binds immediately. ESC cancels."""
        self._is_down = False
        self._capture_cb = callback

    def cancel_key_capture(self) -> None:
        self._capture_cb = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)

    def _run_loop(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()

        def kb_callback(nCode, wParam, lParam):
            if nCode >= 0:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                is_injected = bool(kb.flags & 0x10)
                if not is_injected:
                    # 1. Interactive Game-Style Key Capture Mode
                    if self._capture_cb is not None:
                        if wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                            cb = self._capture_cb
                            self._capture_cb = None
                            if kb.vkCode == 0x1B:  # ESC cancels
                                threading.Thread(target=cb, args=(None,), daemon=True).start()
                            else:
                                spec = format_trigger_spec(int(kb.vkCode))
                                threading.Thread(target=cb, args=(spec,), daemon=True).start()
                            return 1
                        elif wParam in (WM_KEYUP, WM_SYSKEYUP):
                            return 1

                    # 2. Normal Trigger Mode
                    target_vk = parse_trigger_spec(self._get_trigger_key())
                    if target_vk not in (0x04, 0x05, 0x06) and kb.vkCode == target_vk:
                        if wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                            if not self._is_down:
                                if not self._is_allowed_cb():
                                    return user32.CallNextHookEx(self._kb_hook, nCode, wParam, lParam)
                                self._is_down = True
                                self._down_ts = time.perf_counter()
                                smart = is_ctrl_pressed() if target_vk not in (0xA2, 0xA3, 0x11) else False
                                threading.Thread(target=self._on_press_cb, args=(smart,), daemon=True).start()
                            return 1
                        elif wParam in (WM_KEYUP, WM_SYSKEYUP):
                            if self._is_down:
                                self._is_down = False
                                held_ms = (time.perf_counter() - self._down_ts) * 1000.0
                                if target_vk == 0x14 and held_ms < 280:
                                    self._tap_capslock()
                                threading.Thread(target=self._on_release_cb, args=(held_ms,), daemon=True).start()
                                return 1
            return user32.CallNextHookEx(self._kb_hook, nCode, wParam, lParam)

        def ms_callback(nCode, wParam, lParam):
            if nCode >= 0:
                ms = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                # 1. Interactive Mouse Side / Middle Button Capture Mode
                if self._capture_cb is not None:
                    if wParam == WM_MBUTTONDOWN:
                        cb = self._capture_cb
                        self._capture_cb = None
                        threading.Thread(target=cb, args=("mbutton",), daemon=True).start()
                        return 1
                    if wParam == WM_XBUTTONDOWN:
                        xbtn = (ms.mouseData >> 16) & 0xFFFF
                        cb = self._capture_cb
                        self._capture_cb = None
                        spec = "xbutton1" if xbtn == 1 else "xbutton2"
                        threading.Thread(target=cb, args=(spec,), daemon=True).start()
                        return 1

                # 2. Normal Mouse Trigger Mode
                target_vk = parse_trigger_spec(self._get_trigger_key())
                if target_vk == 0x04:  # Middle mouse button
                    if wParam == WM_MBUTTONDOWN and not self._is_down:
                        if not self._is_allowed_cb():
                            return user32.CallNextHookEx(self._ms_hook, nCode, wParam, lParam)
                        self._is_down = True
                        self._down_ts = time.perf_counter()
                        threading.Thread(target=self._on_press_cb, args=(is_ctrl_pressed(),), daemon=True).start()
                        return 1
                    elif wParam == WM_MBUTTONUP and self._is_down:
                        self._is_down = False
                        held_ms = (time.perf_counter() - self._down_ts) * 1000.0
                        threading.Thread(target=self._on_release_cb, args=(held_ms,), daemon=True).start()
                        return 1
                elif target_vk in (0x05, 0x06):
                    xbtn = (ms.mouseData >> 16) & 0xFFFF
                    want_btn = 1 if target_vk == 0x05 else 2
                    if xbtn == want_btn:
                        if wParam == WM_XBUTTONDOWN and not self._is_down:
                            if not self._is_allowed_cb():
                                return user32.CallNextHookEx(self._ms_hook, nCode, wParam, lParam)
                            self._is_down = True
                            self._down_ts = time.perf_counter()
                            threading.Thread(target=self._on_press_cb, args=(is_ctrl_pressed(),), daemon=True).start()
                            return 1
                        elif wParam == WM_XBUTTONUP and self._is_down:
                            self._is_down = False
                            held_ms = (time.perf_counter() - self._down_ts) * 1000.0
                            threading.Thread(target=self._on_release_cb, args=(held_ms,), daemon=True).start()
                            return 1
            return user32.CallNextHookEx(self._ms_hook, nCode, wParam, lParam)

        self._kb_proc_ref = HOOKPROC(kb_callback)
        self._ms_proc_ref = HOOKPROC(ms_callback)
        self._kb_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kb_proc_ref, None, 0)
        self._ms_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._ms_proc_ref, None, 0)

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        if self._kb_hook:
            user32.UnhookWindowsHookEx(self._kb_hook)
        if self._ms_hook:
            user32.UnhookWindowsHookEx(self._ms_hook)

    @staticmethod
    def _tap_capslock() -> None:
        down = INPUT(type=INPUT_KEYBOARD)
        down.union.ki = KEYBDINPUT(wVk=0x14, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)
        up = INPUT(type=INPUT_KEYBOARD)
        up.union.ki = KEYBDINPUT(wVk=0x14, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)
        arr = (INPUT * 2)(down, up)
        user32.SendInput(2, ctypes.byref(arr), ctypes.sizeof(INPUT))