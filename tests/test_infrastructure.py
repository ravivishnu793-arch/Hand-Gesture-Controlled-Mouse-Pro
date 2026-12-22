import logging
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from core.logging_setup import install_excepthooks, setup_logging
from core.single_instance import SingleInstance


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class SingleInstanceTests(unittest.TestCase):
    def test_second_instance_is_refused_until_the_first_releases(self):
        port = free_port()
        a, b = SingleInstance(port), SingleInstance(port)
        self.assertTrue(a.acquire())
        self.assertTrue(a.acquire())                     # idempotent
        self.assertFalse(b.acquire())
        a.release()
        self.assertTrue(b.acquire())
        b.release()

    def test_context_manager_releases(self):
        port = free_port()
        with SingleInstance(port) as inst:
            self.assertTrue(inst.acquire())
        other = SingleInstance(port)
        self.assertTrue(other.acquire())
        other.release()

    def test_release_without_acquire_is_harmless(self):
        SingleInstance(free_port()).release()


class LoggingTests(unittest.TestCase):
    def setUp(self):
        self.root = logging.getLogger()
        self.saved = (self.root.level, list(self.root.handlers), sys.excepthook, threading.excepthook)
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        for h in list(self.root.handlers):
            if h not in self.saved[1]:
                self.root.removeHandler(h)
                h.close()
        self.root.setLevel(self.saved[0])
        sys.excepthook, threading.excepthook = self.saved[2], self.saved[3]
        self.tmp.cleanup()

    def test_messages_go_to_the_log_file(self):
        path = setup_logging(directory=Path(self.tmp.name))
        logging.getLogger("t").info("hello log")
        for h in self.root.handlers:
            h.flush()
        self.assertEqual(path, Path(self.tmp.name) / "app.log")
        self.assertIn("hello log", path.read_text(encoding="utf-8"))

    def test_calling_twice_does_not_duplicate_handlers(self):
        setup_logging(directory=Path(self.tmp.name))
        before = len(self.root.handlers)
        setup_logging(directory=Path(self.tmp.name))
        self.assertEqual(len(self.root.handlers), before)

    def test_unwritable_directory_falls_back_to_console(self):
        blocker = Path(self.tmp.name) / "file"
        blocker.write_text("x")
        self.assertIsNone(setup_logging(directory=blocker / "sub"))

    def test_verbose_sets_debug(self):
        setup_logging(verbose=True, directory=Path(self.tmp.name))
        self.assertEqual(self.root.level, logging.DEBUG)

    def test_crashes_in_threads_and_main_are_logged(self):
        path = setup_logging(directory=Path(self.tmp.name))
        install_excepthooks()
        t = threading.Thread(target=lambda: 1 / 0, name="Worker-X")
        t.start()
        t.join()
        try:
            raise ValueError("main boom")
        except ValueError:
            sys.excepthook(*sys.exc_info())
        for h in self.root.handlers:
            h.flush()
        text = path.read_text(encoding="utf-8")
        self.assertIn("Worker-X", text)
        self.assertIn("ZeroDivisionError", text)
        self.assertIn("main boom", text)


if __name__ == "__main__":
    unittest.main()
