# Third-party software

Orchestra Seating Plan itself is licensed under the GNU General Public License, version 3 or
later (see [LICENSE](LICENSE)). It uses the software below, which keeps its own licence.

| Software | Licence |
|----------|---------|
| [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) (Riverbank Computing) | GPL-3.0-only, see [LICENSE](LICENSE) |
| [PyQt6-sip](https://github.com/Python-SIP/sip) (Riverbank Computing) | BSD-2-Clause, see [LICENSES/PyQt6-sip.txt](LICENSES/PyQt6-sip.txt) |
| [Qt 6](https://www.qt.io/) (The Qt Company and contributors) | LGPL-3.0, see [LICENSES/LGPL-3.0.txt](LICENSES/LGPL-3.0.txt) |
| [Inter](https://rsms.me/inter/) font (The Inter Project Authors) | OFL-1.1, see [LICENSES/OFL-1.1-Inter.txt](LICENSES/OFL-1.1-Inter.txt) |
| [Lucide](https://lucide.dev/) icons (Lucide Icons and Contributors); some icons in the toolbar are our own | ISC, and MIT for the icons from Feather, see [LICENSES/Lucide.txt](LICENSES/Lucide.txt) |

## Also in the downloads

These are only in the programs on the releases page, not in this source code. The full licences
are in the program itself too.

| Software | In | Licence |
|----------|----|---------|
| [Python](https://www.python.org/) | all | PSF-2.0 |
| bzip2, Expat, libffi, mpdecimal, XZ Utils, zlib and Zstandard, used by Python | all | bzip2, MIT, MIT, BSD-2-Clause, 0BSD, Zlib and BSD-3-Clause, see [LICENSES/Python-libraries.txt](LICENSES/Python-libraries.txt) |
| [PyInstaller](https://pyinstaller.org/) start-up code | all | GPL-2.0-or-later with an exception for the packaged program |
| [ICU](https://icu.unicode.org/), used by Qt | Linux | Unicode licence, see [LICENSES/ICU.txt](LICENSES/ICU.txt) |
| [OpenSSL](https://www.openssl.org/) 3 | Windows | Apache-2.0, see [LICENSES/OpenSSL.txt](LICENSES/OpenSSL.txt) |
| Microsoft Visual C++ and Universal C runtime | Windows | Microsoft's terms for redistribution; not open source |
| Libraries of Ubuntu 22.04, see below | Linux | see below |

Qt contains code of others as well; Qt lists it on
[Licenses Used in Qt](https://doc.qt.io/qt-6/licenses-used-in-qt.html).

The Microsoft runtime is what every program made with Visual C++ needs, Python and Qt for Windows
included. It is the only part that is not open source.

### Libraries of Ubuntu in the Linux download

| Libraries | Licence |
|-----------|---------|
| GLib (glib, gio, gmodule, gobject, gthread), libblkid, libmount, libsystemd, libgcrypt, libgpg-error | LGPL-2.1-or-later |
| libkeyutils | LGPL-2.0-or-later |
| libgcc, libstdc++ | GPL-3.0-or-later with the GCC Runtime Library Exception |
| D-Bus | AFL-2.1 or GPL-2.0-or-later |
| libcap | BSD-3-Clause or GPL-2.0 |
| X11 and XCB libraries, libxkbcommon, Kerberos (krb5, gssapi, k5crypto, com_err), libffi | MIT and similar |
| PCRE, PCRE2, libuuid, libbsd, libmd, LZ4, Zstandard | BSD |
| liblzma, libselinux | public domain |

The build adds the exact licence text of each of these packages to the program. Their source code
is on [packages.ubuntu.com](https://packages.ubuntu.com/jammy/).

## Source code and versions

The source code of PyQt6 is on [PyPI](https://pypi.org/project/PyQt6/#files), that of Qt on
[download.qt.io](https://download.qt.io/official_releases/qt/).

PyQt6 is available under version 3 of the GPL only. The source code of this project may be
used under version 3 or any later version, but the app together with PyQt6 is distributed
under version 3.

Version 1.x was a .NET app that used other software.
