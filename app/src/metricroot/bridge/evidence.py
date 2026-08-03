"""The evidence table: paged from DuckDB, never held in memory whole."""

from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import Property, QAbstractTableModel, QByteArray, QModelIndex, Qt, Signal, Slot

from ..engine.explore import Analysis, Selection
from ..engine.fmt import sign, signed

BLOCK = 200
CACHED_BLOCKS = 24
WAITING_BLOCKS = 4

_ROLE = Qt.ItemDataRole.UserRole
KIND, SIGN, CHANGED, NUMERIC, EARLIER_TEXT, LATER_TEXT = (_ROLE + i for i in range(1, 7))


def present(analysis: Analysis, row: dict) -> dict:
    """Everything the interface can ask about one row, formatted in the worker."""
    cells = analysis.cells(row)
    return {"cells": cells, "kind": row["cls"], "sign": sign(row["eff"]), "record": analysis.record(row),
            "text": analysis.row_text(row)}


def build_view(analysis: Analysis, selection: Selection, sort_column: int, descending: bool, search: str) -> dict:
    """Order the rows of a selection and load the first and last pages."""
    count, total = analysis.open_view(selection, sort_column, descending, search)
    blocks = {}
    for block in sorted({0, max(0, (count - 1) // BLOCK)}):
        blocks[block] = [present(analysis, r) for r in analysis.rows(block * BLOCK, BLOCK)]
    return {"count": count, "total": total, "blocks": blocks, "headers": analysis.columns(),
            "sumText": signed(total, analysis.places)}


class EvidenceModel(QAbstractTableModel):
    stateChanged = Signal()
    loadingChanged = Signal()
    failed = Signal(object)

    def __init__(self, runner, parent=None) -> None:
        super().__init__(parent)
        self._runner = runner
        self._analysis: Analysis | None = None
        self._selection = Selection()
        self._headers: list[dict] = []
        self._count = 0
        self._blocks: OrderedDict[int, list] = OrderedDict()
        self._wanted: list[int] = []
        self._fetching = False
        self._view = 0
        self._loading = False
        self._sort = 2
        self._descending = True
        self._search = ""
        self._sum_text = ""

    # ------------------------------------------------------------------ model

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else self._count

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._headers)

    def roleNames(self):
        names = {int(Qt.ItemDataRole.DisplayRole): b"display", KIND: b"kind", SIGN: b"sign", CHANGED: b"changed",
                 NUMERIC: b"numeric", EARLIER_TEXT: b"earlierText", LATER_TEXT: b"laterText"}
        return {k: QByteArray(v) for k, v in names.items()}

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < self._count or index.column() >= len(self._headers):
            return None
        row = self._row(index.row())
        cell = row["cells"][index.column()] if row else None
        if role == Qt.ItemDataRole.DisplayRole:
            return cell["text"] if cell else ""
        if role == KIND:
            return row["kind"] if row else ""
        if role == SIGN:
            return row["sign"] if row else 0
        if role == CHANGED:
            return bool(cell["changed"]) if cell else False
        if role == NUMERIC:
            return bool(self._headers[index.column()]["numeric"])
        if role == EARLIER_TEXT:
            return cell["earlierText"] if cell else ""
        if role == LATER_TEXT:
            return cell["laterText"] if cell else ""
        return None

    # ----------------------------------------------------------------- paging

    def _row(self, number: int):
        block, offset = divmod(number, BLOCK)
        rows = self._blocks.get(block)
        if rows is None:
            self._want(block)
            return None
        self._blocks.move_to_end(block)
        # Fetch the neighbour before the reader gets there.
        if offset > BLOCK * 3 // 4 and (block + 1) * BLOCK < self._count and block + 1 not in self._blocks:
            self._want(block + 1)
        elif offset < BLOCK // 4 and block and block - 1 not in self._blocks:
            self._want(block - 1)
        return rows[offset] if offset < len(rows) else None

    def _want(self, block: int) -> None:
        if block in self._wanted:
            return
        self._wanted.append(block)
        del self._wanted[:-WAITING_BLOCKS]  # a fast scroll leaves blocks behind
        self._next_block()

    def _next_block(self) -> None:
        if self._fetching or not self._wanted or self._analysis is None or self._loading:
            return
        block, view, analysis = self._wanted.pop(), self._view, self._analysis
        self._fetching = True

        def fetch(job):
            with job.watch(analysis.con):
                return [present(analysis, r) for r in analysis.rows(block * BLOCK, BLOCK)]

        def done(rows):
            if view != self._view:
                return
            self._store(block, rows)
            first, last = block * BLOCK, min(self._count, (block + 1) * BLOCK) - 1
            if last >= first:
                self.dataChanged.emit(self.index(first, 0), self.index(last, len(self._headers) - 1))

        def always():
            if view == self._view:
                self._fetching = False
                self._next_block()

        self._runner.submit(fetch, done, serial=True, channel="evidence-page", always=always)

    def _store(self, block: int, rows: list) -> None:
        self._blocks[block] = rows
        self._blocks.move_to_end(block)
        while len(self._blocks) > CACHED_BLOCKS:
            self._blocks.popitem(last=False)

    # ---------------------------------------------------------------- content

    def clear(self) -> None:
        self._runner.cancel("evidence")
        self._runner.cancel("evidence-page")
        self.beginResetModel()
        self._analysis = None
        self._selection = Selection()
        self._headers, self._count, self._sum_text, self._search = [], 0, "", ""
        self._sort, self._descending = 2, True
        self._new_view()
        self.endResetModel()
        self._set_loading(False)
        self.stateChanged.emit()

    def attach(self, analysis: Analysis, view: dict) -> None:
        """A newly opened run, with its default view already built."""
        self._runner.cancel("evidence")
        self._analysis = analysis
        self._selection = Selection()
        self._sort, self._descending, self._search = 2, True, ""
        self.show(view)

    def _new_view(self) -> None:
        self._view += 1
        self._blocks = OrderedDict()
        self._wanted = []
        self._fetching = False

    def show(self, view: dict) -> None:
        self._runner.cancel("evidence-page")
        self.beginResetModel()
        self._new_view()
        self._headers = [{k: h[k] for k in ("title", "numeric", "sortable", "widthHint")} for h in view["headers"]]
        self._count = view["count"]
        self._sum_text = view["sumText"]
        for block, rows in view["blocks"].items():
            self._store(block, rows)
        self.endResetModel()
        self._set_loading(False)
        self.stateChanged.emit()

    def refresh(self, selection: Selection | None = None, extra=None, then=None) -> None:
        """Rebuild the view in the background. Old rows stay until it is ready.

        ``extra(analysis)`` runs in the same worker and its value goes to ``then``.
        """
        if selection is not None:
            self._selection = selection
        analysis = self._analysis
        if analysis is None:
            return
        wanted = (self._selection, self._sort, self._descending, self._search)
        self._runner.cancel("evidence-page")
        self._set_loading(True)

        def work(job):
            with job.watch(analysis.con):
                return build_view(analysis, *wanted), (extra(analysis) if extra else None)

        def done(value):
            view, more = value
            self.show(view)
            if then:
                then(more)

        def failed(error):
            self._set_loading(False)
            self._next_block()  # the old rows are still on show
            self.failed.emit(error)

        self._runner.submit(work, done, failed, serial=True, channel="evidence")

    def _set_loading(self, value: bool) -> None:
        if value != self._loading:
            self._loading = value
            self.loadingChanged.emit()

    # --------------------------------------------------------------- QML API

    rowCountTotal = Property(int, lambda self: self._count, notify=stateChanged)
    loading = Property(bool, lambda self: self._loading, notify=loadingChanged)
    headers = Property("QVariant", lambda self: self._headers, notify=stateChanged)
    sortColumn = Property(int, lambda self: self._sort, notify=stateChanged)
    sortDescending = Property(bool, lambda self: self._descending, notify=stateChanged)
    search = Property(str, lambda self: self._search, notify=stateChanged)
    sumText = Property(str, lambda self: self._sum_text, notify=stateChanged)

    @Slot(int)
    def sortBy(self, column: int) -> None:
        if not 0 <= column < len(self._headers):
            return
        if column == self._sort:
            self._descending = not self._descending
        else:
            # Words start at A; numbers start with the largest.
            self._sort, self._descending = column, bool(self._headers[column]["numeric"])
        self.stateChanged.emit()
        self.refresh()

    @Slot(str)
    def setSearch(self, text: str) -> None:
        text = text.strip()
        if text != self._search:
            self._search = text
            self.stateChanged.emit()
            self.refresh()

    def cached_row(self, row: int):
        return self._row(row) if 0 <= row < self._count else None

    @Slot(int, result="QVariant")
    def record(self, row: int):
        found = self.cached_row(row)
        return found["record"] if found else None

    @Slot(int, result=str)
    def rowText(self, row: int) -> str:
        found = self.cached_row(row)
        return found["text"] if found else ""


__all__ = ["EvidenceModel", "build_view"]
