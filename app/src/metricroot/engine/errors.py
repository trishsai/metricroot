"""Errors the rest of the app shows to people."""

from __future__ import annotations


class EngineError(Exception):
    """A problem with a short title and a plain explanation."""

    def __init__(self, title: str, detail: str = "") -> None:
        super().__init__(f"{title}. {detail}".strip())
        self.title = title
        self.detail = detail


class ImportProblem(EngineError):
    """A file that cannot be read."""


class Cancelled(Exception):
    """The job was cancelled; its result must be thrown away."""
