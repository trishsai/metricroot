"""Metricroot's data engine: reading, comparing and reconciling two snapshots.

Pure Python and DuckDB. Nothing in this package imports Qt, and nothing opens a
network connection.
"""

from metricroot import __version__ as APP_VERSION

ENGINE_VERSION = "1"

__all__ = ["APP_VERSION", "ENGINE_VERSION"]
