# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for macOS (Metricroot.app) and Windows (Metricroot folder).

Environment:
  METRICROOT_SRC               folder containing the metricroot package (default app/src)
  METRICROOT_EXCEL_EXT         folder with <version>/<platform>/excel.duckdb_extension
                               (empty or unset: build without the extension)
  MACOS_SIGN_IDENTITY          Developer ID identity; ad-hoc signing when unset
  METRICROOT_WIN_VERSION_FILE  Windows version resource
"""

import os
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

PACKAGING = Path(SPECPATH).resolve()
sys.path.insert(0, str(PACKAGING))
import qt_trim  # noqa: E402

SRC = Path(os.environ.get("METRICROOT_SRC") or PACKAGING.parent / "src").resolve()
PKG = SRC / "metricroot"
VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', (PKG / "__init__.py").read_text(encoding="utf-8")).group(1)
IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"


def junk(path: Path) -> bool:
    return "__pycache__" in path.parts or any(p.startswith("._") or p == ".DS_Store" for p in path.parts)


def data_tree(folder: str):
    base = PKG / folder
    found = []
    for path in sorted(base.rglob("*")):
        if path.is_file() and not junk(path.relative_to(PKG)) and path.suffix not in {".py", ".pyc"}:
            found.append((str(path), str(Path("metricroot") / path.parent.relative_to(PKG))))
    return found


datas = data_tree("qml") + data_tree("assets") + data_tree("sample")

sys.path.insert(0, str(SRC))
hidden = collect_submodules("metricroot")
# DuckDB's native module imports these lazily, where static analysis cannot see them.
hidden += ["decimal", "datetime", "uuid", "zoneinfo", "json", "PySide6.QtQuickControls2"]
hidden += collect_submodules("duckdb", filter=lambda name: not any(
    part in name for part in (".experimental", ".polars_io", ".bytes_io_wrapper", ".sqltypes.spark")))

a = Analysis(
    [str(PACKAGING / "launcher.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=datas,
    hiddenimports=hidden,
    hookspath=[],
    excludes=["tkinter", "numpy", "pandas", "pyarrow", "polars", "IPython", "matplotlib", "PIL", "lxml",
              "pytest", "_pytest", "setuptools", "pip"],
    noarchive=False,
)

# Drop Qt parts the interface does not use (other QML modules, plugins,
# translations and the libraries only they needed).
a.binaries, a.datas = qt_trim.trim(a.binaries, a.datas, PKG / "qml")

# The DuckDB extension is added after analysis, as plain data, so PyInstaller
# never rewrites or re-signs it: either would break DuckDB's own signature.
ext_root = os.environ.get("METRICROOT_EXCEL_EXT")
if ext_root:
    matches = sorted(Path(ext_root).glob("*/*/excel.duckdb_extension"))
    if not matches:
        raise SystemExit(f"no excel.duckdb_extension under {ext_root}")
    for match in matches:
        relative = match.relative_to(ext_root).as_posix()
        a.datas.append((f"metricroot/assets/duckdb/{relative}", str(match), "DATA"))

pyz = PYZ(a.pure)

icon_path = PKG / "assets" / "icon" / ("Metricroot.icns" if IS_MAC else "Metricroot.ico")
icon = str(icon_path) if icon_path.is_file() else None
identity = (os.environ.get("MACOS_SIGN_IDENTITY") or None) if IS_MAC else None

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Metricroot",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch="arm64" if IS_MAC else None,
    codesign_identity=identity,
    entitlements_file=str(PACKAGING / "entitlements.plist") if identity else None,
    icon=icon,
    version=os.environ.get("METRICROOT_WIN_VERSION_FILE") if IS_WIN else None,
)

coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="Metricroot")


def document_type(name, content_types, extensions):
    return {
        "CFBundleTypeName": name,
        "CFBundleTypeRole": "Viewer",
        "LSHandlerRank": "Alternate",
        "LSItemContentTypes": content_types,
        "CFBundleTypeExtensions": extensions,
    }


if IS_MAC:
    app = BUNDLE(
        coll,
        name="Metricroot.app",
        icon=icon,
        bundle_identifier="com.metricroot.app",
        version=VERSION,
        info_plist={
            "CFBundleName": "Metricroot",
            "CFBundleDisplayName": "Metricroot",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            # Highest deployment target among the Qt libraries and plugins shipped.
            "LSMinimumSystemVersion": "14.4",
            "LSApplicationCategoryType": "public.app-category.business",
            "LSRequiresNativeExecution": True,
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,
            "CFBundleDocumentTypes": [
                document_type("CSV file", ["public.comma-separated-values-text"], ["csv"]),
                document_type("Excel workbook", ["org.openxmlformats.spreadsheetml.sheet"], ["xlsx"]),
                document_type("Parquet file", ["org.apache.parquet"], ["parquet"]),
            ],
            "UTImportedTypeDeclarations": [{
                "UTTypeIdentifier": "org.apache.parquet",
                "UTTypeDescription": "Apache Parquet file",
                "UTTypeConformsTo": ["public.data"],
                "UTTypeTagSpecification": {"public.filename-extension": ["parquet"]},
            }],
        },
    )
