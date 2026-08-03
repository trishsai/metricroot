"""DuckDB connections with offline settings and bounded resources."""

from __future__ import annotations

import contextlib
import os
import sys
import threading
from pathlib import Path

import duckdb

from .errors import Cancelled

GIB = 1024**3


def total_memory() -> int:
    if sys.platform == "win32":
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong)
                for name in ("total", "avail", "total_page", "avail_page", "total_virtual", "avail_virtual", "ext")
            ]

        status = Status()
        status.length = ctypes.sizeof(status)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return int(status.total)
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError, AttributeError):
        return 8 * GIB


def memory_limit() -> int:
    """A quarter of the machine, at least 1 GiB and at most 4 GiB, per database."""
    return max(GIB, min(total_memory() // 4, 4 * GIB))


def sql_str(value: str) -> str:
    """A SQL string literal. DuckDB string literals have no backslash escapes."""
    return "'" + str(value).replace("'", "''") + "'"


def connect(path: str | Path = ":memory:", temp_dir: str | Path | None = None,
            read_only: bool = False) -> duckdb.DuckDBPyConnection:
    """Open a database that can never download anything and has bounded memory."""
    con = duckdb.connect(str(path), read_only=read_only, config={
        "autoinstall_known_extensions": False,
        "autoload_known_extensions": False,
        "allow_community_extensions": False,
    })
    con.execute("SET TimeZone='UTC'")
    con.execute(f"SET memory_limit='{memory_limit() // (1024 * 1024)}MB'")
    con.execute(f"SET threads={max(1, min(os.cpu_count() or 4, 8))}")
    if temp_dir is not None:
        Path(temp_dir).mkdir(parents=True, exist_ok=True)
        con.execute(f"SET temp_directory={sql_str(temp_dir)}")
        con.execute("SET max_temp_directory_size='40GiB'")
    return con


class Job:
    """Cancellation shared between the thread that asks and the thread that works."""

    def __init__(self, progress=None) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._connections: list = []
        self.progress = progress

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            for con in self._connections:
                with contextlib.suppress(Exception):
                    con.interrupt()

    def check(self) -> None:
        if self._event.is_set():
            raise Cancelled()

    def say(self, text: str) -> None:
        self.check()
        if self.progress:
            self.progress(text)

    @contextlib.contextmanager
    def watch(self, con):
        """Interrupt ``con`` if the job is cancelled while the block runs."""
        with self._lock:
            self._connections.append(con)
        try:
            self.check()
            yield con
        except duckdb.InterruptException:
            raise Cancelled() from None
        finally:
            with self._lock:
                self._connections.remove(con)
