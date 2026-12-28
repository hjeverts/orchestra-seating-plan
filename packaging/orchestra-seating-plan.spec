# SPDX-FileCopyrightText: 2026 Hans Everts
# SPDX-License-Identifier: GPL-3.0-or-later
# Recipe for PyInstaller; see packaging/build.py.

import re
import shutil
import subprocess
import sys
import sysconfig
from importlib.metadata import version
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, copy_metadata

from orchestra_seating import i18n

NAME = "OrchestraSeatingPlan"
VERSION = version("orchestra-seating-plan")
ICON = str(Path(SPECPATH).parent / "src/orchestra_seating/assets/icon.png")
languages = [language.code for language in i18n.languages()]


def python_licence():
    """The licence of the Python that goes into the program."""
    folders = (sysconfig.get_path("stdlib"), sys.base_prefix)
    files = [Path(folder, name) for folder in folders for name in ("LICENSE.txt", "LICENSE")]
    found = next((file for file in files if file.is_file()), None)
    if not found:
        raise SystemExit("The licence of Python was not found.")
    return [("licenses/Python.txt", str(found), "DATA")]


def system_licences(binaries):
    """The licences of the libraries taken from the system; only Debian and Ubuntu can tell these.

    The releases are built on Ubuntu. LICENSES/ has the licences of everything else.
    """
    if not shutil.which("dpkg-query"):
        return []
    patterns = sorted({f"*/{Path(b[0]).name}" for b in binaries})
    # Fails if a library is not from a package, such as those of Qt; the others are still listed.
    owners = subprocess.run(["dpkg-query", "--search", *patterns], capture_output=True, text=True).stdout
    packages = sorted(set(re.findall(r"^([a-z0-9][a-z0-9.+-]+)(?::\w+)?: /", owners, re.MULTILINE)))
    texts = {f"system/{package}.txt": Path("/usr/share/doc", package, "copyright") for package in packages}
    for file in list(texts.values()):
        # These refer to the full text of well-known licences elsewhere on the system.
        for name in re.findall(r"/usr/share/common-licenses/([\w.-]*\w)", file.read_text("utf-8", "replace")):
            texts[f"common/{name}.txt"] = Path("/usr/share/common-licenses", name)
    return [(f"licenses/{name}", str(file), "DATA") for name, file in texts.items() if file.is_file()]


a = Analysis(
    ["start.py"],
    # The metadata holds the version, and the licences of the app and the software in it.
    datas=collect_data_files("orchestra_seating") + copy_metadata("orchestra-seating-plan"),
    hookspath=["hooks"],
    # Qt does the only thing the app needs the network for, so Python can do without these.
    excludes=["ssl", "_ssl", "_hashlib", "socketserver", "tkinter", "sqlite3"],
)

# Of Qt's own texts only the basic ones, in the languages of the app.
qt_texts = {f"qtbase_{language.replace('-', '_')}.qm" for language in languages}
a.datas = [d for d in a.datas if not d[0].endswith(".qm") or Path(d[0]).name in qt_texts]
# A stand-in for graphics drivers on Windows (20 MB) that only 3D programs need.
a.binaries = [b for b in a.binaries if Path(b[0]).name.lower() not in ("opengl32sw.dll", "d3dcompiler_47.dll")]
# Tells what kind of connection there is; the app just tries.
a.binaries = [b for b in a.binaries if "networkinformation" not in Path(b[0]).parts]
if sys.platform == "linux":
    # Fontconfig reads the settings of the system, which an older version does not understand. So use
    # the one of the system, with the libraries that it and FreeType need.
    from_system = ("fontconfig", "freetype", "expat", "png16", "brotlidec", "brotlicommon", "z")
    # OpenSSL gets its security updates from the system too.
    from_system += ("ssl", "crypto")
    from_system = tuple(f"lib{name}.so" for name in from_system)
    a.binaries = [b for b in a.binaries if not Path(b[0]).name.startswith(from_system)]
a.datas += python_licence() + system_licences(a.binaries)

pyz = PYZ(a.pure)
if sys.platform == "darwin":
    # On macOS an ordinary app; a single file would start slowly there.
    exe = EXE(pyz, a.scripts, exclude_binaries=True, name=NAME, console=False, icon=ICON)
    app = BUNDLE(
        COLLECT(exe, a.binaries, a.datas, name=NAME),
        name="Orchestra Seating Plan.app",
        icon=ICON,
        bundle_identifier="io.github.hjeverts.orchestra-seating-plan",
        version=VERSION,
        info_plist={
            "CFBundleDisplayName": "Orchestra Seating Plan",
            "CFBundleLocalizations": languages,
            "LSMinimumSystemVersion": "14.0",
            "NSHumanReadableCopyright": "Copyright © 2026 Hans Everts. GPL-3.0-or-later.",
        },
    )
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, name=NAME, console=False, icon=ICON)
