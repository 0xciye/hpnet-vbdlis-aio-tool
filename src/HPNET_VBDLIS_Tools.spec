# -*- mode: python ; coding: utf-8 -*-

import os
import sys
from pathlib import Path

# Build subprocess only: do not let unrelated software on PATH supply ICU/UCRT.
# Qt expects the Windows ICU API, not Poppler's differently exported icuuc.dll.
system_root = Path(os.environ.get('SystemRoot', r'C:\Windows'))
os.environ['PATH'] = os.pathsep.join(map(str, (
    Path(sys.executable).parent, Path(sys.base_prefix),
    system_root / 'System32', system_root,
)))

datas = [
    ('tools/notice_builder/template', 'tools/notice_builder/template'),
    ('tools/notice_builder/config', 'tools/notice_builder/config'),
    ('tools/notice_builder/assets', 'tools/notice_builder/assets'),
    ('tools/registration_builder/template', 'tools/registration_builder/template'),
    ('../docs/HUONG_DAN_BAN_SUA.txt', 'launcher_help'),
    ('../Huong_dan_su_dung_chi_tiet.txt', 'launcher_help'),
    ('../README.txt', 'launcher_help'),
    ('../docs/launcher_help/assets', 'launcher_help/assets'),
    ('nodes_tools', 'nodes_tools'),
    ('tools/vbdlis_excel_builder/resources', 'tools/vbdlis_excel_builder/resources'),
    ('tools/vbdlis_excel_builder/config', 'tools/vbdlis_excel_builder/config'),
    ('tools/signed_pdf_cleaner/icon.ico', 'tools/signed_pdf_cleaner'),
    ('tools/signed_pdf_cleaner/app_icon.ico', 'tools/signed_pdf_cleaner'),
    ('tools/hpnet_file_generator/assets', 'tools/hpnet_file_generator/assets'),
    ('tools/duplicate_parcel/assets', 'tools/duplicate_parcel/assets'),
    ('tools/vbdlis_validation/assets', 'tools/vbdlis_validation/assets'),
    ('launcher_ui/assets', 'launcher_ui/assets'),
    ('launcher_ui/fonts', 'launcher_ui/fonts'),
    ('license_config.json', '.'),
    ('update_config.json', '.'),
]
if os.environ.get('SUITE_BUILD_INFO'):
    datas.append((os.environ['SUITE_BUILD_INFO'], '.'))

hiddenimports = [
    'auto_update',
    'license_client',
    'license_ui',
    'tools.notice_builder.ui',
    'tools.notice_builder.smoke',
    'tools.registration_builder',
    'tools.registration_builder.ui',
    'tools.duplicate_parcel.ui',
    'tools.vbdlis_excel_builder.main',
    'tools.hpnet_file_generator.main',
    'tools.signed_pdf_cleaner.main',
    'tools.vbdlis_excel_builder.ui.main_window',
    'tools.vbdlis_validation.ui',
    'tools.hpnet_file_generator.ui.main_window',
    'tools.signed_pdf_cleaner.ui.main_window',
    'openpyxl',
    'pypdf',
    'pyhanko',
    'pyhanko_certvalidator',
    'reportlab',
    'send2trash'
]

a = Analysis(
    ['launcher.py'],
    pathex=['.'],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # The source package remains in the repository for future reactivation,
    # but the unified launcher must never ship it in release builds.
    excludes=['tools.data_normalizer', 'tools.data_normalizer.ui'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='HPNET & VBDLIS Tools',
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
    icon='tools/vbdlis_excel_builder/resources/app_icon.ico'
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='HPNET & VBDLIS Tools',
)
