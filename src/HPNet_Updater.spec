# -*- mode: python ; coding: utf-8 -*-

import os

a = Analysis(
    ['updater_bootstrapper.py'],
    pathex=['.'],
    binaries=[],
    datas=[],
    hiddenimports=['update_diagnostics'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PySide6'],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='HPNet Updater',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=os.environ.get('SUITE_BUILD_CONSOLE') == '1',
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='tools/vbdlis_excel_builder/resources/app_icon.ico',
)
