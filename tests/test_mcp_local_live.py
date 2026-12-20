"""Tests for opt-in local live execution in standalone MCP sessions."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from freefall.act import windows as W
from freefall.act.quartz import DryRunBackend
from freefall.config import Config
from freefall.mcp import build
from freefall.server.dispatch import WireSink
from freefall.server.session import Session


class TestMcpLocalLive(unittest.IsolatedAsyncioTestCase):
    async def test_default_local_session_stays_dry_run_only(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FREEFALL_MCP_LOCAL_LIVE", None)
            s = Session(Config())
            try:
                self.assertTrue(s.local)
                self.assertEqual(s.mode, "dry-run")
                self.assertEqual(s.modes, {"dry-run"})
                self.assertFalse(s.consent)
                with self.assertRaises(ValueError):
                    await s.call("set_mode", mode="drive")
                sink = WireSink(s)
                self.assertIsInstance(sink.backend, DryRunBackend)
                self.assertFalse(sink.live)
                tool_names = [t.name for t in await build(s).list_tools()]
                self.assertNotIn("freefall_notify", tool_names)
                self.assertEqual(len(tool_names), 9)
            finally:
                await s.close()

    async def test_opt_in_enables_drive_mode_and_live_backend(self):
        fake_backend = MagicMock()
        fake_monitor = MagicMock()
        fake_monitor.start.return_value = fake_monitor
        fake_monitor.error = None
        fake_monitor.user_events = 0
        with (
            patch.dict(os.environ, {"FREEFALL_MCP_LOCAL_LIVE": "1"}, clear=False),
            patch("freefall.server.dispatch.make_input_backend", return_value=fake_backend) as make_backend,
            patch("freefall.server.session.UserInputMonitor", return_value=fake_monitor),
        ):
            s = Session(Config())
            try:
                self.assertEqual(s.mode, "dry-run")
                self.assertIn("drive", s.modes)
                self.assertTrue(s.consent)

                tool_names = [t.name for t in await build(s).list_tools()]
                self.assertIn("freefall_notify", tool_names)
                self.assertEqual(len(tool_names), 10)

                # Still dry-run before switching mode
                dry_sink = WireSink(s)
                self.assertIsInstance(dry_sink.backend, DryRunBackend)
                self.assertFalse(dry_sink.live)

                # Switch to drive
                res = await s.call("set_mode", mode="drive")
                self.assertEqual(res, {"mode": "drive"})
                fake_monitor.start.assert_called_once()

                live_sink = WireSink(s)
                make_backend.assert_called_once_with(True)
                self.assertIs(live_sink.backend, fake_backend)
                self.assertTrue(live_sink.live)

                # Scripted planners never use live input
                scripted_sink = WireSink(s, scripted=True)
                self.assertIsInstance(scripted_sink.backend, DryRunBackend)
                self.assertFalse(scripted_sink.live)

                # Switching back to dry-run stops and releases the input monitor
                await s.call("set_mode", mode="dry-run")
                fake_monitor.stop.assert_called_once()
                self.assertIsNone(s.monitor)
            finally:
                await s.close()

    async def test_killswitch_blocks_act_until_rearmed(self):
        fake_monitor = MagicMock()
        fake_monitor.start.return_value = fake_monitor
        fake_monitor.error = None
        with (
            patch.dict(os.environ, {"FREEFALL_MCP_LOCAL_LIVE": "1"}, clear=False),
            patch("freefall.server.session.UserInputMonitor", return_value=fake_monitor),
        ):
            s = Session(Config())
            try:
                await s.call("set_mode", mode="drive")
                s.killswitch.trigger("esc twice")
                s.capture = MagicMock()  # skip starting real screen capture
                with (
                    patch.object(s.ring, "wait_first", return_value=True),
                    self.assertRaisesRegex(ValueError, "kill switch"),
                ):
                    await s.call("act", lines=["click 10 10"])

                # Re-arming via set_mode("drive") resets the kill switch
                await s.call("set_mode", mode="drive")
                self.assertFalse(s.killswitch.stopped)
            finally:
                await s.close()

    async def test_act_brain_builds_without_api_keys(self):
        with patch.dict(
            os.environ,
            {
                "FREEFALL_MCP_LOCAL_LIVE": "1",
                "OPENROUTER_API_KEY": "",
                "OPENAI_API_KEY": "",
            },
            clear=False,
        ):
            s = Session(Config())
            try:
                b = s.brain(planning=False)
                self.assertIsNotNone(b)
            finally:
                await s.close()

    def test_windows_char_inputs_skips_vkkeyscan_for_non_bmp_emoji(self):
        b = W.WindowsBackend.__new__(W.WindowsBackend)
        vk_scan = MagicMock(side_effect=AssertionError("must not call VkKeyScanExW on non-BMP"))
        b._user32 = SimpleNamespace(
            MapVirtualKeyW=lambda vk, mode: 0x1E,
            VkKeyScanExW=vk_scan,
        )
        inputs = b._char_inputs("\U0001f600", hkl=0x040A)
        vk_scan.assert_not_called()
        self.assertEqual(len(inputs), 4)
        self.assertEqual([i.ki.wScan for i in inputs], [0xD83D, 0xD83D, 0xDE00, 0xDE00])


if __name__ == "__main__":
    unittest.main()
