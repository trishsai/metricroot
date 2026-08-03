"""Build-time only: fetch DuckDB's excel extension and prove it loads.

The app never downloads anything. This script places the extension at
``<dest>/<duckdb version>/<platform>/excel.duckdb_extension`` and verifies it by
loading it from that path; DuckDB refuses a file whose signature does not match.
The path of the verified file is the only thing printed to stdout.
"""

from __future__ import annotations

import argparse
import gzip
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb

NAME = "excel.duckdb_extension"


def _connect():
    return duckdb.connect(config={"autoinstall_known_extensions": False, "autoload_known_extensions": False})


def identify() -> tuple[str, str]:
    con = _connect()
    try:
        version = con.execute("SELECT library_version FROM pragma_version()").fetchone()[0]
        platform = con.execute("PRAGMA platform").fetchone()[0]
    finally:
        con.close()
    return version, platform


def verify(path: Path) -> None:
    con = _connect()
    try:
        con.execute("LOAD '" + str(path).replace("'", "''") + "'")
        if not con.execute("SELECT 1 FROM duckdb_functions() WHERE function_name = 'read_xlsx' LIMIT 1").fetchone():
            raise RuntimeError("the extension loaded but read_xlsx is not available")
    finally:
        con.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dest", type=Path, help="folder that receives <version>/<platform>/")
    args = parser.parse_args()

    version, platform = identify()
    target = args.dest.expanduser().resolve() / version / platform / NAME
    if not target.is_file():
        url = f"https://extensions.duckdb.org/{version}/{platform}/{NAME}.gz"
        print(f"downloading {url}", file=sys.stderr)
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".part")
        # The system curl verifies TLS against the operating system's trust store;
        # a python.org Python often has no certificates configured.
        packed = target.with_suffix(".gz")
        subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location", "--proto", "=https",
                        "--max-time", "300", "--output", str(packed), url], check=True)
        with gzip.open(packed, "rb") as source, open(partial, "wb") as out:
            shutil.copyfileobj(source, out)
        packed.unlink()
        partial.replace(target)
    verify(target)
    print(target.as_posix())
    return 0


if __name__ == "__main__":
    sys.exit(main())
