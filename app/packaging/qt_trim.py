"""Remove the parts of Qt that Metricroot does not use from a PyInstaller build.

PyInstaller's PySide6 hook collects every QML module in the wheel, which drags
in most Qt libraries. Here QML modules are kept by allow-list (a base list plus
whatever the app's own .qml files import), plugins by folder, and a Qt library
is kept only if something that is kept links to it.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

# QML module folders that are always kept. A folder entry covers its own files;
# sub-modules must be listed here (or imported by the app's QML).
BASE_MODULES = {
    "QtCore", "QtQml", "QtQml/Base", "QtQml/Models", "QtQml/WorkerScript",
    "QtQuick", "QtQuick/Window", "QtQuick/Layouts", "QtQuick/Templates",
    "QtQuick/Controls", "QtQuick/Controls/impl", "QtQuick/Controls/Basic", "QtQuick/Controls/Basic/impl",
    "QtQuick/Controls/Fusion", "QtQuick/Controls/Fusion/impl",
    "QtQuick/Dialogs", "QtQuick/Dialogs/quickimpl", "QtQuick/Dialogs/quickimpl/qml",
    "QtQuick/Dialogs/quickimpl/qml/+Basic", "QtQuick/Dialogs/quickimpl/qml/+Fusion",
    "QtQuick/Effects", "QtQuick/Shapes", "Qt/labs/folderlistmodel",
}
PLUGIN_DIRS = {"platforms", "styles", "imageformats", "iconengines"}
PLATFORM_PLUGINS = ("qcocoa", "qoffscreen", "qminimal", "qwindows")
IMAGE_PLUGINS = ("qsvg", "qsvgicon", "qjpeg", "qico", "qicns", "qgif")
IMPORT = re.compile(r"^\s*import\s+(Qt[A-Za-z0-9_.]*)", re.MULTILINE)


def imported_modules(qml_dir: Path) -> set[str]:
    found = set()
    for path in qml_dir.rglob("*.qml"):
        if not path.name.startswith("._"):
            for module in IMPORT.findall(path.read_text(encoding="utf-8", errors="replace")):
                found.add(module.replace(".", "/"))
    return found


def _split(dest: str) -> list[str]:
    return dest.replace("\\", "/").split("/")


def _keep(dest: str, modules: set[str]) -> bool:
    parts = _split(dest)
    if parts[0] != "PySide6":
        return True
    if "translations" in parts:
        return False
    if "qml" in parts[1:3]:
        folder = parts[parts.index("qml") + 1:-1]
        if not folder or "/".join(folder) in modules:
            return True
        # Resource sub-folders follow the module that contains them.
        return folder[-1] in {"images", "shaders", "icons"} and "/".join(folder[:-1]) in modules
    if "plugins" in parts[1:3]:
        group, name = parts[parts.index("plugins") + 1], parts[-1]
        if group not in PLUGIN_DIRS:
            return False
        stem = name.removeprefix("lib").split(".")[0]
        if group == "platforms":
            return stem in PLATFORM_PLUGINS
        if group in {"imageformats", "iconengines"}:
            return stem in IMAGE_PLUGINS
    return True


def _qt_library(dest: str) -> str | None:
    """Name of the Qt library an entry belongs to, or None if it is not one."""
    parts = _split(dest)
    for part in parts:
        if part.startswith("Qt") and part.endswith(".framework"):
            return part[: -len(".framework")]
    if len(parts) == 2 and parts[0] == "PySide6":
        match = re.fullmatch(r"Qt6(\w+)\.dll", parts[1], re.IGNORECASE)
        if match:
            return "Qt" + match.group(1)
    if len(parts) == 1 and re.fullmatch(r"Qt[A-Z0-9]\w*", parts[0]):
        return parts[0]  # top-level symlink to a framework binary (macOS)
    return None


def _links(path: str) -> set[str]:
    if sys.platform == "darwin":
        out = subprocess.run(["otool", "-L", path], capture_output=True, text=True, check=True).stdout
        return set(re.findall(r"/(Qt\w+)\.framework/", out))
    import pefile

    pe = pefile.PE(path, fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
    names = [entry.dll.decode() for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])]
    pe.close()
    return {"Qt" + m.group(1) for n in names if (m := re.fullmatch(r"Qt6(\w+)\.dll", n, re.IGNORECASE))}


def trim(binaries, datas, qml_dir: Path):
    extra = imported_modules(qml_dir) - BASE_MODULES
    modules = BASE_MODULES | extra
    binaries = [e for e in binaries if _keep(e[0], modules)]
    datas = [e for e in datas if _keep(e[0], modules)]
    if sys.platform not in {"darwin", "win32"}:
        return binaries, datas

    libraries: dict[str, list[str]] = {}
    queue: list[str] = []
    for dest, source, kind in binaries:
        if kind == "SYMLINK":
            continue
        name = _qt_library(dest)
        if name:
            libraries.setdefault(name.lower(), []).append(source)
        else:
            queue.append(source)

    used: set[str] = set()
    seen: set[str] = set()
    while queue:
        path = queue.pop()
        if path in seen:
            continue
        seen.add(path)
        for name in _links(path):
            key = name.lower()
            if key not in used:
                used.add(key)
                queue.extend(libraries.get(key, []))

    def wanted(entry) -> bool:
        name = _qt_library(entry[0])
        return name is None or name.lower() in used

    removed = {n for e in binaries if (n := _qt_library(e[0])) and n.lower() not in used}
    print(f"qt_trim: QML imports beyond the base list: {sorted(extra) or 'none'}")
    print(f"qt_trim: Qt libraries kept: {sorted(used)}")
    print(f"qt_trim: Qt libraries removed: {len(removed)}")
    return [e for e in binaries if wanted(e)], [e for e in datas if wanted(e)]
