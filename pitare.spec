# -*- mode: python ; coding: utf-8 -*-


import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# Sous-titres (subliminal) : importes dans un try/except d'une fonction, PyInstaller
# ne les detecte pas -> 'subliminal non installe' dans l'exe. babelfish charge ses
# converters (alpha2, alpha3, opensubtitles...) via entry points -> collect_submodules.
# Sans les data files, Language.fromietf plante (_MEI.../babelfish/data/... absent).
sub_datas = (collect_data_files('babelfish') + collect_data_files('subliminal')
             + collect_data_files('guessit'))
sub_imports = (collect_submodules('subliminal') + collect_submodules('babelfish')
               + collect_submodules('guessit') + collect_submodules('rebulk')
               + ['dogpile.cache', 'stevedore'])

# Daemon embarque : build Windows local/CI -> build/bin/elementum.exe (defaut).
# .deb Linux : PITARE_DAEMON_BIN vide -> PAS de daemon embarque (installe a la
# place dans /usr/bin/elementum, trouve via le PATH).
_daemon_bin = os.environ.get("PITARE_DAEMON_BIN", "build/bin/elementum.exe")
_daemon_binaries = [(_daemon_bin, ".")] if _daemon_bin and os.path.exists(_daemon_bin) else []

# Plugins Qt (platforms, imageformats, ...) : collectes EXPLICITEMENT par glob.
# Le hook PySide6 ne les collecte que si `import PySide6.QtCore` reussit dans
# l'environnement de build : dans un conteneur minimal (ex. arm64 QEMU sans
# libxkbcommon), l'import echoue -> aucun plugin embarque -> l'app plante au
# lancement ("Could not find the Qt platform plugin"). Layout roue PySide6 :
# Linux/macOS -> PySide6/Qt/plugins, Windows -> PySide6/plugins.
import glob as _glob

import PySide6 as _PySide6

_pyside_dir = os.path.dirname(_PySide6.__file__)
_plugins_root = os.path.join(_pyside_dir, "Qt", "plugins")
if not os.path.isdir(_plugins_root):
    _plugins_root = os.path.join(_pyside_dir, "plugins")
_qt_plugin_binaries = []
if os.path.isdir(_plugins_root):
    for _src in _glob.glob(os.path.join(_plugins_root, "**", "*"), recursive=True):
        if os.path.isfile(_src) and (_src.endswith((".so", ".dll", ".dylib")) or ".so." in _src):
            _dest = os.path.dirname(os.path.relpath(_src, os.path.dirname(_pyside_dir)))
            _qt_plugin_binaries.append((_src, _dest))

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=_daemon_binaries + _qt_plugin_binaries,
    datas=[('pitare/providers/legal_providers.json', 'pitare/providers'), ('pitare/providers/blocked_providers.json', 'pitare/providers'), ('pitare/daemon/elementum_default_settings.json', 'pitare/daemon')] + sub_datas,
    hiddenimports=sub_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='pitare',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
