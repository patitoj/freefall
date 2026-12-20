"""Unit tests for native Windows confirmation dialog and clipboard-paste typing."""

import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import brain_host
from freefall.act import windows as W
from freefall.act.events import OSEvent
from freefall.commands import parse_line
from freefall.confirm_win import IDYES, _sanitize_summary, confirm_action_win
from freefall.config import Config
from freefall.safety.gate import Verdict
from freefall.server.dispatch import WireGate
from freefall.server.session import Session


class TestConfirmWin(unittest.TestCase):
    def test_sanitize_summary_strips_control_chars_and_clamps(self):
        self.assertEqual(_sanitize_summary("  press ctrl+w\x00\x07\nline2  "), "press ctrl+w\nline2")
        self.assertEqual(_sanitize_summary(""), "(action)")
        self.assertEqual(len(_sanitize_summary("x" * 500, limit=50)), 50)

    def test_confirm_action_approves_on_idyes_and_restores_foreground(self):
        fake_u32 = MagicMock()
        fake_u32.GetForegroundWindow.return_value = 999
        fake_u32.MessageBoxW.return_value = IDYES
        with (
            patch("freefall.confirm_win.sys.platform", "win32"),
            patch("freefall.confirm_win.ctypes.WinDLL", return_value=fake_u32),
            patch("freefall.confirm_win.time.sleep"),
        ):
            self.assertTrue(confirm_action_win("press shift+delete"))
        fake_u32.SetForegroundWindow.assert_called_once_with(999)

    def test_confirm_action_denies_on_no_without_stealing_focus(self):
        fake_u32 = MagicMock()
        fake_u32.GetForegroundWindow.return_value = 999
        fake_u32.MessageBoxW.return_value = 7  # IDNO
        with (
            patch("freefall.confirm_win.sys.platform", "win32"),
            patch("freefall.confirm_win.ctypes.WinDLL", return_value=fake_u32),
        ):
            self.assertFalse(confirm_action_win("press alt+f4"))
        fake_u32.SetForegroundWindow.assert_not_called()

    def test_confirm_action_non_windows_fails_closed(self):
        with patch("freefall.confirm_win.sys.platform", "linux"):
            self.assertFalse(confirm_action_win("press cmd+q"))


def test_high_risk_verdict_calls_native_confirm_and_denies_when_declined(monkeypatch):
    brain_host.as_brain_host(monkeypatch, "windows")
    fake_monitor = MagicMock()
    fake_monitor.start.return_value = fake_monitor
    fake_monitor.error = None

    async def run():
        with (
            patch.dict(os.environ, {"FREEFALL_MCP_LOCAL_LIVE": "1"}, clear=False),
            patch("freefall.server.session.UserInputMonitor", return_value=fake_monitor),
            patch("freefall.server.dispatch.sys.platform", "win32"),
            patch("freefall.confirm_win.confirm_action_win", return_value=False) as confirm_mock,
        ):
            s = Session(Config())
            try:
                s.platform = "windows"
                s.cmd_id = "c_000000000001"
                await s.call("set_mode", mode="drive")
                gate = WireGate(s, decider=None)
                cmd = parse_line("press shift+delete")
                v = await gate.finalize(cmd, Verdict("confirm", "deletes selected item"))
                confirm_mock.assert_called_once()
                assert v.action == "deny"
                assert "declined by user" in v.reason
            finally:
                await s.close()

    asyncio.run(run())


def test_high_risk_verdict_allows_when_user_clicks_yes(monkeypatch):
    brain_host.as_brain_host(monkeypatch, "windows")
    fake_monitor = MagicMock()
    fake_monitor.start.return_value = fake_monitor
    fake_monitor.error = None

    async def run():
        with (
            patch.dict(os.environ, {"FREEFALL_MCP_LOCAL_LIVE": "1"}, clear=False),
            patch("freefall.server.session.UserInputMonitor", return_value=fake_monitor),
            patch("freefall.server.dispatch.sys.platform", "win32"),
            patch("freefall.confirm_win.confirm_action_win", return_value=True) as confirm_mock,
        ):
            s = Session(Config())
            try:
                s.platform = "windows"
                s.cmd_id = "c_000000000001"
                await s.call("set_mode", mode="drive")
                gate = WireGate(s, decider=None)
                cmd = parse_line("press shift+delete")
                v = await gate.finalize(cmd, Verdict("confirm", "deletes selected item"))
                confirm_mock.assert_called_once()
                assert v.action == "allow"
            finally:
                await s.close()

    asyncio.run(run())


def test_close_shortcut_prompts_native_confirm_exactly_once(monkeypatch):
    brain_host.as_brain_host(monkeypatch, "windows")
    fake_monitor = MagicMock()
    fake_monitor.start.return_value = fake_monitor
    fake_monitor.error = None

    async def run():
        with (
            patch.dict(os.environ, {"FREEFALL_MCP_LOCAL_LIVE": "1"}, clear=False),
            patch("freefall.server.session.UserInputMonitor", return_value=fake_monitor),
            patch("freefall.server.dispatch.sys.platform", "win32"),
            patch("freefall.confirm_win.confirm_action_win", return_value=True) as confirm_mock,
        ):
            s = Session(Config())
            try:
                s.platform = "windows"
                s.cmd_id = "c_000000000001"
                await s.call("set_mode", mode="drive")
                gate = WireGate(s, decider=None)
                cmd = parse_line("press ctrl+w")
                v = await gate.finalize(cmd, Verdict("confirm", "closes window/tab"))
                confirm_mock.assert_called_once()
                assert v.action == "allow"
            finally:
                await s.close()

    asyncio.run(run())


class TestWireGateLocalNativeConfirm(unittest.IsolatedAsyncioTestCase):
    async def test_monitor_startup_error_refuses_drive_mode(self):
        bad_monitor = MagicMock()
        bad_monitor.start.return_value = bad_monitor
        bad_monitor.error = "hook failed"
        with (
            patch.dict(os.environ, {"FREEFALL_MCP_LOCAL_LIVE": "1"}, clear=False),
            patch("freefall.server.session.UserInputMonitor", return_value=bad_monitor),
        ):
            s = Session(Config())
            try:
                with self.assertRaisesRegex(ValueError, "without kill switch"):
                    await s.call("set_mode", mode="drive")
                self.assertEqual(s.mode, "dry-run")
                self.assertIsNone(s.monitor)
                bad_monitor.stop.assert_called_once()
            finally:
                await s.close()


class TestWindowsClipboardPaste(unittest.TestCase):
    def _make_fake_backend(self, *, fmt_count=0, has_unicode=False, saved_text=None):
        b = W.WindowsBackend.__new__(W.WindowsBackend)
        written = []
        dispatched = []
        emptied = []

        b._user32 = SimpleNamespace(
            MapVirtualKeyW=lambda vk, mode: 0x2F if vk == W.VK_NAMES["v"] else 0x1D,
            OpenClipboard=lambda hwnd: True,
            CloseClipboard=lambda: True,
            EmptyClipboard=lambda: emptied.append(True) or True,
            CountClipboardFormats=lambda: fmt_count,
            IsClipboardFormatAvailable=lambda fmt: has_unicode and fmt == W.CF_UNICODETEXT,
            GetClipboardData=lambda fmt: 1001 if has_unicode else 0,
            SetClipboardData=lambda fmt, h: h,
        )
        b._kernel32 = SimpleNamespace(
            GlobalLock=lambda h: 2002,
            GlobalUnlock=lambda h: True,
        )
        b._set_clipboard_unicode = lambda text, *, transient=False: written.append((text, transient)) or True
        b._dispatch = dispatched.extend
        return b, written, dispatched, emptied

    def test_long_text_pastes_via_ctrl_v_and_restores_previous_text(self):
        b, written, dispatched, _ = self._make_fake_backend(fmt_count=1, has_unicode=True)
        long_text = "Texto largo con acentos: áéíóú ñ ¿¡ — prueba rápida."
        with (
            patch("freefall.act.windows.ctypes.wstring_at", return_value="clipboard original"),
            patch("freefall.act.windows.time.sleep"),
        ):
            b.post(OSEvent("unicode", text=long_text))

        # Wrote transient pasted text, sent Ctrl+V (4 VK events), then restored original clipboard
        self.assertEqual(written, [(long_text, True), ("clipboard original", False)])
        self.assertEqual([d.ki.wVk for d in dispatched], [W.VK_NAMES["control"], W.VK_NAMES["v"], W.VK_NAMES["v"], W.VK_NAMES["control"]])

    def test_open_clipboard_retries_on_transient_lock(self):
        b, written, _, _ = self._make_fake_backend(fmt_count=0, has_unicode=False)
        calls = {"n": 0}

        def flaky_open(_hwnd):
            calls["n"] += 1
            return calls["n"] >= 3  # fails twice, succeeds on 3rd try

        b._user32.OpenClipboard = flaky_open
        long_text = "Texto largo que supera una contención breve del portapapeles."
        with patch("freefall.act.windows.time.sleep"):
            b.post(OSEvent("unicode", text=long_text))
        self.assertEqual(written, [(long_text, True)])
        self.assertGreaterEqual(calls["n"], 3)

    def test_preserves_non_text_clipboard_by_falling_back_to_typing(self):
        # Clipboard holds an image (fmt_count=2, has_unicode=False): must NOT clobber!
        b, written, dispatched, _ = self._make_fake_backend(fmt_count=2, has_unicode=False)
        long_text = "No borrar la imagen copiada en el portapapeles!"
        with patch("freefall.act.windows.time.sleep"):
            b.post(OSEvent("unicode", text=long_text))
        self.assertEqual(written, [])
        # Fell back to character-by-character typing (2 events per BMP char)
        self.assertEqual(len(dispatched), len(long_text) * 2)

    def test_short_text_and_env_opt_out_skip_clipboard(self):
        b, written, _, _ = self._make_fake_backend(fmt_count=0, has_unicode=False)
        with patch("freefall.act.windows.time.sleep"):
            b.post(OSEvent("unicode", text="corto"))
        self.assertEqual(written, [])

        long_text = "Texto largo pero con FREEFALL_WINDOWS_NO_PASTE activo."
        with (
            patch.dict(os.environ, {"FREEFALL_WINDOWS_NO_PASTE": "1"}, clear=False),
            patch("freefall.act.windows.time.sleep"),
        ):
            b.post(OSEvent("unicode", text=long_text))
        self.assertEqual(written, [])


if __name__ == "__main__":
    unittest.main()
