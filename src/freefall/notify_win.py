"""Windows completion notifier: sound + tray notification + focus Antigravity."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from ctypes import wintypes

SW_RESTORE = 9
CREATE_NO_WINDOW = 0x08000000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

# Fully static PowerShell script: caller-supplied text is passed strictly via
# environment variables (never interpolated into the command string).
_TOAST_PS_SCRIPT = (
    "Add-Type -AssemblyName System.Windows.Forms; "
    "Add-Type -AssemblyName System.Drawing; "
    "$n = New-Object System.Windows.Forms.NotifyIcon; "
    "$n.Icon = [System.Drawing.SystemIcons]::Information; "
    "$n.BalloonTipIcon = 'Info'; "
    "$n.BalloonTipTitle = $env:FREEFALL_NOTIFY_TITLE; "
    "$n.BalloonTipText = $env:FREEFALL_NOTIFY_MESSAGE; "
    "$n.Visible = $true; "
    "$n.ShowBalloonTip(4000); "
    "Start-Sleep -Seconds 5; "
    "$n.Dispose()"
)


def _powershell_exe() -> str:
    """Resolve the full System32 Windows PowerShell path to avoid PATH hijacking (CWE-427)."""
    sys_root = os.environ.get("SystemRoot") or r"C:\Windows"
    candidate = os.path.join(sys_root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return candidate if os.path.isfile(candidate) else "powershell"


def _sanitize_text(value: str, limit: int) -> str:
    """Strip ASCII control characters and clamp length for Windows tray limits."""
    if not isinstance(value, str):
        value = str(value)
    cleaned = "".join(ch for ch in value if ord(ch) >= 0x20 and ord(ch) != 0x7F)
    return cleaned.strip()[:limit]


def _play_sound() -> bool:
    """Play a gentle native Windows notification sound."""
    if sys.platform != "win32":
        return False
    try:
        import winsound

        winsound.MessageBeep(winsound.MB_ICONASTERISK)
        return True
    except Exception:
        return False


def _process_basename(kernel32, pid: int) -> str:
    if pid <= 0:
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
    finally:
        kernel32.CloseHandle(handle)
    return ""


def _focus_window_by_title(substring: str = "Antigravity") -> bool:
    """Bring the Antigravity window to the front. Prefers matching the actual
    Antigravity.exe process so browser tabs or documents containing the word
    'Antigravity' do not steal focus; falls back to title match."""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        enum_proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [enum_proc_t, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        user32.AttachThreadInput.restype = wintypes.BOOL
        user32.BringWindowToTop.argtypes = [wintypes.HWND]
        user32.BringWindowToTop.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL

        kernel32.GetCurrentThreadId.argtypes = []
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL

        target_lower = substring.lower()
        target_exe = f"{target_lower}.exe"
        proc_matches: list[int] = []
        title_matches: list[int] = []

        @enum_proc_t
        def enum_cb(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.lower()
            if target_lower not in title:
                return True
            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if _process_basename(kernel32, int(pid.value)) == target_exe:
                proc_matches.append(hwnd)
                return False
            title_matches.append(hwnd)
            return True

        user32.EnumWindows(enum_cb, 0)
        hwnd = proc_matches[0] if proc_matches else (title_matches[0] if title_matches else 0)
        if not hwnd:
            return False

        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)

        fg_hwnd = user32.GetForegroundWindow()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        cur_tid = kernel32.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(fg_tid, cur_tid, False)
        return True
    except Exception:
        return False


def _show_windows_toast(title: str, message: str) -> bool:
    """Show a non-blocking Windows system tray notification banner."""
    if sys.platform != "win32":
        return False
    safe_title = _sanitize_text(title, 63) or "Freefall"
    safe_msg = _sanitize_text(message, 255) or "Done."
    env = os.environ.copy()
    env["FREEFALL_NOTIFY_TITLE"] = safe_title
    env["FREEFALL_NOTIFY_MESSAGE"] = safe_msg
    try:
        subprocess.Popen(
            [_powershell_exe(), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", _TOAST_PS_SCRIPT],
            env=env,
            creationflags=CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        return False


def notify_done(
    title: str = "Antigravity + Freefall",
    message: str = "Tarea terminada. Ya puedes usar el mouse y teclado.",
    focus_antigravity: bool = True,
) -> dict[str, bool]:
    """Alert the user that desktop automation finished and return focus to Antigravity."""
    sound_ok = _play_sound()
    toast_ok = _show_windows_toast(title, message)
    focused = _focus_window_by_title("Antigravity") if focus_antigravity else False
    return {
        "sound": sound_ok,
        "notification": toast_ok,
        "focused_antigravity": focused,
    }
