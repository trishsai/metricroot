"""``app``: the object the QML sees."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication

from .. import sample
from ..engine import APP_VERSION
from ..engine.config import Config
from ..engine.dataset import import_file
from ..engine.errors import EngineError
from ..engine.store import Store, read_json, write_json
from . import payload, system
from .jobs import Runner
from .library import LibraryModel
from .result import ResultObject
from .setup import SetupObject

DEFAULT_SETTINGS = {"theme": "system", "motion": "system", "sidebar": True}
_CHOICES = {"theme": ("system", "light", "dark"), "motion": ("system", "reduced", "full")}


class AppObject(QObject):
    pageChanged = Signal()
    busyChanged = Signal()
    settingsChanged = Signal()
    currentIdChanged = Signal()
    systemReducedMotionChanged = Signal()
    notice = Signal(str, str, str, str)  # kind, title, detail, revealPath

    def __init__(self, home: Path | None = None) -> None:
        super().__init__()
        self._store = Store(home)
        self._runner = Runner(self)
        self._runner.busyChanged.connect(self.busyChanged)
        self._settings_path = self._store.home / "settings.json"
        stored = read_json(self._settings_path, {}) or {}
        self._settings = {**DEFAULT_SETTINGS, **{k: v for k, v in stored.items() if k in DEFAULT_SETTINGS}}
        self._first_launch = not stored.get("launched")
        self._library = LibraryModel(self._store, self)
        self._library.refresh()
        self._setup = SetupObject(self, self._runner, self._store)
        self._result = ResultObject(self, self._runner, self._store)
        self._page = "welcome"
        self._current = ""
        self._reduced = system.reduced_motion()
        self._motion_timer = QTimer(self)
        self._motion_timer.setInterval(4000)
        self._motion_timer.timeout.connect(self._poll_motion)
        self._motion_timer.start()
        self._closed = False
        application = QGuiApplication.instance()
        if application is not None:
            application.aboutToQuit.connect(self.shutdown)
        if self._first_launch:
            QTimer.singleShot(0, self._show_sample_once)

    def _save_settings(self) -> None:
        write_json(self._settings_path, {**self._settings, "launched": True})

    def _show_sample_once(self) -> None:
        if self._closed:
            return
        self._save_settings()
        # Someone who opened a file in the meantime does not want the sample.
        if not self._library.items() and self._page == "welcome":
            self.openSample()

    def _poll_motion(self) -> None:
        value = system.reduced_motion()
        if value != self._reduced:
            self._reduced = value
            self.systemReducedMotionChanged.emit()

    @Slot()
    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._motion_timer.stop()
        analysis = self._result._analysis
        self._runner.shutdown(last=analysis.close if analysis else None)
        self._store.close()

    # ---------------------------------------------------- used by the children

    def report_error(self, error: Exception) -> None:
        self.notice.emit("error", *payload.explain(error), "")

    def library_changed(self) -> None:
        self._library.refresh()

    def _set_page(self, page: str) -> None:
        if page != self._page:
            self._page = page
            self.pageChanged.emit()

    def _set_current(self, comparison_id: str) -> None:
        if comparison_id != self._current:
            self._current = comparison_id
            self.currentIdChanged.emit()

    def open_run_when_ready(self, comparison_id: str, run_id: str) -> None:
        def shown():
            self._set_current(comparison_id)
            self._set_page("result")

        self._result.load(comparison_id, run_id, shown)

    # --------------------------------------------------------------- QML API

    version = Property(str, lambda self: APP_VERSION, constant=True)
    page = Property(str, lambda self: self._page, notify=pageChanged)
    busy = Property(bool, lambda self: self._runner.busy, notify=busyChanged)
    busyText = Property(str, lambda self: self._runner.busy_text, notify=busyChanged)
    systemReducedMotion = Property(bool, lambda self: self._reduced, notify=systemReducedMotionChanged)
    settings = Property("QVariant", lambda self: dict(self._settings), notify=settingsChanged)
    library = Property(QObject, lambda self: self._library, constant=True)
    currentId = Property(str, lambda self: self._current, notify=currentIdChanged)
    setup = Property(QObject, lambda self: self._setup, constant=True)
    result = Property(QObject, lambda self: self._result, constant=True)

    @Slot()
    def cancel(self) -> None:
        self._runner.cancel_foreground()

    @Slot(str, "QVariant")
    def setSetting(self, key: str, value) -> None:
        if key in _CHOICES and value not in _CHOICES[key]:
            return
        if key == "sidebar":
            value = bool(value)
        if key in DEFAULT_SETTINGS and self._settings[key] != value:
            self._settings[key] = value
            self._save_settings()
            self.settingsChanged.emit()

    @Slot(str)
    def revealPath(self, path: str) -> None:
        if not system.reveal(path):
            self.notice.emit("error", "That file is no longer there", path, "")

    @Slot(str)
    def openUrl(self, url: str) -> None:
        target = QUrl(url)
        if target.scheme() in ("https", "http", "mailto", "file"):
            QDesktopServices.openUrl(target)

    @Slot(str)
    def copyText(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    @Slot()
    def newComparison(self) -> None:
        self._runner.cancel("open")
        self._setup.reset()
        self._set_page("setup")

    @Slot(str)
    def openComparison(self, comparison_id: str) -> None:
        try:
            doc = self._store.load(comparison_id)
        except EngineError as error:
            self.report_error(error)
            return
        if not doc.get("runs"):
            self.rerun(comparison_id)
            return
        if self._page == "result" and self._result.comparison_id == comparison_id \
                and self._result.run_id == doc["runs"][-1]["runId"]:
            return
        self._runner.cancel("open")
        self.open_run_when_ready(comparison_id, doc["runs"][-1]["runId"])

    @Slot(str, str)
    def openRun(self, comparison_id: str, run_id: str) -> None:
        self._runner.cancel("open")
        self.open_run_when_ready(comparison_id, run_id)

    @Slot(str)
    def rerun(self, comparison_id: str) -> None:
        try:
            doc = self._store.load(comparison_id)
            last = None
            if doc.get("runs"):
                meta = self._store.manifest(comparison_id, doc["runs"][-1]["runId"])["files"]["later"]
                last = (self._store.snapshot_path(comparison_id, meta), meta)
        except EngineError as error:
            self.report_error(error)
            return
        self._runner.cancel("open")
        # New files run against the sample's setup become a comparison of their own.
        own = not doc.get("isSample")
        self._setup.reset(wanted=Config.from_dict(doc["config"]) if doc.get("config") else None,
                          comparison_id=comparison_id if own else "", name=doc.get("name", "") if own else "",
                          last_later=last)
        self._set_current(comparison_id)
        self._set_page("setup")

    @Slot(str)
    def deleteComparison(self, comparison_id: str) -> None:
        if comparison_id in (self._current, self._result.comparison_id):
            self._runner.cancel("open")
            self._result.clear()
            self._setup.reset()
            self._set_current("")
            self._set_page("setup")
        if self._setup.comparison_id == comparison_id:
            self._setup.comparison_id = ""
        store = self._store
        # On the serial thread, so an open database is closed before its file goes.
        self._runner.submit(lambda job: store.delete(comparison_id), lambda _: self.library_changed(),
                            self.report_error, serial=True)

    @Slot(str, str)
    def renameComparison(self, comparison_id: str, name: str) -> None:
        try:
            self._store.rename(comparison_id, name)
        except (EngineError, OSError) as error:
            self.report_error(error)
            return
        self.library_changed()
        if comparison_id == self._result.comparison_id:
            self._result.set_name(self._store.load(comparison_id)["name"])

    @Slot()
    def openSample(self) -> None:
        existing = next((d for d in self._store.list() if d.get("isSample") and d.get("runs")), None)
        if existing:
            self.openComparison(existing["id"])
            return
        store = self._store

        def work(job):
            sides = [import_file(p, store.session_dir(), job=job) for p in (sample.EARLIER, sample.LATER)]
            renames = sample.CONFIG["mapping"]
            mapping = [{"earlier": n, "later": renames.get(n, n)} for n in sides[0].names]
            config = Config(mapping=mapping, keys=sample.CONFIG["keys"],
                            metric_kind=sample.CONFIG["metric"]["kind"],
                            metric_column=sample.CONFIG["metric"]["column"],
                            categories=sample.CONFIG["categories"])
            return store.run(*sides, config, name=sample.NAME, is_sample=True, job=job)

        def done(value):
            comparison_id, run_id, _ = value
            self.library_changed()
            self.open_run_when_ready(comparison_id, run_id)

        self._runner.submit(work, done, self.report_error, channel="open", busy="Opening the sample",
                            discard=lambda _: self.library_changed())
