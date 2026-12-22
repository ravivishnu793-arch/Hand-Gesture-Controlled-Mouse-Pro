"""Executable checklist of the project spec (the original master prompt), plus static safety scans."""
import ast
import re
import unittest
from pathlib import Path

from config import Settings
from core.app_controller import APPS
from core.mouse_controller import DryRunBackend, PyAutoGUIBackend
from core.voice_controller import CommandKind, parse_command

ROOT = Path(__file__).resolve().parent.parent
PRODUCTION = [p for d in ("core", "dashboard", "scripts") for p in sorted((ROOT / d).glob("*.py"))] + [ROOT / "main.py", ROOT / "config.py"]


def _dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return list(reversed(parts))


class StructureTests(unittest.TestCase):
    def test_spec_project_structure_exists(self):
        required = ["main.py", "requirements.txt", "README.md", "config.py",
                    "core/hand_tracking.py", "core/gesture_recognition.py", "core/mouse_controller.py",
                    "core/voice_controller.py", "core/app_controller.py", "core/calibration.py",
                    "dashboard/main_window.py", "dashboard/home.py", "dashboard/tracking_view.py",
                    "dashboard/settings.py", "dashboard/voice_view.py", "dashboard/help_view.py",
                    "tests/test_gestures.py", "tests/test_mouse_mapping.py"]
        missing = [r for r in required if not (ROOT / r).is_file()]
        self.assertEqual(missing, [])
        self.assertTrue((ROOT / "assets" / "icons").is_dir())

    def test_requirements_list_the_specified_libraries(self):
        text = (ROOT / "requirements.txt").read_text().lower()
        for lib in ("opencv-python", "mediapipe", "numpy", "pyautogui", "customtkinter", "speechrecognition", "pyaudio"):
            self.assertIn(lib, text)

    def test_readme_has_the_four_specified_commands_in_order(self):
        readme = (ROOT / "README.md").read_text()
        commands = ["py -3.11 -m venv .venv", ".venv\\Scripts\\activate", "pip install -r requirements.txt", "python main.py"]
        position = -1
        for cmd in commands:
            idx = readme.find(cmd, position + 1)
            self.assertGreater(idx, position, f"README is missing (or mis-orders) {cmd!r}")
            position = idx


class VoiceSpecTests(unittest.TestCase):
    def test_every_command_in_the_spec_is_supported(self):
        spec = {
            "left click": CommandKind.LEFT_CLICK, "right click": CommandKind.RIGHT_CLICK, "double click": CommandKind.DOUBLE_CLICK,
            "scroll up": CommandKind.SCROLL_UP, "scroll down": CommandKind.SCROLL_DOWN,
            "open notepad": CommandKind.OPEN_APP, "close notepad": CommandKind.CLOSE_APP,
            "open calculator": CommandKind.OPEN_APP, "close calculator": CommandKind.CLOSE_APP,
            "open paint": CommandKind.OPEN_APP, "close paint": CommandKind.CLOSE_APP,
            "open file explorer": CommandKind.OPEN_APP, "close file explorer": CommandKind.CLOSE_APP,
            "start tracking": CommandKind.START_TRACKING, "stop tracking": CommandKind.STOP_TRACKING,
            "pause control": CommandKind.PAUSE, "resume control": CommandKind.RESUME, "quit application": CommandKind.QUIT}
        for phrase, kind in spec.items():
            cmd = parse_command(phrase)
            self.assertIsNotNone(cmd, phrase)
            self.assertEqual(cmd.kind, kind, phrase)

    def test_application_allow_list_is_exactly_the_four_specified_apps(self):
        self.assertEqual({a.display for a in APPS.values()}, {"Notepad", "Calculator", "Paint", "File Explorer"})


class SafetySpecTests(unittest.TestCase):
    def test_failsafe_is_always_enabled(self):
        self.assertTrue(Settings(failsafe=False).validate().failsafe)
        import types
        pg = types.SimpleNamespace(FAILSAFE=False, PAUSE=1, FailSafeException=Exception)
        PyAutoGUIBackend(pg)
        self.assertTrue(pg.FAILSAFE)

    def test_testing_mode_has_a_backend_that_never_touches_the_mouse(self):
        be = DryRunBackend()
        be.move_to(1, 1)
        be.click()
        self.assertEqual([a.kind for a in be.log], ["move", "left_click"])
        self.assertFalse(hasattr(be, "_pg"))

    def test_no_arbitrary_command_execution_anywhere_in_production_code(self):
        offenders = []
        for path in PRODUCTION:
            rel = path.relative_to(ROOT)
            for node in ast.walk(ast.parse(path.read_text())):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                dotted = ".".join(_dotted(func))
                if dotted in ("os.system", "os.popen", "subprocess.getoutput", "subprocess.getstatusoutput"):
                    offenders.append(f"{rel}:{node.lineno} {dotted}()")
                if isinstance(func, ast.Name) and func.id in ("eval", "exec"):
                    offenders.append(f"{rel}:{node.lineno} {func.id}()")
                for kw in node.keywords:
                    if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                        offenders.append(f"{rel}:{node.lineno} shell=True")
        self.assertEqual(offenders, [])

    def test_subprocess_calls_only_use_constant_argument_lists(self):
        """Every Popen/run call takes a list literal, list(<allow-list data>), or a variable that is built only from lists."""
        path = ROOT / "core" / "app_controller.py"
        tree = ast.parse(path.read_text())
        list_vars = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                value = node.value
                if isinstance(value, ast.List) or (isinstance(value, ast.BinOp) and isinstance(value.left, ast.List)):
                    list_vars.add(node.targets[0].id)
        calls = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") in ("_popen", "_run"):
                calls += 1
                first = node.args[0]
                ok = (isinstance(first, ast.List)
                      or (isinstance(first, ast.Call) and getattr(first.func, "id", "") == "list")
                      or (isinstance(first, ast.Name) and first.id in list_vars))
                self.assertTrue(ok, ast.dump(first))
        self.assertGreaterEqual(calls, 3)

    def test_spoken_text_never_reaches_a_command_line(self):
        text = (ROOT / "core" / "voice_controller.py").read_text()
        self.assertNotIn("subprocess", text)
        self.assertNotIn("os.system", text)


class CodeQualityTests(unittest.TestCase):
    ALLOWED_EMPTY = {("core/mouse_controller.py", name) for name in ("size", "move_to", "click", "double_click", "scroll")}   # Protocol

    def test_no_placeholder_functions(self):
        offenders = []
        for path in PRODUCTION:
            rel = str(path.relative_to(ROOT))
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    body = [n for n in node.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
                    only_stub = all(isinstance(n, ast.Pass) or (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)) for n in node.body)
                    if (not body or all(isinstance(n, ast.Pass) for n in body)) and (rel, node.name) not in self.ALLOWED_EMPTY:
                        offenders.append(f"{rel}:{node.lineno} {node.name}")
                    for n in ast.walk(node):
                        if isinstance(n, ast.Raise) and getattr(getattr(n.exc, "func", n.exc), "id", "") == "NotImplementedError":
                            offenders.append(f"{rel}:{node.lineno} raises NotImplementedError")
        self.assertEqual(offenders, [])

    def test_no_todo_markers_in_production_code(self):
        offenders = []
        for path in PRODUCTION:
            for i, line in enumerate(path.read_text().splitlines(), 1):
                if re.search(r"\b(TODO|FIXME|XXX|HACK)\b|lorem ipsum|coming soon", line, re.I):
                    offenders.append(f"{path.relative_to(ROOT)}:{i}: {line.strip()[:70]}")
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
