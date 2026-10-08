# Packaging Metricroot

| Platform | Output | Status |
|---|---|---|
| macOS 14.4+, Apple silicon | `Metricroot.app` inside `Metricroot-<version>-macos-arm64.dmg` | Built on macOS 15.6.1. The bundled app passes its smoke test with the sample |
| Windows x64 | portable `.zip` and Inno Setup `-setup.exe` | **Not produced.** The 349 tests pass on a GitHub Windows runner, but the packaging scripts have never run and the app window has never been opened on Windows |

Intel Macs are not supported: the build is arm64 only.

The version number lives in one place, `app/src/metricroot/__init__.py`.

## macOS

Needs an Apple silicon Mac, Python 3.14 (python.org installer or equivalent) and
the Xcode command line tools (`xcode-select --install`). From the repository:

```bash
app/packaging/build_macos.sh
```

The script:

1. creates the virtual environment if it is missing and installs
   `app/packaging/requirements-build.txt`;
2. copies the sources to the internal disk (ExFAT volumes have no symlinks and
   collect `._*` files, so nothing is built there);
3. skips DuckDB's `excel` extension, unless `METRICROOT_BUNDLE_EXCEL=1`, in which
   case it fetches it if needed and checks that it loads;
4. runs PyInstaller with `metricroot.spec`;
5. signs the app and verifies it with `codesign --verify --deep --strict`;
6. runs the smoke test from inside the bundle with the network denied
   (`sandbox-exec`) and a temporary `METRICROOT_HOME`;
7. writes the `.dmg` (with an Applications link) and `SHA256SUMS` to `dist/`.

Only step 1, and step 3 when the extension is asked for, can use the network, and
only when something is missing.

| Variable | Meaning | Default |
|---|---|---|
| `METRICROOT_BUILD` | work folder, must be on an APFS volume | `~/Library/Caches/metricroot-build` |
| `METRICROOT_VENV` | Python environment | `$METRICROOT_BUILD/venv` |
| `METRICROOT_OUT` | where the `.dmg` and `SHA256SUMS` go | `<repo>/dist` |
| `METRICROOT_SRC` | folder containing the `metricroot` package | `app/src` |
| `METRICROOT_BUNDLE_EXCEL` | `1` puts the DuckDB excel extension in the bundle | `0` |
| `MACOS_SIGN_IDENTITY` | Developer ID identity (see below) | ad-hoc |
| `NOTARY_PROFILE` | `notarytool` keychain profile | not notarised |
| `PYTHON` | interpreter used to create the environment | `python3` |

The finished app stays in `$METRICROOT_BUILD/dist/Metricroot.app`.

### Opening an ad-hoc signed build

An ad-hoc signature shows that the files have not changed since the build. It
does not identify a developer, and Gatekeeper rejects it (`spctl -a` prints
`rejected`). A copy built on your own Mac has no quarantine flag and opens
normally. A **downloaded** copy is blocked the first time. On macOS 15 and later:

1. Open the `.dmg` and drag Metricroot to Applications.
2. Open Metricroot. macOS says it could not verify the app. Choose **Done**.
3. Open **System Settings → Privacy & Security**, scroll to **Security** and
   click **Open Anyway** next to Metricroot.
4. Confirm with your password or Touch ID. Later launches open normally.

On macOS 14, Control-click the app, choose **Open**, then **Open** again. That
shortcut no longer works on macOS 15.

A terminal alternative, for people who have checked the download against
`SHA256SUMS` (`shasum -a 256 -c SHA256SUMS`):

```bash
xattr -dr com.apple.quarantine /Applications/Metricroot.app
```

This download-and-open sequence has not been rehearsed with a quarantined copy of
the app; the steps are Apple's documented behaviour.

### Signing and notarising with a Developer ID

Needs a paid Apple Developer account with a "Developer ID Application"
certificate in the keychain. **This path has not been run.**

```bash
security find-identity -v -p codesigning        # copy the identity name

# once: store notary credentials in the keychain (asks for an app-specific password)
xcrun notarytool store-credentials metricroot-notary --apple-id <apple-id> --team-id <team-id>

MACOS_SIGN_IDENTITY="Developer ID Application: <name> (<team-id>)" \
NOTARY_PROFILE=metricroot-notary \
app/packaging/build_macos.sh
```

Instead of `NOTARY_PROFILE`, `NOTARY_APPLE_ID`, `NOTARY_TEAM_ID` and
`NOTARY_PASSWORD` can be set. The script signs with the hardened runtime,
notarises and staples the app, then signs, notarises and staples the `.dmg`.
Check the result with `spctl -a -vvv -t exec <app>` and
`xcrun stapler validate <dmg>`.

If you build with `METRICROOT_BUNDLE_EXCEL=1`, notarisation may fail:
`excel.duckdb_extension` is a native library that carries DuckDB's own signature,
not an Apple Developer ID one, and `codesign` cannot re-sign it without damaging
it. `xcrun notarytool log <id>` names the file. The default build leaves it out.

## The DuckDB excel extension

It is not bundled by default. `METRICROOT_BUNDLE_EXCEL` is `0` in both build
scripts because the app reads `.xlsx` with openpyxl (see
[how it works](architecture.md)). The app does not use the extension.

The option remains for experiments. With `METRICROOT_BUNDLE_EXCEL=1` the file is
a build input, never downloaded by the app, and is placed at

```
metricroot/assets/duckdb/<duckdb version>/<platform>/excel.duckdb_extension
```

The smoke test then checks that it loads. To fetch it by hand:

```bash
python app/packaging/fetch_excel_extension.py <cache folder>
```

### First launch

The first launch after installing takes a few seconds while macOS checks the app: 3 to 5 s when measured, and 33 s once on a busy machine. Later launches took 1 to 1.5 s.

## Windows

**Not produced or tested: there was no Windows machine.** Treat the first run,
locally or in CI, as part of development.

Needs Windows 10 (1809) or later, x64, Python 3.14, and optionally
[Inno Setup 6](https://jrsoftware.org/isinfo.php).

```powershell
powershell -ExecutionPolicy Bypass -File app\packaging\build_windows.ps1
```

It builds in `%LOCALAPPDATA%\metricroot-build`, runs the smoke test from the
bundle, and writes to `dist\`:

- `Metricroot-<version>-windows-x64.zip`: unzip anywhere and run `Metricroot.exe`;
- `Metricroot-<version>-windows-x64-setup.exe`, only if Inno Setup is installed;
- `SHA256SUMS-windows`.

The smoke test there does not block the network.

Nothing is signed. SmartScreen shows "Windows protected your PC"; the user picks
**More info → Run anyway**. To sign, run `signtool sign /fd SHA256 /tr
<timestamp-url> /td SHA256 ...` on `Metricroot.exe` before packaging and on the
setup file after.

## Continuous integration

`.github/workflows/build.yml` runs the tests on macOS (arm64) and Windows for
pushes to `main` and pull requests. Both have passed. A manual run (Actions, build,
Run workflow) also builds the Mac and Windows packages and uploads them as workflow
artefacts. The packaging jobs have never run. It does not create a GitHub release,
and it signs nothing. The published Alpha 1 disk image was built on a Mac with
`app/packaging/build_macos.sh`, not by this workflow.

## Developer flags

These work both as `python -m metricroot` and on the packaged executable
(`Metricroot.app/Contents/MacOS/Metricroot`).

```bash
Metricroot earlier.csv later.csv                  # new comparison of the two files
Metricroot --smoke-test                           # one JSON line, exit 0 or 1
Metricroot --screenshot shot.png --size 1440x900 --theme dark --page result
Metricroot --screenshot shot.png --page result earlier.csv later.csv
```

`--delay MS` sets the settle time before the picture (1200 ms), `--timeout S` the
longest wait, and `--report PATH` also writes the JSON line to a file.

Screenshot and smoke-test runs use a temporary `METRICROOT_HOME` unless one is
set, so they never touch real comparisons or settings. The image has the
display's pixel density (1200×800 gives 2400×1600 on a Retina screen). A size
larger than the screen may be clamped; the JSON line reports the size used.
`--page welcome` fails unless the app is already on that page.

## How the bundle is trimmed

`app/packaging/qt_trim.py` keeps an allow-list of QML modules plus anything the
app's `.qml` files import, a few Qt plugins, and only the Qt libraries those link
to. Translations are dropped. QtWebEngine is not in `PySide6-Essentials` at all.
If a QML module is reported missing in a packaged build, add its folder to
`BASE_MODULES`. A module imported only from JavaScript strings, or only by
another module, is not detected.

## Minimum macOS version

`LSMinimumSystemVersion` is 14.4, the highest deployment target of the bundled Qt
libraries. Two oddities: the PySide6 wheel is tagged `macosx_14_0`, and its
Python binding modules declare 26.0 although they load and run on 15.6.1. The
app has only been run on 15.6.1, so 14.4 is unverified.
