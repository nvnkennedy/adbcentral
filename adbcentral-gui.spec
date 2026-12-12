# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import re

from PyInstaller.utils.hooks import collect_submodules, collect_all
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)

# PyInstaller executes a spec with ``SPECPATH`` rather than ``__file__``.
ROOT = Path(SPECPATH)
_version_text = (ROOT / 'adbcentral' / '__init__.py').read_text(encoding='utf-8')
_version_match = re.search(r'__version__\s*=\s*"([^"]+)"', _version_text)
if _version_match is None:
    raise RuntimeError('Could not read the ADB Central version for the version resource.')
APP_VERSION = _version_match.group(1)
# One folder (dist/ADBCentral/: ADBCentral.exe and _internal/), never one file:
# a one-file exe unpacks itself (Python, Qt) to the temporary folder and loads
# it from there on every start, which antivirus programs treat as a threat.
# scripts/build_exe.py zips the folder for the wheel and the GitHub release.
EXE_NAME = 'ADBCentral'

# The exe's version information: Task Manager names the process after its
# FileDescription, and showed the file name without one.
_numbers = tuple((
    [int(re.match(r'\d*', part).group() or 0) for part in APP_VERSION.split('.')[:4]] + [0, 0, 0, 0])[:4])
VERSION_INFO = VSVersionInfo(
    ffi=FixedFileInfo(filevers=_numbers, prodvers=_numbers, mask=0x3F, flags=0x0, OS=0x40004,
                      fileType=0x1, subtype=0x0, date=(0, 0)),
    kids=[
        StringFileInfo([StringTable('040904B0', [
            StringStruct('CompanyName', 'Naveen Daniel Kennedy'),
            StringStruct('FileDescription', 'ADB Central'),
            StringStruct('FileVersion', APP_VERSION),
            StringStruct('InternalName', 'ADB Central'),
            StringStruct('LegalCopyright', 'Copyright (c) 2026 Naveen Daniel Kennedy. GNU GPL v3.'),
            StringStruct('OriginalFilename', f'{EXE_NAME}.exe'),
            StringStruct('ProductName', 'ADB Central'),
            StringStruct('ProductVersion', APP_VERSION),
        ])]),
        VarFileInfo([VarStruct('Translation', [0x0409, 0x04B0])]),
    ],
)

hiddenimports = ['winrm', 'requests_ntlm', 'spnego']   # WinRM remote-deploy (NTLM)
hiddenimports += ['keyring.backends', 'keyring.backends.Windows']  # OS vault (password)
# (not keyring.testing: it imports pytest, which brought pytest, pygments,
# Pillow and setuptools into the exe)
hiddenimports += collect_submodules('keyring', filter=lambda name: not name.startswith('keyring.testing'))
hiddenimports += collect_submodules('adbcentral')
hiddenimports += ['PySide6.QtSvg']   # gui/icons.py renders its vector icons lazily
datas = [('adbcentral/assets/icon.ico', 'adbcentral/assets'),
         ('adbcentral/assets/icon.png', 'adbcentral/assets'),
         ('adbcentral/assets/icon-light.ico', 'adbcentral/assets'),   # the light taskbar's
         ('adbcentral/assets/icon-light.png', 'adbcentral/assets'),
         # what the app contains, and the licence texts it has to carry
         ('adbcentral/licenses/*', 'adbcentral/licenses')]
binaries = []
# Bundle the ENTIRE pywinrm/NTLM stack (submodules + binaries + data). NTLM is a
# lazy import inside pywinrm, so collect_all is needed or the frozen exe fails at
# run time with 'No module named requests_ntlm/spnego/...'.
for _pkg in ('winrm', 'requests', 'requests_ntlm', 'spnego', 'xmltodict',
             'cryptography', 'ntlm_auth'):
    try:
        _d, _b, _h = collect_all(_pkg)
        datas += _d; binaries += _b; hiddenimports += _h
    except Exception:
        pass

a = Analysis(
    ['scripts\\gui_entry.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # Never used by the app (see _UNUSED below): test and packaging tools, the
    # image library, Qt's network module.
    excludes=['pytest', '_pytest', 'pluggy', 'iniconfig', 'pygments', 'PIL',
              'setuptools', 'pkg_resources', 'distutils', '_distutils_hack',
              'keyring.testing', 'PySide6.QtNetwork'],
    noarchive=False,
    optimize=0,
)


def _unused(name):
    """Files of Qt the app never loads: the software OpenGL renderer (for
    OpenGL widgets; ADB Central has none, scrcpy draws its own window), Qt's
    network module with its TLS plugins and its own OpenSSL (ADB Central's
    networking is Python's, whose libssl-3 / libcrypto-3 stay), and Qt's
    translations (the app is English only).  About 13 MB."""
    n = name.replace('\\', '/').lower()
    base = n.rsplit('/', 1)[-1]
    return (base in ('opengl32sw.dll', 'qt6network.dll', 'libssl-3-x64.dll', 'libcrypto-3-x64.dll')
            or base.startswith('qtnetwork.')
            or '/plugins/tls/' in n or '/plugins/networkinformation/' in n
            or n.startswith('pyside6/translations/'))


a.binaries = [entry for entry in a.binaries if not _unused(entry[0])]
a.datas = [entry for entry in a.datas if not _unused(entry[0])]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=EXE_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # never packed: packed program files look like malware to antivirus programs
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['adbcentral\\assets\\icon.ico'],
    version=VERSION_INFO,
)

app = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name=EXE_NAME,
)
