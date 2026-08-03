# Contributing to Metricroot

Thanks for taking an interest. Metricroot is in Alpha 1, so bug reports with a small reproducing file are the most useful thing you can send.

## Before you open an issue

- Search the existing issues.
- **Do not attach real data.** If a file shows the problem, make a small made-up version of it. Remove names, amounts and ids.
- Say which version you ran (the Appearance panel at the bottom of the sidebar shows it), your macOS version, and the file format.

## Set up

You need Python 3.12 or later (3.14 is what the builds use).

```bash
python3 -m venv ~/metricroot-venv
~/metricroot-venv/bin/python -m pip install -r app/packaging/requirements-build.txt
cd app
~/metricroot-venv/bin/python -m pytest          # all tests
cd src && ~/metricroot-venv/bin/python -m metricroot   # run the app
```

Keep the virtual environment and build output off ExFAT drives. They do not support the links Python and PyInstaller need.

## What a good change looks like

- **Say what changed and why.** Link the issue if there is one.
- **Add a test** for engine behaviour. Reading rules, classification and the reconciliation identity are the heart of the project. Tests that use files should write small made-up files into `tmp_path`.
- **Keep the wording honest.** Metricroot says records *account for* a change. It never claims a business cause, and it never shows a confident explanation from data that failed its checks.
- **Keep the engine free of Qt**, and the interface free of data logic. [How it works](docs/architecture.md) shows where each belongs.
- **Keep it local.** No network calls, accounts or telemetry.
- **Match the interface.** Colours, spacing and type come from `qml/Theme.qml` and the shared components. Check light and dark mode, reduced motion, and that every control works from the keyboard.
- **Update the docs** the change touches, and `CHANGELOG.md`.

## Pull requests

1. Fork, branch from `main`, make your change.
2. Run the whole test suite. Say in the pull request what you ran.
3. If the change affects the interface, add a screenshot in light and dark.
4. Keep each pull request to one change.

## Packaging

`app/packaging/build_macos.sh` builds the app and disk image. `build_windows.ps1` has never been run on Windows. A fix that makes it work is very welcome, but please say exactly what you ran it on.

## Conduct

Be kind, assume good faith, and keep discussion about the work.
