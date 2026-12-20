"""Native Windows confirmation dialog for risky local MCP drive actions.

Uses Win32 MessageBoxW directly via ctypes (no subprocess, <5ms latency),
defaults to "No" (MB_DEFBUTTON2) for fail-closed safety, and restores focus
to the previous foreground window when the user approves so the action lands
on the intended target.
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

MB_YESNO = 0x00000004
MB_ICONWARNING = 0x00000030
MB_DEFBUTTON2 = 0x00000100
MB_SYSTEMMODAL = 0x00001000
MB_SETFOREGROUND = 0x00010000
MB_TOPMOST = 0x00040000
IDYES = 6


def _sanitize_summary(text: str, limit: int = 320) -> str:
    if not isinstance(text, str):
        text = str(text)
    cleaned = "".join(ch for ch in text if ch == "\n" or (ord(ch) >= 0x20 and ord(ch) != 0x7F))
    return cleaned.strip()[:limit] or "(action)"


def confirm_action_win(summary: str, title: str = "Freefall — Confirmar acción") -> bool:
    """Show a TopMost Yes/No dialog (default No). Returns True only if user clicks Yes."""
    if sys.platform != "win32":
        return False
    safe_summary = _sanitize_summary(summary)
    safe_title = _sanitize_summary(title, limit=80)
    body = (
        "Antigravity + Freefall solicita ejecutar una acción delicada:\n\n"
        f"{safe_summary}\n\n"
        "¿Deseas permitir esta acción?"
    )
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
        user32.MessageBoxW.restype = ctypes.c_int

        prev_hwnd = user32.GetForegroundWindow()
        flags = MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2 | MB_SYSTEMMODAL | MB_SETFOREGROUND | MB_TOPMOST
        res = int(user32.MessageBoxW(None, body, safe_title, flags))
        approved = res == IDYES
        if approved and prev_hwnd:
            user32.SetForegroundWindow(prev_hwnd)
            time.sleep(0.05)
        return approved
    except Exception:
        return False
