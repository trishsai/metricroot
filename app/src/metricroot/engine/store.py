"""Saved comparisons on disk: snapshots, runs, manifests, settings.

    comparisons/<id>/comparison.json
    comparisons/<id>/snapshots/<sha256>.<ext>
    comparisons/<id>/runs/<run id>/manifest.json
    comparisons/<id>/runs/<run id>/analysis.duckdb   (derived, rebuildable)
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import threading
import uuid
from decimal import Decimal
from pathlib import Path

from .compare import ANALYSIS_NAME, compare
from .config import Config
from .dataset import Dataset, import_file
from .db import Job
from .errors import EngineError
from .fmt import signed

MANIFEST_FORMAT = 1
_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")


def default_home() -> Path:
    override = os.environ.get("METRICROOT_HOME")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Metricroot"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Metricroot"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "Metricroot"


def now() -> str:
    return dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def write_json(path: Path, data) -> None:
    """Write completely or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(data, out, indent=2, ensure_ascii=False)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temp)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def remove_tree(path: Path) -> None:
    """rmtree that also removes the read-only snapshot copies on Windows."""
    def retry(function, target, _error):
        with contextlib.suppress(OSError):
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            function(target)

    if path.exists():
        shutil.rmtree(path, onexc=retry)


def _alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
        return bool(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


class Store:
    def __init__(self, home: Path | None = None) -> None:
        self.home = Path(home) if home else default_home()
        self.root = self.home / "comparisons"
        self.root.mkdir(parents=True, exist_ok=True)
        self._session: Path | None = None
        self._lock = threading.Lock()

    # -------------------------------------------------------------- workspace

    def session_dir(self) -> Path:
        """Scratch space for files being set up; emptied when the app closes."""
        with self._lock:  # two files are often imported at the same moment
            if self._session is None:
                staging = self.home / "staging"
                staging.mkdir(parents=True, exist_ok=True)
                for old in staging.iterdir():
                    pid = old.name.split("-")[0]
                    if not pid.isdigit() or not _alive(int(pid)):
                        remove_tree(old)
                session = staging / f"{os.getpid()}-{new_id()}"
                session.mkdir()
                self._session = session
            return self._session

    def close(self) -> None:
        if self._session is not None:
            remove_tree(self._session)
            self._session = None

    # ------------------------------------------------------------ comparisons

    def folder(self, comparison_id: str) -> Path:
        if not _ID.fullmatch(comparison_id or ""):
            raise EngineError("No such comparison", "")
        return self.root / comparison_id

    def run_dir(self, comparison_id: str, run_id: str) -> Path:
        if not _ID.fullmatch(run_id or ""):
            raise EngineError("No such run", "")
        return self.folder(comparison_id) / "runs" / run_id

    def load(self, comparison_id: str) -> dict:
        doc = read_json(self.folder(comparison_id) / "comparison.json")
        if not doc:
            raise EngineError("This comparison can’t be opened", "Its files are missing or damaged.")
        return doc

    def list(self) -> list[dict]:
        found = []
        for folder in self.root.iterdir():
            doc = read_json(folder / "comparison.json") if folder.is_dir() else None
            if doc and doc.get("id") == folder.name:
                found.append(doc)
        return sorted(found, key=lambda d: (d.get("updatedAt", ""), d["id"]), reverse=True)

    def rename(self, comparison_id: str, name: str) -> None:
        doc = self.load(comparison_id)
        doc["name"] = name.strip()[:200] or doc["name"]
        write_json(self.folder(comparison_id) / "comparison.json", doc)

    def delete(self, comparison_id: str) -> None:
        remove_tree(self.folder(comparison_id))

    def manifest(self, comparison_id: str, run_id: str) -> dict:
        found = read_json(self.run_dir(comparison_id, run_id) / "manifest.json")
        if not found:
            raise EngineError("This run can’t be opened", "Its record is missing or damaged.")
        return found

    def analysis_path(self, comparison_id: str, run_id: str) -> Path:
        return self.run_dir(comparison_id, run_id) / ANALYSIS_NAME

    def snapshot_path(self, comparison_id: str, file_meta: dict) -> Path:
        return self.folder(comparison_id) / "snapshots" / Path(file_meta["snapshot"]).name

    def _keep_snapshot(self, comparison_id: str, dataset: Dataset) -> None:
        folder = self.folder(comparison_id) / "snapshots"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / dataset.meta["snapshot"]
        if target.exists():
            return
        partial = folder / f".{new_id()}.part"
        shutil.copyfile(dataset.snapshot, partial)
        os.replace(partial, target)
        os.chmod(target, stat.S_IREAD | stat.S_IRGRP)

    # ------------------------------------------------------------------- runs

    def run(self, earlier: Dataset, later: Dataset, config: Config, *, name: str, comparison_id: str = "",
            is_sample: bool = False, job: Job | None = None) -> tuple[str, str, dict]:
        """Compare, save the manifest and return (comparison id, run id, manifest)."""
        job = job or Job()
        comparison_id = comparison_id or new_id()
        folder = self.folder(comparison_id)
        doc = read_json(folder / "comparison.json")
        created = not folder.exists()
        run_id = new_id()
        run_dir = self.run_dir(comparison_id, run_id)
        done = False
        try:
            job.say("Keeping a copy of both files")
            for dataset in (earlier, later):
                self._keep_snapshot(comparison_id, dataset)
            outcome = compare(earlier, later, config, run_dir, job)
            moment = now()
            manifest = build_manifest(outcome, earlier, later, config, name=name, comparison_id=comparison_id,
                                      run_id=run_id, created=moment)
            job.check()
            write_json(run_dir / "manifest.json", manifest)
            doc = doc or {"id": comparison_id, "createdAt": moment, "runs": [], "isSample": is_sample}
            doc.update(name=name, updatedAt=moment, config=config.to_dict())
            delta = Decimal(outcome["totals"]["delta"])
            doc["runs"].append({
                "runId": run_id, "createdAt": moment, "delta": outcome["totals"]["delta"],
                "deltaText": signed(delta, outcome["decimals"]), "verdict": outcome["verdict"]["level"],
                "metricText": config.metric_label(),
            })
            write_json(folder / "comparison.json", doc)
            done = True
        finally:
            if not done:
                remove_tree(folder if created else run_dir)
        return comparison_id, run_id, manifest

    def rebuild(self, comparison_id: str, run_id: str, job: Job | None = None) -> dict:
        """Recreate analysis.duckdb from the manifest and the stored copies."""
        job = job or Job()
        manifest = self.manifest(comparison_id, run_id)
        with tempfile.TemporaryDirectory(dir=self.session_dir(), ignore_cleanup_errors=True) as work:
            sides = {}
            for side in ("earlier", "later"):
                sides[side] = import_recorded(self.snapshot_path(comparison_id, manifest["files"][side]),
                                              manifest["files"][side], Path(work), job)
            return compare(sides["earlier"], sides["later"], Config.from_dict(manifest["config"]),
                           self.run_dir(comparison_id, run_id), job)


def import_recorded(path: Path, file_meta: dict, work: Path, job: Job | None = None,
                    require_hash: bool = True) -> Dataset:
    """Import a file the way a manifest says it was read."""
    if not path.is_file():
        raise EngineError("A stored file is missing", f"{file_meta['fileName']} is not where it was saved.")
    dataset = import_file(path, work, sheet=file_meta.get("sheet") or None, job=job, name=file_meta["fileName"],
                          delimiter=file_meta.get("delimiter") or None)
    if require_hash and dataset.meta["sha256"] != file_meta["sha256"]:
        raise EngineError("A file is not the one that was compared",
                          f"{file_meta['fileName']} has a different fingerprint from the manifest.")
    return dataset


def build_manifest(outcome: dict, earlier: Dataset, later: Dataset, config: Config, *, name: str,
                   comparison_id: str, run_id: str, created: str) -> dict:
    from .compare import _file_meta

    return {
        "format": MANIFEST_FORMAT, "comparisonId": comparison_id, "runId": run_id, "name": name,
        "createdAt": created,
        "files": {"earlier": _file_meta(earlier), "later": _file_meta(later)},
        "config": config.to_dict(), **outcome,
    }


def same_results(a: dict, b: dict) -> list[str]:
    """Names of the result fields that differ between two manifests or outcomes."""
    return [key for key in ("totals", "rows", "buckets", "checks", "verdict", "dimensions", "numberStyles",
                            "decimals", "affected", "reconciles") if a.get(key) != b.get(key)]
