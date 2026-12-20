"""Unit tests for Windows completion notifier."""

import unittest
from unittest.mock import patch

from freefall import notify_win
from freefall.notify_win import notify_done


class TestNotifyWin(unittest.TestCase):
    def test_notify_done_calls_all_three_channels(self):
        with (
            patch("freefall.notify_win._play_sound", return_value=True) as sound,
            patch("freefall.notify_win._show_windows_toast", return_value=True) as toast,
            patch("freefall.notify_win._focus_window_by_title", return_value=True) as focus,
        ):
            res = notify_done("Done", "All good", focus_antigravity=True)
            self.assertEqual(res, {"sound": True, "notification": True, "focused_antigravity": True})
            sound.assert_called_once()
            toast.assert_called_once_with("Done", "All good")
            focus.assert_called_once_with("Antigravity")

    def test_notify_done_can_skip_focus(self):
        with (
            patch("freefall.notify_win._play_sound", return_value=True),
            patch("freefall.notify_win._show_windows_toast", return_value=True),
            patch("freefall.notify_win._focus_window_by_title") as focus,
        ):
            res = notify_done(focus_antigravity=False)
            self.assertFalse(res["focused_antigravity"])
            focus.assert_not_called()

    def test_toast_passes_hostile_strings_only_via_env_never_command_line(self):
        hostile_title = "'; calc.exe; $(whoami)\r\n\x00"
        hostile_msg = '" & start notepad `whoami`\x07'
        with (
            patch("freefall.notify_win.sys.platform", "win32"),
            patch("freefall.notify_win.subprocess.Popen") as popen,
        ):
            ok = notify_win._show_windows_toast(hostile_title, hostile_msg)
            self.assertTrue(ok)
            popen.assert_called_once()
            cmd = popen.call_args.args[0]
            env = popen.call_args.kwargs["env"]
            # Command string is strictly static; hostile payload must not appear in argv
            self.assertNotIn("calc.exe", " ".join(cmd))
            self.assertNotIn("notepad", " ".join(cmd))
            # Control characters stripped and values delivered via env
            self.assertEqual(env["FREEFALL_NOTIFY_TITLE"], "'; calc.exe; $(whoami)")
            self.assertEqual(env["FREEFALL_NOTIFY_MESSAGE"], '" & start notepad `whoami`')
            self.assertIn("-NonInteractive", cmd)

    def test_non_windows_channels_return_false(self):
        with patch("freefall.notify_win.sys.platform", "linux"):
            self.assertEqual(notify_done(), {"sound": False, "notification": False, "focused_antigravity": False})

    def test_powershell_exe_uses_system32_when_present(self):
        with patch("freefall.notify_win.os.path.isfile", return_value=True):
            exe = notify_win._powershell_exe()
            self.assertTrue(exe.lower().endswith(r"\system32\windowspowershell\v1.0\powershell.exe"))



if __name__ == "__main__":
    unittest.main()
