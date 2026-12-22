"""Keeps README.md honest: every setting, option, phrase, page, script and file it mentions must match the code."""
import ast
import dataclasses
import re
import unittest
from pathlib import Path

import main as app_main
from config import APP_VERSION, Settings
from core.voice_controller import COMMAND_TABLE

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")


def table_rows():
    rows = {}
    for line in README.splitlines():
        if line.startswith("| `"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            rows[cells[0]] = cells
    return rows


class ReadmeMatchesCodeTests(unittest.TestCase):
    def test_every_setting_is_documented(self):
        for f in dataclasses.fields(Settings):
            self.assertIn(f"`{f.name}`", README, f"setting {f.name} is not documented")

    def test_documented_defaults_match_the_real_defaults(self):
        d = Settings().validate()
        rows = table_rows()
        checked = 0
        for row_name, cells in rows.items():
            names = re.findall(r"`(\w+)`", row_name)
            if not names or not hasattr(d, names[0]) or len(cells) < 4:
                continue
            shown = [v.strip().strip("`") for v in cells[1].split(",")]
            if len(shown) != len(names):
                continue
            for name, text in zip(names, shown):
                actual = getattr(d, name)
                if isinstance(actual, dict):
                    self.assertEqual(text, "all on")
                    self.assertTrue(all(actual.values()))
                elif actual is None:
                    self.assertEqual(text, "none", name)
                elif isinstance(actual, bool):
                    self.assertEqual(text, str(actual).lower(), name)
                elif isinstance(actual, (int, float)):
                    self.assertEqual(float(text), float(actual), name)
                else:
                    self.assertEqual(text, str(actual), name)
                checked += 1
        self.assertGreaterEqual(checked, 18)

    def test_documented_ranges_match_the_validation_ranges(self):
        rows = table_rows()
        for name, (lo, hi) in Settings._RANGES.items():
            row = rows.get(f"`{name}`")
            if row is None:                                         # grouped rows such as frame_width, frame_height
                row = next((c for k, c in rows.items() if f"`{name}`" in k), None)
            self.assertIsNotNone(row, name)
            self.assertIn(f"{lo:g}", row[2], f"{name}: range lower bound {lo:g} not in {row[2]!r}")
            self.assertIn(f"{hi:g}", row[2], f"{name}: range upper bound {hi:g} not in {row[2]!r}")

    def test_every_command_line_option_is_documented(self):
        parser_flags = set(re.findall(r'add_argument\(\s*"(--[a-z-]+)"', Path(app_main.__file__).read_text()))
        self.assertGreaterEqual(len(parser_flags), 5)
        for flag in parser_flags:
            self.assertIn(flag, README, flag)

    def test_every_voice_phrase_is_documented(self):
        for phrase in COMMAND_TABLE:
            self.assertIn(phrase, README.lower(), phrase)

    def test_every_script_and_helper_file_is_mentioned_and_exists(self):
        for script in sorted((ROOT / "scripts").glob("*.py")):
            self.assertIn(script.name, README, script.name)
        for name in ("setup.bat", "run.bat"):
            self.assertTrue((ROOT / name).is_file())
            self.assertIn(name, README)

    def test_every_python_file_named_in_the_readme_exists(self):
        names = set(re.findall(r"\b([a-z_]+\.py)\b", README))
        existing = {p.name for p in ROOT.rglob("*.py")}
        self.assertEqual(sorted(n for n in names if n not in existing), [])

    def test_every_dashboard_page_is_described(self):
        tree = ast.parse((ROOT / "dashboard" / "main_window.py").read_text())
        nav = next(n for n in ast.walk(tree) if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "NAV")
        labels = [elt.elts[1].value for elt in nav.value.elts]
        self.assertEqual(len(labels), 7)
        for label in labels:
            self.assertIn(f"**{label}**", README, label)

    def test_gestures_are_all_in_the_guide(self):
        for text in ("Move the cursor", "Left click", "Right click", "Double click", "Scroll", "Pause", "Control off / on"):
            self.assertIn(f"**{text}**", README, text)

    def test_version_pins_claimed_in_the_readme_are_in_requirements(self):
        req = (ROOT / "requirements.txt").read_text()
        for pin in ("mediapipe==0.10.21", "numpy>=1.26,<2", "opencv-python>=4.8,<4.12"):
            self.assertIn(pin, req)
        self.assertIn("mediapipe==0.10.21", README)
        self.assertRegex(APP_VERSION, r"^\d+\.\d+\.\d+$")

    def test_required_documentation_topics_exist(self):
        for heading in ("## Installation (Windows)", "### Webcam", "### Microphone and voice", "## Gesture guide",
                        "## Troubleshooting", "### Installation", "## Calibration", "## Privacy", "## Known limitations"):
            self.assertIn(heading, README, heading)
        for needle in ("virtual environment", "Let desktop apps access your camera",
                       "Let desktop apps access your microphone", "Set-ExecutionPolicy", "PyAudio"):
            self.assertIn(needle, README, needle)

    def test_helper_batch_files_run_the_documented_commands(self):
        setup = (ROOT / "setup.bat").read_text()
        for cmd in ("py -3.11 -m venv .venv", "pip install -r requirements.txt"):
            self.assertIn(cmd, setup)
        self.assertIn("python main.py %*", (ROOT / "run.bat").read_text())


if __name__ == "__main__":
    unittest.main()
