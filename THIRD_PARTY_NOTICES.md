# Third-party notices

Metricroot's own code is MIT licensed (see [LICENSE](LICENSE)). The built app also contains the software and fonts below, each under its own licence. Versions are those in the build environment.

| Component | Version | Licence | Source |
|---|---|---|---|
| Qt, as shipped with PySide6-Essentials | 6.12.1 | LGPL-3.0-only (also offered under GPL-2.0-only or GPL-3.0-only) | https://code.qt.io |
| PySide6 and Shiboken6 (Qt for Python) | 6.12.1 | LGPL-3.0-only (also offered under GPL-2.0-only or GPL-3.0-only) | https://code.qt.io/cgit/pyside/pyside-setup.git/ |
| DuckDB (Python package) | 2.0.1 | MIT | https://github.com/duckdb/duckdb-python |
| openpyxl | 3.1.5 | MIT | https://foss.heptapod.net/openpyxl/openpyxl |
| et_xmlfile | 2.0.0 | MIT. Parts under the Python licence | https://foss.heptapod.net/openpyxl/et_xmlfile |
| CPython | 3.14 | Python Software Foundation License | https://www.python.org |
| OpenSSL, as shipped with Python | 3 | Apache-2.0 | https://www.openssl.org |
| Zstandard, as shipped with Python | 1 | BSD-3-Clause (also offered under GPL-2.0) | https://github.com/facebook/zstd |
| PyInstaller bootloader | 6.22.3 | GPL-2.0-or-later with an exception that allows distributing programs built with it under other terms | https://pyinstaller.org |
| Archivo font | | SIL Open Font License 1.1 | https://github.com/Omnibus-Type/Archivo |

The OpenSSL and Zstandard rows are the libraries found in the macOS build. Qt, Python and DuckDB include further third-party code. Their projects list it in their own documentation.

## Qt and PySide6 under the LGPL

Metricroot uses Qt and PySide6 unmodified and links to them dynamically. They are separate library files inside the app, not merged into Metricroot's code. You may replace them with your own builds of a compatible version, and you may reverse engineer the app as far as needed to debug such changes.

The licence texts: [LGPL-3.0](https://www.gnu.org/licenses/lgpl-3.0.html) and [GPL-3.0](https://www.gnu.org/licenses/gpl-3.0.html). Qt's source code is available at https://download.qt.io and https://code.qt.io.

### Replacing the libraries on macOS

The libraries are here:

```text
Metricroot.app/Contents/Frameworks/PySide6/Qt/lib/<Name>.framework
Metricroot.app/Contents/Frameworks/PySide6/*.abi3.so and *.dylib
Metricroot.app/Contents/Frameworks/shiboken6/
Metricroot.app/Contents/Frameworks/PySide6/Qt/plugins and qml
```

1. Quit Metricroot and keep a copy of the app.
2. Replace the files with builds of the same Qt 6 release line for arm64.
3. Sign the app again for your own computer:

```bash
codesign --force --deep --sign - Metricroot.app
```

These steps have not been tested. A build signed with a Developer ID and the hardened runtime needs the same new signature after any change.

### Replacing the libraries on Windows

In the unzipped folder, the Qt and PySide6 `.dll` and `.pyd` files are expected under `_internal\PySide6` and `_internal\shiboken6`. Replace them with compatible builds. No Windows build has been produced, so this is untested.

You can also run Metricroot from source against any compatible PySide6.

## Licence texts

The full texts are in [app/licenses](app/licenses). The app carries this notice and the same texts: choose **Help, Licences**.
