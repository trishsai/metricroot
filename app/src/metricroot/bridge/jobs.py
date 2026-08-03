"""Background work: cancellable, and stale results never reach the interface."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Qt, Signal, Slot

from ..engine.db import Job
from ..engine.errors import Cancelled

log = logging.getLogger("metricroot")


class Runner(QObject):
    """Run functions off the UI thread and hand their results back on it.

    A *channel* holds at most one live job: submitting again cancels the earlier
    one, and whatever it still produces is discarded. The "serial" lane has one
    thread, for work that shares a database connection.
    """

    _deliver = Signal(object)
    busyChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="metricroot")
        self._serial = ThreadPoolExecutor(max_workers=1, thread_name_prefix="metricroot-rows")
        self._deliver.connect(self._run, Qt.ConnectionType.QueuedConnection)
        self._channels: dict[str, Job] = {}
        self._foreground: dict[Job, str] = {}
        self._lock = threading.Lock()
        self._jobs: set[Job] = set()
        self._closed = False

    # --------------------------------------------------------------- busy state

    @property
    def busy(self) -> bool:
        return bool(self._foreground)

    @property
    def busy_text(self) -> str:
        return next(reversed(self._foreground.values()), "") if self._foreground else ""

    def _end_foreground(self, job: Job) -> None:
        if self._foreground.pop(job, None) is not None:
            self.busyChanged.emit()

    # --------------------------------------------------------------- submitting

    def submit(self, fn, done=None, failed=None, *, channel: str = "", serial: bool = False,
               busy: str = "", discard=None, always=None) -> Job:
        """``fn(job)`` runs in a worker; ``done(value)`` or ``failed(error)`` on the UI thread.

        ``discard(value)`` receives results nobody wants any more. ``always()``
        runs on the UI thread whatever happened.
        """
        job = Job()
        if self._closed:
            job.cancel()
            return job
        if channel:
            self.cancel(channel)
            self._channels[channel] = job
        if busy:
            self._foreground[job] = busy
            self.busyChanged.emit()
            job.progress = lambda text: self._post(lambda: self._progress(job, text))

        def work() -> None:
            value = error = None
            try:
                job.check()
                value = fn(job)
            except Cancelled:
                pass
            except Exception as exc:  # reported to the person, never swallowed
                error = exc
                if not job.cancelled:
                    log.info("job failed: %s", exc, exc_info=True)

            def finish() -> None:
                with self._lock:
                    self._jobs.discard(job)
                stale = job.cancelled or (channel and self._channels.get(channel) is not job)
                if channel and self._channels.get(channel) is job:
                    del self._channels[channel]
                self._end_foreground(job)
                try:
                    if stale:
                        if discard is not None and value is not None:
                            discard(value)
                    elif error is not None:
                        if failed is not None:
                            failed(error)
                    elif done is not None:
                        done(value)
                finally:
                    if always is not None:
                        always()

            self._post(finish)

        with self._lock:
            self._jobs.add(job)
        (self._serial if serial else self._pool).submit(work)
        return job

    def _post(self, callback) -> None:
        if not self._closed:
            self._deliver.emit(callback)

    @Slot(object)
    def _run(self, callback) -> None:
        if not self._closed:
            callback()

    def _progress(self, job: Job, text: str) -> None:
        if job in self._foreground and not job.cancelled:
            self._foreground[job] = text
            self.busyChanged.emit()

    # --------------------------------------------------------------- cancelling

    def active(self, channel: str) -> bool:
        return channel in self._channels

    def cancel(self, channel: str) -> None:
        job = self._channels.pop(channel, None)
        if job is not None:
            job.cancel()
            self._end_foreground(job)

    def cancel_foreground(self) -> None:
        for job in list(self._foreground):
            job.cancel()
            self._end_foreground(job)

    def on_serial(self, fn) -> None:
        """Housekeeping on the serial thread, in order with the other jobs there."""
        if not self._closed:
            self._serial.submit(fn)

    def shutdown(self, last=None) -> None:
        if self._closed:
            return
        with self._lock:
            jobs = list(self._jobs)
        for job in jobs:
            job.cancel()
        if last is not None:
            self._serial.submit(last)
        self._closed = True
        self._pool.shutdown(wait=True, cancel_futures=True)
        self._serial.shutdown(wait=True)
