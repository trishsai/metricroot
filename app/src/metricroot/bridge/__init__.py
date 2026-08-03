"""Qt objects the QML talks to, and the worker threads behind them.

``create_app_object`` returns the ``app`` context property.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject

__all__ = ["create_app_object"]


def create_app_object(home: Path | None = None) -> QObject:
    """Build the ``app`` object. A Qt application must already exist."""
    from .app import AppObject

    return AppObject(home)
