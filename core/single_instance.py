"""Only one copy of the app may run, because only one program can own the webcam."""
from __future__ import annotations

import socket

DEFAULT_PORT = 47653      # arbitrary local port used purely as a lock


class SingleInstance:
    def __init__(self, port: int = DEFAULT_PORT):
        self.port = port
        self._sock: socket.socket | None = None

    def acquire(self) -> bool:
        if self._sock is not None:
            return True
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):            # Windows: refuse shared binds
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(("127.0.0.1", self.port))
            sock.listen(1)
        except OSError:
            sock.close()
            return False
        self._sock = sock
        return True

    def release(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()
