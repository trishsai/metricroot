"""The saved comparisons, as a list model."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from PySide6.QtCore import QAbstractListModel, QByteArray, QModelIndex, Qt

ROLES = ["comparisonId", "name", "metricText", "deltaText", "delta", "verdict", "whenText", "isSample", "runCount"]


def when_text(stamp: str) -> str:
    """"Today 14:03", "Yesterday 09:12" or "3 Mar 2026", in local time."""
    try:
        moment = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone()
    except (ValueError, AttributeError):
        return ""
    days = (dt.datetime.now().astimezone().date() - moment.date()).days
    if days == 0:
        return f"Today {moment:%H:%M}"
    if days == 1:
        return f"Yesterday {moment:%H:%M}"
    return f"{moment.day} {moment:%b %Y}"


class LibraryModel(QAbstractListModel):
    def __init__(self, store, parent=None) -> None:
        super().__init__(parent)
        self._store = store
        self._items: list[dict] = []

    def refresh(self) -> None:
        items = []
        for doc in self._store.list():
            last = doc["runs"][-1] if doc.get("runs") else {}
            items.append({
                "comparisonId": doc["id"], "name": doc.get("name", ""), "metricText": last.get("metricText", ""),
                "deltaText": last.get("deltaText", ""), "delta": float(Decimal(last.get("delta", "0"))),
                "verdict": last.get("verdict", ""), "whenText": when_text(last.get("createdAt", "")),
                "isSample": bool(doc.get("isSample")), "runCount": len(doc.get("runs", [])),
            })
        self.beginResetModel()
        self._items = items
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def roleNames(self):
        return {Qt.ItemDataRole.UserRole + 1 + i: QByteArray(name.encode()) for i, name in enumerate(ROLES)}

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._items):
            return None
        item = self._items[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return item["name"]
        position = role - Qt.ItemDataRole.UserRole - 1
        return item[ROLES[position]] if 0 <= position < len(ROLES) else None

    def items(self) -> list[dict]:
        return list(self._items)
