#!/bin/bash
# One command from a clean checkout to a signed, tested Metricroot.app and .dmg.
#
#   app/packaging/build_macos.sh
#
# Everything is built on the internal disk; only the .dmg and SHA256SUMS are
# copied back to <repo>/dist. See docs/packaging.md for the environment knobs.
set -euo pipefail
export COPYFILE_DISABLE=1   # no ._ files in copies

[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || { echo "this script builds on macOS arm64 only" >&2; exit 1; }

PACKAGING="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$(dirname "$PACKAGING")"
REPO="$(dirname "$APP_DIR")"
BUILD="${METRICROOT_BUILD:-$HOME/Library/Caches/metricroot-build}"
WORK="${BUILD:?}/work"
DIST="${BUILD:?}/dist"
OUT="${METRICROOT_OUT:-$REPO/dist}"
VENV="${METRICROOT_VENV:-$BUILD/venv}"
SRC_IN="${METRICROOT_SRC:-$APP_DIR/src}"
IDENTITY="${MACOS_SIGN_IDENTITY:-}"
export PYTHONPYCACHEPREFIX="$BUILD/pycache"
export PYINSTALLER_CONFIG_DIR="$BUILD/pyinstaller-config"

step() { printf '\n== %s\n' "$*"; }

step "Python environment"
if [[ ! -x "$VENV/bin/python" ]]; then
    "${PYTHON:-python3}" -m venv "$VENV"
fi
PY="$VENV/bin/python"
if ! "$PY" - "$PACKAGING/requirements-build.txt" <<'PY'
import re, sys
from importlib.metadata import PackageNotFoundError, version
for line in open(sys.argv[1]):
    m = re.match(r"([A-Za-z0-9_.-]+)(==([\w.]+))?", line.strip())
    if not m:
        continue
    try:
        have = version(m[1])
    except PackageNotFoundError:
        sys.exit(1)
    if m[3] and have != m[3]:
        sys.exit(1)
PY
then
    "$PY" -m pip install -r "$PACKAGING/requirements-build.txt"
fi

step "Copy sources to the internal disk"
rm -rf "${WORK:?}" "${DIST:?}/Metricroot" "${DIST:?}/Metricroot.app"
mkdir -p "$WORK/src" "$WORK/packaging" "$DIST" "$OUT"
rsync -rt --exclude '._*' --exclude '.DS_Store' --exclude '__pycache__' --exclude '*.egg-info' "$SRC_IN/metricroot" "$WORK/src/"
rsync -rt --exclude '._*' --exclude '.DS_Store' --exclude '__pycache__' "$PACKAGING/" "$WORK/packaging/"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$WORK/src/metricroot/__init__.py")"
[[ -n "$VERSION" ]] || { echo "no __version__ in metricroot/__init__.py" >&2; exit 1; }
for required in __main__.py qml/Main.qml bridge; do
    [[ -e "$WORK/src/metricroot/$required" ]] || { echo "missing metricroot/$required" >&2; exit 1; }
done

step "DuckDB excel extension"
export METRICROOT_EXCEL_EXT=""
EXT_FILE=""
REL=""
if [[ "${METRICROOT_BUNDLE_EXCEL:-0}" == 1 ]]; then
    EXT_FILE="$("$PY" -I "$WORK/packaging/fetch_excel_extension.py" "$BUILD/ext")"
    # Stage only the version that matches this DuckDB: <version>/<platform>/<file>.
    REL="$(echo "$EXT_FILE" | awk -F/ '{print $(NF-2) "/" $(NF-1) "/" $NF}')"
    mkdir -p "$WORK/ext/$(dirname "$REL")"
    cp "$EXT_FILE" "$WORK/ext/$REL"
    export METRICROOT_EXCEL_EXT="$WORK/ext"
    echo "verified $REL"
else
    echo "skipped (METRICROOT_BUNDLE_EXCEL=0)"
fi

step "PyInstaller $VERSION"
(cd "$WORK" && METRICROOT_SRC="$WORK/src" "$PY" -m PyInstaller --noconfirm --clean --log-level WARN \
    --distpath "$DIST" --workpath "$WORK/pyi" "$WORK/packaging/metricroot.spec" 2>&1 | tee "$WORK/pyinstaller.log")
APP="$DIST/Metricroot.app"
[[ -x "$APP/Contents/MacOS/Metricroot" ]] || { echo "no app was produced" >&2; exit 1; }
[[ -f "$APP/Contents/Resources/metricroot/qml/Main.qml" ]] || { echo "Main.qml is not in the bundle" >&2; exit 1; }
if [[ -n "$EXT_FILE" ]]; then
    cmp "$EXT_FILE" "$APP/Contents/Resources/metricroot/assets/duckdb/$REL" \
        || { echo "the bundled extension differs from the fetched one" >&2; exit 1; }
fi

step "Sign"
if [[ -n "$IDENTITY" ]]; then
    # PyInstaller signed the nested binaries with this identity; seal the bundle.
    codesign --force --options runtime --timestamp --entitlements "$PACKAGING/entitlements.plist" \
        --sign "$IDENTITY" "$APP"
else
    codesign --force --deep --sign - "$APP"
fi
codesign --verify --deep --strict --verbose=2 "$APP"
plutil -lint "$APP/Contents/Info.plist"

step "Smoke test from the bundle, network denied"
SMOKE_HOME="$(mktemp -d "${TMPDIR:-/tmp}/metricroot-smoke.XXXXXX")"
PROFILE='(version 1)(allow default)(deny network*)'
# Prove the sandbox really blocks the network before trusting the result.
if sandbox-exec -p "$PROFILE" /usr/bin/nc -z -G 3 1.1.1.1 443 2>/dev/null; then
    echo "the sandbox did not block the network" >&2; exit 1
fi
START="$("$PY" -c 'import time; print(time.time())')"
if ! METRICROOT_HOME="$SMOKE_HOME" sandbox-exec -p "$PROFILE" "$APP/Contents/MacOS/Metricroot" --smoke-test; then
    echo "smoke test failed" >&2; exit 1
fi
"$PY" -c "import time; print(f'launch, sample, 0.5 s settle and exit: {time.time() - $START:.2f} s')"
rm -rf "${SMOKE_HOME:?}"
codesign --verify --deep --strict "$APP"   # running it must not have altered it

notarize() {  # $1: file to submit
    if [[ -n "${NOTARY_PROFILE:-}" ]]; then
        xcrun notarytool submit "$1" --keychain-profile "$NOTARY_PROFILE" --wait | tee "$WORK/notary.log"
    else
        xcrun notarytool submit "$1" --apple-id "$NOTARY_APPLE_ID" --team-id "$NOTARY_TEAM_ID" \
            --password "$NOTARY_PASSWORD" --wait | tee "$WORK/notary.log"
    fi
    grep -q 'status: Accepted' "$WORK/notary.log" || { echo "notarisation was not accepted" >&2; exit 1; }
}
NOTARISE=0
if [[ -n "$IDENTITY" && ( -n "${NOTARY_PROFILE:-}" || -n "${NOTARY_APPLE_ID:-}" ) ]]; then NOTARISE=1; fi
if [[ $NOTARISE == 1 ]]; then
    step "Notarise the app"
    ditto -c -k --keepParent "$APP" "$WORK/Metricroot.zip"
    notarize "$WORK/Metricroot.zip"
    xcrun stapler staple "$APP"
fi

step "Disk image"
DMG_NAME="Metricroot-$VERSION-macos-arm64.dmg"
mkdir -p "$WORK/dmg"
ditto "$APP" "$WORK/dmg/Metricroot.app"
ln -s /Applications "$WORK/dmg/Applications"
rm -f "${DIST:?}/${DMG_NAME:?}"
hdiutil create -quiet -volname "Metricroot" -srcfolder "$WORK/dmg" -fs HFS+ -format ULMO "$DIST/$DMG_NAME"
if [[ -n "$IDENTITY" ]]; then
    codesign --force --timestamp --sign "$IDENTITY" "$DIST/$DMG_NAME"
    if [[ $NOTARISE == 1 ]]; then
        notarize "$DIST/$DMG_NAME"
        xcrun stapler staple "$DIST/$DMG_NAME"
    fi
fi
hdiutil verify -quiet "$DIST/$DMG_NAME"
(cd "$DIST" && shasum -a 256 "$DMG_NAME" > SHA256SUMS)
cp "$DIST/$DMG_NAME" "$DIST/SHA256SUMS" "$OUT/"

step "Done"
du -sh "$APP" | awk '{print "app:  " $1}'
echo "      $APP"
stat -f '%z' "$DIST/$DMG_NAME" | awk '{printf "dmg:  %.1f MB\n", $1/1000000}'
cat "$DIST/SHA256SUMS"
echo "copied to $OUT"
[[ -n "$IDENTITY" ]] || echo "signature: ad-hoc (not notarised)"
