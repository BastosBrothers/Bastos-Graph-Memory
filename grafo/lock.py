"""Candado de archivo para que dos agentes no reconstruyan a la vez."""

from __future__ import annotations

import os
import time
from pathlib import Path


class GraphLock:
    def __init__(self, path: Path, timeout_s: float = 90.0, stale_s: float = 600.0) -> None:
        self.path = path
        self.timeout_s = timeout_s
        self.stale_s = stale_s
        self.fd: int | None = None

    def __enter__(self) -> GraphLock:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.timeout_s
        while True:
            try:
                self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, f"{os.getpid()}\n{time.time()}\n".encode("utf-8"))
                return self
            except FileExistsError:
                self._clear_if_stale()
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"No se pudo obtener el candado del grafo: {self.path}")
                time.sleep(0.15)

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass

    def _clear_if_stale(self) -> None:
        try:
            age = time.time() - self.path.stat().st_mtime
        except OSError:
            return
        if age >= self.stale_s:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass
