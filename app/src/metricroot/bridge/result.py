"""``app.result``: the open run."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from ..engine.explore import Analysis, Selection
from ..engine.export import safe_name, unused_path, write_csv_folder, write_report
from . import payload
from .evidence import EvidenceModel, build_view
from .library import when_text


def local_path(url) -> str:
    """A file path from a QML url, a file: string or a plain path."""
    if isinstance(url, QUrl):
        return url.toLocalFile() if url.isLocalFile() else url.toString()
    text = str(url or "")
    return QUrl(text).toLocalFile() if text.startswith("file:") else text


class ResultObject(QObject):
    changed = Signal()
    dimensionChanged = Signal()
    selectionChanged = Signal()

    def __init__(self, app, runner, store) -> None:
        super().__init__(app)
        self._app = app
        self._runner = runner
        self._store = store
        self._evidence = EvidenceModel(runner, self)
        self._evidence.failed.connect(app.report_error)
        self._reset()

    def _reset(self) -> None:
        self._analysis: Analysis | None = None
        self._manifest: dict = {}
        self.comparison_id = ""
        self.run_id = ""
        self._summary: dict = {}
        self._checks: list = []
        self._bridge: list = []
        self._equation: list = []
        self._dimensions: list = []
        self._categories: list = []
        self._dimension = 0
        self._selection = dict(payload.EMPTY_SELECTION)
        self._chosen = Selection()
        self._runs: list = []

    def _announce(self) -> None:
        self.changed.emit()
        self.dimensionChanged.emit()
        self.selectionChanged.emit()

    def _retire(self, analysis: Analysis | None) -> None:
        if analysis is not None:
            self._runner.on_serial(analysis.close)

    def clear(self) -> None:
        self._runner.cancel("selection")
        self._evidence.clear()
        self._retire(self._analysis)
        self._reset()
        self._announce()

    # ---------------------------------------------------------------- loading

    def load(self, comparison_id: str, run_id: str, then) -> None:
        store = self._store

        def work(job):
            manifest = store.manifest(comparison_id, run_id)
            doc = store.load(comparison_id)
            path = store.analysis_path(comparison_id, run_id)
            if not path.is_file():
                job.say("Rebuilding this run from the stored files")
                store.rebuild(comparison_id, run_id, job)
            job.say("Opening")
            analysis = Analysis(path)
            try:
                with job.watch(analysis.con):
                    loaded = {
                        "analysis": analysis, "manifest": manifest,
                        "summary": payload.summary(manifest, doc.get("name", ""), bool(doc.get("isSample"))),
                        "bridge": payload.bridge(manifest), "equation": payload.equation(manifest),
                        "checks": [payload.check_dict(c) for c in manifest["checks"]],
                        "dimensions": [{"index": i, "name": n} for i, n in enumerate(analysis.categories)],
                        "categories": payload.categories(analysis, 0),
                        "selection": payload.selection(analysis, Selection()),
                        "view": build_view(analysis, Selection(), 2, True, ""),
                        "runs": [{"runId": r["runId"], "whenText": when_text(r["createdAt"]),
                                  "deltaText": r["deltaText"], "verdict": r["verdict"],
                                  "isCurrent": r["runId"] == run_id} for r in reversed(doc["runs"])],
                    }
                    job.check()
                    return loaded
            except BaseException:
                analysis.close()
                raise

        def done(loaded):
            self._runner.cancel("selection")
            previous = self._analysis
            self._reset()
            self._analysis = loaded["analysis"]
            self._manifest = loaded["manifest"]
            self.comparison_id, self.run_id = comparison_id, run_id
            for key in ("summary", "bridge", "equation", "checks", "dimensions", "categories", "selection", "runs"):
                setattr(self, f"_{key}", loaded[key])
            self._evidence.attach(self._analysis, loaded["view"])
            self._retire(previous)
            self._announce()
            then()

        self._runner.submit(work, done, self._app.report_error, channel="open", serial=True, busy="Opening",
                            discard=lambda loaded: self._retire(loaded["analysis"]))

    def set_name(self, name: str) -> None:
        if self._summary:
            self._summary = {**self._summary, "name": name}
            self.changed.emit()

    # --------------------------------------------------------------- QML API

    summary = Property("QVariant", lambda self: self._summary, notify=changed)
    checks = Property("QVariant", lambda self: self._checks, notify=changed)
    bridge = Property("QVariant", lambda self: self._bridge, notify=changed)
    equation = Property("QVariant", lambda self: self._equation, notify=changed)
    dimensions = Property("QVariant", lambda self: self._dimensions, notify=changed)
    runs = Property("QVariant", lambda self: self._runs, notify=changed)
    dimension = Property(int, lambda self: self._dimension, notify=dimensionChanged)
    categories = Property("QVariant", lambda self: self._categories, notify=dimensionChanged)
    selection = Property("QVariant", lambda self: self._selection, notify=selectionChanged)
    evidence = Property(QObject, lambda self: self._evidence, constant=True)

    @Slot(int)
    def setDimension(self, index: int) -> None:
        analysis = self._analysis
        if analysis is None or not 0 <= index < len(self._dimensions) or index == self._dimension:
            return
        if self._chosen.kind == "category":
            self.clearSelection()

        def work(job):
            with job.watch(analysis.con):
                return payload.categories(analysis, index)

        def done(rows):
            self._dimension, self._categories = index, rows
            self.dimensionChanged.emit()

        self._runner.submit(work, done, self._app.report_error, channel="dimension", serial=True)

    @Slot(str, str, str)
    def select(self, kind: str, ident: str, component: str) -> None:
        if self._analysis is None or kind not in ("all", "class", "category", "check"):
            return
        chosen = Selection(kind, ident, component if kind == "category" else "", self._dimension)
        self._chosen = chosen

        def then(found):
            self._selection = found
            self.selectionChanged.emit()

        self._evidence.refresh(chosen, extra=lambda a: payload.selection(a, chosen), then=then)

    @Slot()
    def clearSelection(self) -> None:
        self.select("all", "", "")

    # --------------------------------------------------------------- exports

    def _export(self, busy: str, write, title: str) -> None:
        analysis = self._analysis
        if analysis is None:
            return
        path, manifest = analysis.path, {**self._manifest, "name": self._summary.get("name", "")}

        def work(job):
            own = Analysis(path)
            try:
                with job.watch(own.con):
                    return write(own, manifest, job)
            finally:
                own.close()

        def done(target):
            self._app.notice.emit("success", title, str(target), str(target))

        self._runner.submit(work, done, self._app.report_error, channel="export", busy=busy)

    @Slot("QVariant")
    def exportReport(self, url) -> None:
        target = Path(local_path(url))
        name = safe_name(self._summary.get("name", "")) + " report.html"

        def write(analysis, manifest, job):
            path = unused_path(target / name) if target.is_dir() else (
                target if target.suffix.lower() in (".html", ".htm") else target.with_name(target.name + ".html"))
            return write_report(analysis, manifest, path, job)

        if str(target) not in ("", "."):
            self._export("Writing the report", write, "Report saved")

    @Slot("QVariant", bool)
    def exportRows(self, url, only_selection: bool) -> None:
        folder = Path(local_path(url))
        chosen = self._chosen if only_selection else Selection()
        stamp = dt.datetime.now().strftime("%Y-%m-%d")
        name = f"{safe_name(self._summary.get('name', ''))} {'selected rows' if only_selection else 'rows'} {stamp}"

        def write(analysis, manifest, job):
            return write_csv_folder(analysis, manifest, unused_path(folder / name), chosen, job)

        if str(folder) not in ("", "."):
            self._export("Saving rows", write, "Rows saved")
