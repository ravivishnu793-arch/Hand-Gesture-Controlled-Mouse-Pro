import types
import unittest

from config import Settings
from core.app_controller import APPS, EXPLORER_CLOSE_SCRIPT, AppController


class Rec:
    def __init__(self, returncode=0, popen_error=None):
        self.popen_calls, self.run_calls = [], []
        self.returncode, self.popen_error = returncode, popen_error

    def popen(self, argv, **kw):
        if self.popen_error:
            raise self.popen_error
        self.popen_calls.append((argv, kw))

    def run(self, argv, **kw):
        self.run_calls.append((argv, kw))
        return types.SimpleNamespace(returncode=self.returncode)


def ctl(rec, system="Windows", **kw):
    return AppController(Settings().validate(), popen=rec.popen, run=rec.run, system=lambda: system, dry_run=False, **kw)


class AppControllerTests(unittest.TestCase):
    def test_open_launches_only_constant_argv_without_shell(self):
        expected = {"notepad": ["notepad.exe"], "calculator": ["calc.exe"], "paint": ["mspaint.exe"],
                    "explorer": ["explorer.exe"]}
        for key, argv in expected.items():
            rec = Rec()
            res = ctl(rec).open(key)
            self.assertTrue(res.ok, res.message)
            self.assertEqual(rec.popen_calls[0][0], argv)
            self.assertFalse(rec.popen_calls[0][1].get("shell", False))

    def test_unknown_apps_are_refused_for_open_and_close(self):
        rec = Rec()
        c = ctl(rec)
        for bad in ("cmd", "powershell", "notepad.exe", "notepad && calc", "", None, "../x", "NOTEPAD"):
            self.assertFalse(c.open(bad).ok)
            self.assertFalse(c.close(bad).ok)
        self.assertEqual(rec.popen_calls, [])
        self.assertEqual(rec.run_calls, [])

    def test_allow_list_is_exactly_the_four_apps(self):
        self.assertEqual(set(APPS), {"notepad", "calculator", "paint", "explorer"})

    def test_close_notepad_and_paint_are_graceful_not_forced(self):
        for key in ("notepad", "paint"):
            rec = Rec()
            self.assertTrue(ctl(rec).close(key).ok)
            for argv, kw in rec.run_calls:
                self.assertEqual(argv[:2], ["taskkill", "/IM"])
                self.assertNotIn("/F", argv)
                self.assertFalse(kw.get("shell", False))

    def test_close_calculator_uses_force_because_it_has_no_unsaved_data(self):
        rec = Rec()
        self.assertTrue(ctl(rec).close("calculator").ok)
        self.assertTrue(all("/F" in argv for argv, _ in rec.run_calls))

    def test_closing_file_explorer_never_kills_the_desktop_shell(self):
        rec = Rec()
        res = ctl(rec).close("explorer")
        self.assertTrue(res.ok)
        self.assertEqual(len(rec.run_calls), 1)
        argv = rec.run_calls[0][0]
        self.assertEqual(argv[0], "powershell")
        self.assertEqual(argv[-1], EXPLORER_CLOSE_SCRIPT)
        self.assertFalse(any("taskkill" in a.lower() for call in rec.run_calls for a in call[0]))

    def test_not_running_reports_failure(self):
        res = ctl(Rec(returncode=128)).close("notepad")
        self.assertFalse(res.ok)
        self.assertIn("not running", res.message)

    def test_missing_program_is_reported_not_raised(self):
        res = ctl(Rec(popen_error=FileNotFoundError())).open("paint")
        self.assertFalse(res.ok)
        self.assertIn("Paint", res.message)

    def test_oserror_is_reported_not_raised(self):
        self.assertFalse(ctl(Rec(popen_error=PermissionError("denied"))).open("notepad").ok)

    def test_non_windows_is_refused(self):
        rec = Rec()
        self.assertFalse(ctl(rec, system="Linux").open("notepad").ok)
        self.assertFalse(ctl(rec, system="Linux").close("notepad").ok)
        self.assertEqual(rec.popen_calls + rec.run_calls, [])

    def test_test_mode_never_launches_anything(self):
        rec = Rec()
        c = AppController(Settings(test_mode=True).validate(), popen=rec.popen, run=rec.run, system=lambda: "Windows")
        self.assertTrue(c.open("notepad").ok)
        self.assertTrue(c.close("notepad").ok)
        self.assertEqual(rec.popen_calls + rec.run_calls, [])
        self.assertEqual(c.log, [("open", "notepad"), ("close", "notepad")])


if __name__ == "__main__":
    unittest.main()
