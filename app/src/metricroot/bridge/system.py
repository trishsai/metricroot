"""Small things the operating system does: reduced motion, showing files."""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import subprocess
import sys
from pathlib import Path


def reduced_motion() -> bool:
    """The "reduce motion" accessibility setting. False where unknown."""
    try:
        if sys.platform == "darwin":
            ctypes.cdll.LoadLibrary("/System/Library/Frameworks/AppKit.framework/AppKit")
            objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
            objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
            objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]
            send = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
            ask = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", objc))
            workspace = send(objc.objc_getClass(b"NSWorkspace"), objc.sel_registerName(b"sharedWorkspace"))
            return bool(workspace) and bool(
                ask(workspace, objc.sel_registerName(b"accessibilityDisplayShouldReduceMotion")))
        if sys.platform == "win32":
            enabled = ctypes.c_int(1)
            ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
            return not enabled.value
    except (OSError, AttributeError, TypeError):
        pass
    return False


def reveal(path: str) -> bool:
    """Show a file in Finder or Explorer."""
    target = Path(path)
    if not path or not target.exists():
        return False
    if sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/open", "-R", str(target)])
    elif sys.platform == "win32":
        explorer = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")
        subprocess.Popen(f'"{explorer}" /select,"{os.path.normpath(target)}"')
    else:
        subprocess.Popen(["xdg-open", str(target if target.is_dir() else target.parent)])
    return True
