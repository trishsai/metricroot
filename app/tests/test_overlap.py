"""Two files that hardly share a key must not get a confident explanation."""

from __future__ import annotations

import pytest
from conftest import write_csv


@pytest.mark.parametrize("shared, severity, verdict", [
    (0, "critical", "unreliable"), (1, "critical", "unreliable"), (10, "caution", "caution"), (60, None, "reliable")])
def test_verdict_follows_key_overlap(tmp_path, run_files, shared, severity, verdict):
    header = ["id", "revenue"]
    earlier = write_csv(tmp_path / "a.csv", header, [[f"K{i}", 10 + i] for i in range(100)])
    later = write_csv(tmp_path / "b.csv", header, [[f"K{i}", 10 + i] for i in range(100 - shared, 200 - shared)])
    run = run_files(earlier, later)
    check = run.check("key_overlap")
    assert (check["severity"] if check else None) == severity
    assert run.outcome["verdict"]["level"] == verdict
    # Holding back an explanation never changes the arithmetic.
    assert run.bucket("new")[0] == run.bucket("removed")[0] == 100 - shared
