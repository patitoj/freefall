"""Unit tests for Windows UI Automation inspector and multi-monitor observe."""

import json
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

from freefall.capture.capturer import Capturer
from freefall.capture.gate import downscale
from freefall.config import Config
from freefall.server.session import Session
from freefall.types import DisplayGeometry
from freefall.uia_win import inspect_foreground_elements, map_rect_to_frame


class TestUiaWin(unittest.TestCase):
    def test_map_rect_primary_display_scales_to_jpeg(self):
        d1 = DisplayGeometry(1, 0, 0, 1920, 1080, 1.0, is_main=True)
        el = map_rect_to_frame(
            {"type": "Button", "name": "OK", "left": 960, "top": 540, "width": 150, "height": 45},
            d1,
            1280,
            720,
        )
        self.assertIsNotNone(el)
        self.assertEqual((el["x"], el["y"], el["w"], el["h"]), (640, 360, 100, 30))
        self.assertEqual((el["cx"], el["cy"]), (690, 375))
        self.assertNotIn("password", el)

    def test_map_rect_secondary_negative_origin_and_offscreen_filter(self):
        d2 = DisplayGeometry(2, -1366, 307, 1366, 768, 1.0, is_main=False)
        el = map_rect_to_frame(
            {"type": "Edit", "name": "", "left": -1366, "top": 307, "width": 683, "height": 384, "password": True},
            d2,
            1280,
            720,
        )
        self.assertIsNotNone(el)
        self.assertEqual((el["x"], el["y"], el["w"], el["h"]), (0, 0, 640, 360))
        self.assertTrue(el["password"])

        # Element strictly on primary display is excluded when viewing secondary display.
        off = map_rect_to_frame(
            {"type": "Button", "name": "Main", "left": 100, "top": 100, "width": 80, "height": 30},
            d2,
            1280,
            720,
        )
        self.assertIsNone(off)

    def test_inspect_uses_env_vars_and_handles_single_element_object(self):
        d1 = DisplayGeometry(1, 0, 0, 1920, 1080, 1.0, is_main=True)
        fake_stdout = json.dumps(
            {
                "window": "TestApp",
                "elements": {"type": "Button", "name": "Save", "left": 0, "top": 0, "width": 192, "height": 108},
            }
        )
        fake_proc = MagicMock(returncode=0, stdout=fake_stdout)
        with (
            patch("freefall.uia_win.sys.platform", "win32"),
            patch("freefall.uia_win.subprocess.run", return_value=fake_proc) as run_mock,
        ):
            res = inspect_foreground_elements(d1, 1280, 720, max_elements=50, hwnd=12345)
        self.assertEqual(res["window"], "TestApp")
        self.assertEqual(len(res["elements"]), 1)
        self.assertEqual(res["elements"][0]["name"], "Save")
        env = run_mock.call_args.kwargs["env"]
        argv = " ".join(run_mock.call_args.args[0])
        self.assertEqual(env["FREEFALL_UIA_HWND"], "12345")
        self.assertEqual(env["FREEFALL_UIA_MAX"], "50")
        self.assertNotIn("12345", argv)


class TestMultiMonitorObserve(unittest.IsolatedAsyncioTestCase):
    async def test_observe_switches_monitors_and_includes_ui_only_when_requested(self):
        d1 = DisplayGeometry(1, 0, 0, 1920, 1080, 1.0, is_main=True)
        d2 = DisplayGeometry(2, -1366, 307, 1366, 768, 1.0, is_main=False)
        displays = [d1, d2]

        class FakeBackend:
            name = "synthetic"

            def grab(self, display, max_edge):
                color = "blue" if display.display_id == 1 else "green"
                return downscale(Image.new("RGB", (int(display.width_pt), int(display.height_pt)), color), max_edge)

        def capture_one(self):
            self.capture_once()
            return self

        def fake_pick(index=0):
            return d2 if index == 2 else d1

        fake_ui = {"window": "Notepad", "elements": [{"type": "Edit", "name": "", "cx": 100, "cy": 100}]}

        with (
            patch("freefall.capture.displays.list_displays", return_value=displays),
            patch("freefall.capture.displays.pick_display", side_effect=fake_pick),
            patch("freefall.capture.backends.make_backend", return_value=FakeBackend()),
            patch.object(Capturer, "start", capture_one),
            patch("freefall.uia_win.inspect_foreground_elements", return_value=fake_ui) as uia_mock,
        ):
            s = Session(Config(max_edge=64))
            try:
                r1 = await s.call("observe")
                self.assertEqual(r1["display"]["id"], 1)
                self.assertEqual(len(r1["displays"]), 2)
                self.assertNotIn("ui", r1)
                uia_mock.assert_not_called()

                old_cap = s.capture
                old_ring = s.ring
                r2 = await s.call("observe", display=2, include_ui=True)
                self.assertIsNot(s.capture, old_cap)
                self.assertIsNot(s.ring, old_ring)
                self.assertEqual(r2["display"]["id"], 2)
                self.assertEqual(r2["display"]["x"], -1366)
                self.assertEqual(r2["ui"], fake_ui)
                uia_mock.assert_called_once()

                with self.assertRaises(ValueError):
                    await s.call("observe", display=-1)
            finally:
                await s.close()


if __name__ == "__main__":
    unittest.main()
