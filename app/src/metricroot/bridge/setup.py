"""``app.setup``: choosing two files and saying what to compare."""

from __future__ import annotations

import contextlib
import dataclasses
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ..engine import config as cfg
from ..engine.compare import preflight
from ..engine.dataset import Dataset, import_file
from ..engine.errors import EngineError
from ..engine.prepare import filter_values, parse_filter_number
from ..engine import dates
from . import payload
from .result import local_path

SIDES = ("earlier", "later")
_DELIMITERS = {",": "Comma", ";": "Semicolon", "\t": "Tab", "|": "Pipe", "": ""}
_COLUMN_KEYS = ("name", "type", "typeLabel", "nullCount", "nullText", "distinctCount", "distinctApprox",
                "isUnique", "keyScore", "samples")


def _file(state: str = "empty", name: str = "", error: dict | None = None) -> dict:
    return {"state": state, "fileName": name, "format": "", "sizeText": "", "rowCount": 0, "rowText": "",
            "columnCount": 0, "sheets": [], "sheet": "", "encoding": "", "delimiter": "", "error": error,
            "columns": [], "previewHeaders": [], "previewRows": []}


def _ready(dataset: Dataset) -> dict:
    meta = dataset.meta
    return {**_file("ready", meta["fileName"]), "format": meta["format"], "sizeText": meta["sizeText"],
            "rowCount": meta["rowCount"], "rowText": meta["rowText"], "columnCount": meta["columnCount"],
            "sheets": meta["sheets"], "sheet": meta["sheet"], "encoding": meta["encoding"],
            "delimiter": _DELIMITERS.get(meta["delimiter"], meta["delimiter"]),
            "columns": [{k: c[k] for k in _COLUMN_KEYS} for c in meta["columns"]],
            "previewHeaders": dataset.names, "previewRows": meta["previewRows"]}


def _renamed(config: cfg.Config, rename: dict[str, str]) -> cfg.Config:
    """The same configuration with earlier-file column names changed."""
    one = lambda name: rename.get(name, name)  # noqa: E731
    return dataclasses.replace(
        config, mapping=[{"earlier": one(p["earlier"]), "later": p["later"]} for p in config.mapping],
        keys=[one(k) for k in config.keys], metric_column=one(config.metric_column),
        categories=[one(c) for c in config.categories],
        filters=[{**f, "column": one(f["column"])} for f in config.filters])


def _referenced(config: cfg.Config) -> list[str]:
    names = [*config.keys, *config.categories, *(f["column"] for f in config.filters)]
    if config.metric_kind == "sum" and config.metric_column:
        names.append(config.metric_column)
    return names


class SetupObject(QObject):
    filesChanged = Signal()
    configChanged = Signal()
    checksChanged = Signal()
    preflightChanged = Signal()
    nameChanged = Signal()

    def __init__(self, app, runner, store) -> None:
        super().__init__(app)
        self._app = app
        self._runner = runner
        self._store = store
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._preflight)
        self.reset()

    # ------------------------------------------------------------------ state

    def reset(self, wanted: cfg.Config | None = None, comparison_id: str = "", name: str = "",
              last_later: tuple[Path, dict] | None = None) -> None:
        for channel in ("import-earlier", "import-later", "match", "preflight"):
            self._runner.cancel(channel)
        self._timer.stop()
        for dataset in getattr(self, "_datasets", {}).values():
            self._discard(dataset)
        self._datasets: dict[str, Dataset | None] = dict.fromkeys(SIDES)
        self._files = {s: _file() for s in SIDES}
        self._sources: dict[str, tuple] = {}
        self._config = cfg.Config()
        self._match: dict[str, str] | None = None  # earlier name -> "exact" | "guessed" | "manual"
        self._wanted = wanted
        self.comparison_id = comparison_id
        self._name = name
        self._named = bool(name)
        self._last_later = last_later
        self._checks: list = []
        self._preflight_busy = False
        if wanted is not None:
            self._config = dataclasses.replace(wanted, mapping=[dict(p) for p in wanted.mapping])
        self._announce()

    def _announce(self) -> None:
        for signal in (self.filesChanged, self.configChanged, self.checksChanged, self.preflightChanged,
                       self.nameChanged):
            signal.emit()

    def _discard(self, dataset: Dataset | None) -> None:
        if dataset is not None:
            with contextlib.suppress(OSError):
                dataset.db_path.unlink()

    # ------------------------------------------------------------------ files

    @Slot(str, "QVariant")
    def setFile(self, side: str, url) -> None:
        path = local_path(url)
        if side in SIDES and path:
            self._load(side, Path(path))

    def _load(self, side: str, path: Path, sheet: str | None = None, name: str | None = None,
              delimiter: str | None = None) -> None:
        name = name or path.name
        self._runner.cancel("match")
        self._runner.cancel("preflight")
        self._timer.stop()
        self._discard(self._datasets[side])
        self._datasets[side] = None
        self._files[side] = _file("loading", name)
        self._sources[side] = (path, name, delimiter)
        self._match = None
        self._checks, self._preflight_busy = [], False
        self._announce()
        store = self._store

        def work(job):
            return import_file(path, store.session_dir(), sheet=sheet, job=job, name=name, delimiter=delimiter)

        def done(dataset: Dataset):
            self._datasets[side] = dataset
            self._files[side] = _ready(dataset)
            # Read it again from the untouched copy if a different sheet is wanted.
            self._sources[side] = (dataset.snapshot, name, delimiter)
            if side == "later" and not self._named:
                self._name = Path(name).stem
                self.nameChanged.emit()
            self.filesChanged.emit()
            self.preflightChanged.emit()
            self._match_columns()

        def failed(error):
            title, detail = payload.explain(error)
            self._files[side] = _file("error", name, {"title": title, "detail": detail})
            self._announce()
            self._app.notice.emit("error", title, detail, "")

        self._runner.submit(work, done, failed, channel=f"import-{side}", discard=self._discard)

    @Slot(str)
    def clearFile(self, side: str) -> None:
        if side not in SIDES:
            return
        self._runner.cancel(f"import-{side}")
        self._runner.cancel("match")
        self._runner.cancel("preflight")
        self._timer.stop()
        self._discard(self._datasets[side])
        self._datasets[side] = None
        self._files[side] = _file()
        self._sources.pop(side, None)
        self._match = None
        self._checks, self._preflight_busy = [], False
        self._announce()

    @Slot(str, str)
    def setSheet(self, side: str, sheet: str) -> None:
        dataset = self._datasets.get(side)
        if dataset is None or sheet == dataset.meta["sheet"] or sheet not in dataset.meta["sheets"]:
            return
        path, name, delimiter = self._sources[side]
        self._load(side, path, sheet=sheet, name=name, delimiter=delimiter)

    @Slot()
    def swapFiles(self) -> None:
        if not all(self._datasets.values()):
            return
        self._runner.cancel("match")
        self._runner.cancel("preflight")
        self._datasets = {"earlier": self._datasets["later"], "later": self._datasets["earlier"]}
        self._files = {"earlier": self._files["later"], "later": self._files["earlier"]}
        self._sources = {"earlier": self._sources["later"], "later": self._sources["earlier"]}
        if self._match is not None:
            rename = {p["earlier"]: p["later"] for p in self._config.mapping}
            turned = _renamed(self._config, rename)
            self._match = {rename[n]: kind for n, kind in self._match.items() if n in rename}
            turned.mapping = [{"earlier": rename[p["earlier"]], "later": p["earlier"]} for p in self._config.mapping]
            order = self._datasets["earlier"].names
            turned.mapping.sort(key=lambda p: order.index(p["earlier"]))
            self._config = turned
            self._wanted = turned
        if not self._named:
            self._name = Path(self._files["later"]["fileName"]).stem
        self._announce()
        self._schedule_preflight()

    canUseLastLater = Property(
        bool, lambda self: self._last_later is not None and self._last_later[0].is_file(), notify=filesChanged)

    @Slot()
    def useLastLater(self) -> None:
        if not self.canUseLastLater:
            return
        path, meta = self._last_later
        self._load("earlier", path, sheet=meta.get("sheet") or None, name=meta["fileName"],
                   delimiter=meta.get("delimiter") or None)

    # --------------------------------------------------------------- matching

    def _match_columns(self) -> None:
        earlier, later = (self._datasets[s] for s in SIDES)
        if earlier is None or later is None:
            return
        wanted, rerun = self._wanted, bool(self.comparison_id)

        def work(job):
            pairs = cfg.suggest_mapping(earlier, later, job)
            kinds = {p["earlier"]: p["match"] for p in pairs}
            mapped = {p["earlier"]: p["later"] for p in pairs}
            chosen = None
            if wanted is not None:
                # "region -> sales_region" must still work when the old later file is now the earlier one.
                rename = {p["earlier"]: p["later"] for p in wanted.mapping
                          if earlier.column(p["earlier"]) is None and earlier.column(p["later"]) is not None}
                chosen = _renamed(wanted, rename)
                for pair in chosen.mapping:
                    a, b = pair["earlier"], pair["later"]
                    if earlier.column(a) is not None and later.column(b) is not None:
                        for other in [k for k, v in mapped.items() if v == b and k != a]:
                            del mapped[other], kinds[other]
                        mapped[a], kinds[a] = b, "exact" if a == b else "manual"
                usable = all(earlier.column(n) is not None and n in mapped for n in _referenced(chosen))
                if not usable and not rerun:
                    chosen = None
            mapping = [{"earlier": n, "later": mapped[n]} for n in earlier.names if n in mapped]
            if chosen is None:
                found = cfg.suggest(earlier, later, mapping, job)
                chosen = cfg.Config(mapping=mapping, keys=found["keys"], metric_kind=found["metricKind"],
                                    metric_column=found["metricColumn"], categories=found["categories"])
            else:
                chosen = dataclasses.replace(chosen, mapping=mapping)
            return chosen, kinds

        def done(value):
            self._config, self._match = value
            self.configChanged.emit()
            self._schedule_preflight()

        self._runner.submit(work, done, self._app.report_error, channel="match")

    # ------------------------------------------------------------------- rows

    def _rows(self) -> list[dict]:
        earlier, later = (self._datasets[s] for s in SIDES)
        if earlier is None or later is None or self._match is None:
            return []
        config = self._config
        mapped = {p["earlier"]: p["later"] for p in config.mapping}
        taken = set(mapped.values())
        pairs = [(c, later.column(mapped[c["name"]]) if c["name"] in mapped else None) for c in earlier.columns]
        pairs += [(None, c) for c in later.columns if c["name"] not in taken]
        rows = []
        for index, (a, b) in enumerate(pairs):
            name = a["name"] if a else ""
            both = a is not None and b is not None
            note, severity = "", ""
            if a is None:
                note, severity = "Only in the later file", "info"
            elif b is None:
                note, severity = "Only in the earlier file. It is not compared.", "info"
            elif name in config.keys and not (a["isUnique"] and b["isUnique"]) and len(config.keys) == 1:
                note, severity = "Values repeat or are blank, so some rows can’t be matched.", "caution"
            elif a["type"] != b["type"] and "empty" not in (a["type"], b["type"]) \
                    and not {a["type"], b["type"]} <= {"integer", "decimal"}:
                note, severity = f"{a['typeLabel']} before, {b['typeLabel'].lower()} now", "caution"
            numeric = both and all(c["numericShare"] >= 0.5 and c["type"] not in ("date", "boolean") for c in (a, b))
            row = {"index": index, "earlier": name, "later": b["name"] if b else "",
                   "matchKind": self._match.get(name, "none") if both else "none",
                   "isKey": both and name in config.keys,
                   "isMetric": both and config.metric_kind == "sum" and name == config.metric_column,
                   "isCategory": both and name in config.categories,
                   "canBeMetric": bool(numeric), "note": note, "noteSeverity": severity}
            for side, column in (("earlier", a), ("later", b)):
                row[f"{side}Type"] = column["type"] if column else ""
                row[f"{side}TypeLabel"] = column["typeLabel"] if column else ""
                row[f"{side}NullText"] = column["nullText"] if column else ""
                row[f"{side}Samples"] = ", ".join(column["samples"][:2]) if column else ""
            rows.append(row)
        return rows

    def _row_name(self, index: int) -> str:
        rows = self._rows()
        if 0 <= index < len(rows) and rows[index]["earlier"] and rows[index]["later"]:
            return rows[index]["earlier"]
        return ""

    def _edited(self) -> None:
        self._wanted = self._config
        self.configChanged.emit()
        self._schedule_preflight()

    @Slot(str, str)
    def setMapping(self, earlier_name: str, later_name: str) -> None:
        earlier, later = (self._datasets[s] for s in SIDES)
        if earlier is None or later is None or self._match is None or earlier.column(earlier_name) is None:
            return
        if later_name and later.column(later_name) is None:
            return
        mapped = {p["earlier"]: p["later"] for p in self._config.mapping}
        previous = mapped.pop(earlier_name, None)
        if later_name:
            for other in [k for k, v in mapped.items() if v == later_name]:
                del mapped[other]
                self._unused(other)
            mapped[earlier_name] = later_name
            if later_name != previous:
                self._match[earlier_name] = "manual"
        else:
            self._unused(earlier_name)
        self._config.mapping = [{"earlier": n, "later": mapped[n]} for n in earlier.names if n in mapped]
        self._edited()

    def _unused(self, name: str) -> None:
        config = self._config
        config.keys = [k for k in config.keys if k != name]
        config.categories = [c for c in config.categories if c != name]
        config.filters = [f for f in config.filters if f["column"] != name]
        if config.metric_column == name:
            config.metric_column = ""

    def _ordered(self, names: list[str]) -> list[str]:
        order = self._datasets["earlier"].names
        return sorted(names, key=lambda n: order.index(n) if n in order else len(order))

    @Slot(int)
    def toggleKey(self, index: int) -> None:
        name = self._row_name(index)
        if not name:
            return
        config = self._config
        if name in config.keys:
            config.keys = [k for k in config.keys if k != name]
        else:
            # Part of a key can also be a category, for example country in (country, year).
            config.keys = self._ordered([*config.keys, name])
            if config.metric_column == name:
                config.metric_column = ""
        self._edited()

    @Slot(int)
    def setMetricColumn(self, index: int) -> None:
        rows = self._rows()
        name = self._row_name(index)
        if not name or not rows[index]["canBeMetric"]:
            return
        config = self._config
        config.metric_kind, config.metric_column = "sum", name
        config.keys = [k for k in config.keys if k != name]
        config.categories = [c for c in config.categories if c != name]
        self._edited()

    @Slot(str)
    def setMetricKind(self, kind: str) -> None:
        if kind in ("sum", "count") and kind != self._config.metric_kind:
            self._config.metric_kind = kind
            self._edited()

    @Slot(int)
    def toggleCategory(self, index: int) -> None:
        name = self._row_name(index)
        if not name:
            return
        config = self._config
        if name in config.categories:
            config.categories = [c for c in config.categories if c != name]
        else:
            config.categories = self._ordered([*config.categories, name])
            if config.metric_column == name:
                config.metric_column = ""
        self._edited()

    @Slot(str)
    def setNumberStyle(self, style: str) -> None:
        if style in cfg.NUMBER_STYLES and style != self._config.number_style:
            self._config.number_style = style
            self._edited()

    # ---------------------------------------------------------------- filters

    def _filter_type(self, column: str) -> str:
        earlier, later = (self._datasets[s] for s in SIDES)
        if earlier is None or later is None:
            return "text"
        return cfg.filter_type(earlier, later, self._config, column)

    @Slot(str, result="QVariant")
    def filterOps(self, column: str) -> list[dict]:
        kind = self._filter_type(column)
        allowed = {"number": ("eq", "ne", "gt", "ge", "lt", "le", "in", "blank", "not_blank"),
                   "date": ("eq", "ne", "gt", "ge", "lt", "le", "blank", "not_blank"),
                   "text": ("eq", "ne", "in", "contains", "blank", "not_blank")}[kind]
        needs = {op: n for op, _, n in cfg.FILTER_OPS}
        return [{"op": op, "label": cfg.op_label(op, kind), "needsValue": needs[op]} for op in allowed]

    @Slot(str, str, str)
    def addFilter(self, column: str, op: str, value: str) -> None:
        if not any(o["op"] == op for o in self.filterOps(column)):
            return
        kind = self._filter_type(column)
        if op not in ("blank", "not_blank", "contains"):
            values = filter_values(value, op, number=kind == "number")
            try:
                for text in values:
                    if kind == "number":
                        # On automatic the file decides how numbers are written, so
                        # accept both ways here; the checks then read it in the file's style.
                        self._readable_number(text)
                    elif kind == "date" and dates.parse_value(text) is None:
                        raise EngineError("That filter value is not a date", f"Write “{text}” as YYYY-MM-DD.")
            except EngineError as error:
                self._app.report_error(error)
                return
        self._config.filters = [*self._config.filters, {"column": column, "op": op, "value": value}]
        self._edited()

    def _readable_number(self, text: str) -> None:
        style = cfg.NUMBER_STYLES.get(self._config.number_style)
        try:
            parse_filter_number(text, style or "en")
        except EngineError:
            if style:
                raise
            parse_filter_number(text, "eu")

    @Slot(int)
    def removeFilter(self, index: int) -> None:
        if 0 <= index < len(self._config.filters):
            del self._config.filters[index]
            self._edited()

    # -------------------------------------------------------------- preflight

    def _set_preflight_busy(self, value: bool) -> None:
        if value != self._preflight_busy:
            self._preflight_busy = value
            self.preflightChanged.emit()

    def _schedule_preflight(self) -> None:
        self._runner.cancel("preflight")
        if all(self._datasets.values()) and self._match is not None:
            self._set_preflight_busy(True)
            self._timer.start()
        self.preflightChanged.emit()

    def _preflight(self) -> None:
        earlier, later = (self._datasets[s] for s in SIDES)
        if earlier is None or later is None:
            return
        config = dataclasses.replace(self._config, mapping=[dict(p) for p in self._config.mapping],
                                     keys=list(self._config.keys), categories=list(self._config.categories),
                                     filters=[dict(f) for f in self._config.filters])
        temp = self._store.session_dir() / "tmp"

        def work(job):
            return [payload.check_dict(c) for c in preflight(earlier, later, config, job, temp_dir=temp)]

        def done(found):
            self._checks = found
            self.checksChanged.emit()
            self._set_preflight_busy(False)

        def failed(error):
            self._checks = [{"id": "preflight", "severity": "critical",
                             "title": getattr(error, "title", "The files could not be checked"),
                             "detail": getattr(error, "detail", "") or str(error)[:300], "count": 0,
                             "hasRows": False}]
            self.checksChanged.emit()
            self._set_preflight_busy(False)

        self._runner.submit(work, done, failed, channel="preflight")

    # -------------------------------------------------------------------- run

    def _blocked(self) -> str:
        states = {s: self._files[s]["state"] for s in SIDES}
        if "loading" in states.values():
            return "Reading the files\u2026"
        for side in SIDES:
            if states[side] != "ready":
                return f"Add the {side} file."
        if self._match is None:
            return "Matching the columns\u2026"
        return self._config.problem(self._datasets["earlier"], self._datasets["later"])

    @Slot()
    def run(self) -> None:
        if self._blocked() or self._runner.busy:
            return
        earlier, later = (self._datasets[s] for s in SIDES)
        config = cfg.Config.from_dict(self._config.to_dict())
        name = self._name.strip() or Path(later.meta["fileName"]).stem
        store, comparison_id = self._store, self.comparison_id

        def work(job):
            return store.run(earlier, later, config, name=name, comparison_id=comparison_id, job=job)

        def done(value):
            cid, run_id, _ = value
            self.comparison_id = cid
            self._app.library_changed()
            self._app.open_run_when_ready(cid, run_id)

        def cancelled_after(value):
            self._app.library_changed()

        self._runner.submit(work, done, self._app.report_error, channel="open", busy="Comparing",
                            discard=cancelled_after)

    @Slot(str)
    def setName(self, name: str) -> None:
        name = name.strip()
        if name != self._name:
            self._name, self._named = name, bool(name)
            self.nameChanged.emit()

    # --------------------------------------------------------------- QML API

    earlier = Property("QVariant", lambda self: self._files["earlier"], notify=filesChanged)
    later = Property("QVariant", lambda self: self._files["later"], notify=filesChanged)
    rows = Property("QVariant", _rows, notify=configChanged)
    metricKind = Property(str, lambda self: self._config.metric_kind, notify=configChanged)
    metricLabel = Property(str, lambda self: self._config.metric_label(), notify=configChanged)
    keyLabel = Property(str, lambda self: " and ".join(self._config.keys), notify=configChanged)
    categoryLabels = Property("QVariant", lambda self: list(self._config.categories), notify=configChanged)
    numberStyle = Property(str, lambda self: self._config.number_style, notify=configChanged)
    filters = Property(
        "QVariant",
        lambda self: [{**f, "opLabel": cfg.op_label(f["op"], self._filter_type(f["column"]))}
                      for f in self._config.filters],
        notify=configChanged)
    checks = Property("QVariant", lambda self: self._checks, notify=checksChanged)
    preflightBusy = Property(bool, lambda self: self._preflight_busy, notify=preflightChanged)
    canRun = Property(bool, lambda self: not self._blocked(), notify=preflightChanged)
    blockedReason = Property(str, lambda self: self._blocked(), notify=preflightChanged)
    name = Property(str, lambda self: self._name, notify=nameChanged)
