"""Application entry point: ``python -m metricroot`` and the packaged app.

Developer helpers (see docs/packaging.md):

    --smoke-test           open the bundled sample, print one JSON line, exit 0/1
    --screenshot PATH      save the window as an image and exit
    --size WxH  --theme light|dark  --page welcome|setup|result  --delay MS
    --report PATH          also write the JSON line to a file (needed on Windows,
                           where a windowed executable has no stdout)

Two data files on the command line start a new comparison of the first
(earlier) with the second (later).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle

from metricroot import __version__

APP_NAME = "Metricroot"


def package_dir() -> Path:
    """Folder holding qml/, assets/ and sample/, both from source and frozen."""
    frozen_root = getattr(sys, "_MEIPASS", None)
    if frozen_root:
        return Path(frozen_root) / "metricroot"
    return Path(__file__).resolve().parent


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="metricroot", description="Find the records behind a changed number.")
    parser.add_argument("files", nargs="*", help="earlier and later data files")
    parser.add_argument("--smoke-test", action="store_true", help="load the app and the sample, then exit")
    parser.add_argument("--screenshot", metavar="PATH", help="save a picture of the window, then exit")
    parser.add_argument("--size", type=_size, metavar="WxH")
    parser.add_argument("--theme", choices=("light", "dark"))
    parser.add_argument("--page", choices=("welcome", "setup", "result"))
    parser.add_argument("--delay", type=int, default=1200, metavar="MS", help="settle time before a screenshot")
    parser.add_argument("--report", metavar="PATH", help="also write the JSON line to this file")
    parser.add_argument("--timeout", type=float, default=90.0, help="seconds to wait in helper modes")
    parser.add_argument("--version", action="version", version=f"Metricroot {__version__}")
    # Unknown arguments are ignored so that whatever the OS appends cannot stop the app.
    args, _unknown = parser.parse_known_args(argv)
    return args


def _size(text: str) -> tuple[int, int]:
    try:
        width, height = (int(part) for part in text.lower().split("x"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected WxH, got {text!r}") from None
    if width < 200 or height < 200:
        raise argparse.ArgumentTypeError("size must be at least 200x200")
    return width, height


def fail(message: str, interactive: bool) -> int:
    """Readable failure: stderr always, plus a dialog when launched by double click."""
    if sys.stderr is not None:
        print(f"Metricroot could not start.\n{message}", file=sys.stderr, flush=True)
    frozen = getattr(sys, "frozen", False)
    if interactive and frozen and not (sys.stderr is not None and sys.stderr.isatty()):
        text = message[:1500]
        if sys.platform == "darwin":
            script = 'on run argv\ndisplay alert "Metricroot could not start" message (item 1 of argv)\nend run'
            subprocess.run(["/usr/bin/osascript", "-e", script, text], check=False)
        elif sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.MessageBoxW(None, text, "Metricroot could not start", 0x10)
    return 1


class FileOpenFilter(QObject):
    """macOS sends files opened from Finder as events, not as arguments."""

    def __init__(self) -> None:
        super().__init__()
        self.pending: list[str] = []
        self.handler = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)  # several files arrive as separate events
        self._timer.timeout.connect(self.flush)

    def eventFilter(self, obj, event):  # noqa: N802 (Qt naming)
        if event.type() == QEvent.Type.FileOpen and event.file():
            self.pending.append(event.file())
            self._timer.start()
            return True
        return False

    def flush(self) -> None:
        if self.handler and self.pending:
            files, self.pending = self.pending, []
            self.handler(files)


def open_files(bridge: QObject, files: list[str]) -> None:
    """Two files: a new comparison of the two. One file: fill the empty side.

    Unsupported or unreadable files are passed on too: the setup page is where
    the app explains what is wrong with them.
    """
    paths = [Path(f).expanduser().resolve() for f in files]
    if not paths:
        return
    setup = bridge.property("setup")
    if len(paths) >= 2:
        bridge.newComparison()
        sides = ("earlier", "later")
    else:
        if bridge.property("page") != "setup":
            bridge.newComparison()
        earlier = setup.property("earlier") or {}
        sides = ("earlier",) if earlier.get("state", "empty") == "empty" else ("later",)
    for side, path in zip(sides, paths):
        setup.setFile(side, QUrl.fromLocalFile(str(path)).toString())


def wait_for(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        if predicate():
            return True
        time.sleep(0.01)
    return False


def pause(seconds: float) -> None:
    wait_for(lambda: False, seconds)


def _summary(bridge: QObject) -> dict:
    result = bridge.property("result")
    if result is None:
        return {}
    value = result.property("summary")
    return value if isinstance(value, dict) else {}


def _result_ready(bridge: QObject) -> bool:
    return bridge.property("page") == "result" and not bridge.property("busy") and "earlier" in _summary(bridge)


def show_page(bridge: QObject, page: str, files: list[str], timeout: float, errors: list[str]) -> None:
    """Bring the app to the requested page, raising RuntimeError if it does not get there."""
    pause(0.3)  # let the first-launch sample start, if the bridge starts one
    wait_for(lambda: not bridge.property("busy"), timeout)
    if page == "result":
        if len(files) >= 2:
            open_files(bridge, files)
            setup = bridge.property("setup")
            if not wait_for(lambda: bool(setup.property("canRun")) or bool(errors), timeout) or errors:
                reason = errors[0] if errors else setup.property("blockedReason")
                raise RuntimeError(f"the two files are not ready to compare: {reason}")
            setup.run()
        elif not (_result_ready(bridge) and _summary(bridge).get("isSample")):
            bridge.openSample()
        if not wait_for(lambda: _result_ready(bridge) or bool(errors), timeout) or errors:
            raise RuntimeError(errors[0] if errors else "no result appeared before the timeout")
    elif page == "setup":
        if files:
            open_files(bridge, files)
        else:
            bridge.newComparison()
        if not wait_for(lambda: bridge.property("page") == "setup" and not bridge.property("busy"), timeout):
            raise RuntimeError("the setup page did not appear")
    elif page == "welcome" and bridge.property("page") != "welcome":
        raise RuntimeError("the welcome page cannot be reached from the command line")


def check_excel_extension() -> str:
    """Load the bundled DuckDB excel extension, if there is one, without any download."""
    found = sorted((package_dir() / "assets" / "duckdb").glob("*/*/excel.duckdb_extension"))
    if not found:
        return "absent"
    import duckdb

    con = duckdb.connect(config={"autoinstall_known_extensions": False, "autoload_known_extensions": False})
    try:
        con.execute("LOAD '" + str(found[-1]).replace("'", "''") + "'")
    except duckdb.Error as error:
        return f"failed: {error}"
    finally:
        con.close()
    return "ok"


def emit(payload: dict, report: str | None) -> None:
    line = json.dumps(payload, default=str)
    if sys.stdout is not None:
        print(line, flush=True)
    if report:
        Path(report).write_text(line + "\n", encoding="utf-8")


def run_smoke_test(bridge, args, errors, qml_warnings) -> int:
    payload: dict = {"ok": False, "version": __version__}
    try:
        payload["excelExtension"] = check_excel_extension()
        show_page(bridge, "result", [], args.timeout, errors)
        pause(0.5)  # give the result page a chance to render and report QML errors
        summary = _summary(bridge)
        payload.update({key: summary.get(key) for key in ("earlier", "later", "unexplained", "reconciles", "verdict")})
        payload["qmlWarnings"] = len(qml_warnings)
        payload["ok"] = (
            summary.get("unexplained") is not None
            and summary.get("reconciles", True) is not False
            and not payload["excelExtension"].startswith("failed")
        )
    except Exception as error:  # any failure must end in a JSON line and exit 1
        payload["error"] = f"{type(error).__name__}: {error}"
    if qml_warnings and sys.stderr is not None:
        print("\n".join(qml_warnings[:20]), file=sys.stderr)
    emit(payload, args.report)
    return 0 if payload["ok"] else 1


def run_screenshot(bridge, window, args, errors) -> int:
    payload: dict = {"ok": False, "path": args.screenshot}
    try:
        bridge.setSetting("motion", "reduced")
        if args.theme:
            bridge.setSetting("theme", args.theme)
        if args.size:
            window.setWidth(args.size[0])
            window.setHeight(args.size[1])
        window.show()
        page = args.page or ("result" if len(args.files) >= 2 else "setup" if args.files else None)
        if page:
            show_page(bridge, page, args.files, args.timeout, errors)
        else:
            pause(0.3)
            wait_for(lambda: not bridge.property("busy"), args.timeout)
        pause(args.delay / 1000)
        image = window.grabWindow()
        target = Path(args.screenshot).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        if image.isNull() or not image.save(str(target)):
            raise RuntimeError(f"could not save an image to {target}")
        payload.update(ok=True, width=image.width(), height=image.height(),
                       windowWidth=window.width(), windowHeight=window.height(), page=bridge.property("page"))
    except Exception as error:
        payload["error"] = f"{type(error).__name__}: {error}"
    emit(payload, args.report)
    return 0 if payload["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    helper = args.smoke_test or bool(args.screenshot)
    scratch = None
    if helper and not os.environ.get("METRICROOT_HOME"):
        # Helper runs must never read or change the user's own comparisons and settings.
        scratch = tempfile.TemporaryDirectory(prefix="metricroot-helper-", ignore_cleanup_errors=True)
        os.environ["METRICROOT_HOME"] = scratch.name

    QGuiApplication.setOrganizationName(APP_NAME)
    QGuiApplication.setOrganizationDomain("metricroot.app")
    QGuiApplication.setApplicationName(APP_NAME)
    QGuiApplication.setApplicationDisplayName(APP_NAME)
    QGuiApplication.setApplicationVersion(__version__)
    QGuiApplication.setDesktopFileName("com.metricroot.app")
    # The QML draws its own controls; the native style would override them.
    QQuickStyle.setStyle("Basic")

    qt_app = QGuiApplication(sys.argv[:1])
    # macOS lets Tab reach only text fields and lists by default. Here every
    # control and every bar in the charts must be reachable without a mouse.
    QGuiApplication.styleHints().setTabFocusBehavior(Qt.TabFocusBehavior.TabFocusAllControls)
    file_filter = FileOpenFilter()
    qt_app.installEventFilter(file_filter)

    root = package_dir()
    if not (sys.platform == "darwin" and getattr(sys, "frozen", False)):
        # A macOS bundle takes its Dock icon from Info.plist; do not override it.
        for name in ("Metricroot.png", "Metricroot.ico", "Metricroot.icns"):
            icon = root / "assets" / "icon" / name
            if icon.is_file():
                qt_app.setWindowIcon(QIcon(str(icon)))
                break

    if args.theme:
        scheme = Qt.ColorScheme.Dark if args.theme == "dark" else Qt.ColorScheme.Light
        qt_app.styleHints().setColorScheme(scheme)

    main_qml = root / "qml" / "Main.qml"
    if not main_qml.is_file():
        return fail(f"The interface file is missing: qml/Main.qml (looked in {root})", not helper)

    try:
        from metricroot.bridge import create_app_object

        bridge = create_app_object()
    except Exception as error:
        import traceback

        if sys.stderr is not None:
            traceback.print_exc()
        return fail(f"The application core failed to load: {type(error).__name__}: {error}", not helper)

    errors: list[str] = []
    if helper and hasattr(bridge, "notice"):
        bridge.notice.connect(lambda kind, title, detail, _path: errors.append(f"{title}: {detail}")
                              if kind == "error" else None)

    engine = QQmlApplicationEngine()
    qml_warnings: list[str] = []
    engine.warnings.connect(lambda items: qml_warnings.extend(item.toString() for item in items))
    engine.rootContext().setContextProperty("app", bridge)
    engine.load(QUrl.fromLocalFile(str(main_qml)))

    if not engine.rootObjects():
        detail = "\n".join(qml_warnings) or "Qt gave no further detail."
        del engine
        return fail(f"The interface could not be loaded.\n{detail}", not helper)
    window = engine.rootObjects()[0]

    try:
        if helper:
            if not hasattr(window, "grabWindow"):
                return fail("Main.qml must have a window as its root item.", False)
            if args.smoke_test:
                return run_smoke_test(bridge, args, errors, qml_warnings)
            return run_screenshot(bridge, window, args, errors)

        file_filter.handler = lambda files: open_files(bridge, files)
        file_filter.pending.extend(args.files)
        QTimer.singleShot(0, file_filter.flush)
        return qt_app.exec()
    finally:
        shutdown = getattr(bridge, "shutdown", None)
        if callable(shutdown):
            shutdown()
        # Destroy the QML tree before the object it binds to.
        del engine
        if scratch is not None:
            scratch.cleanup()


if __name__ == "__main__":
    sys.exit(main())
