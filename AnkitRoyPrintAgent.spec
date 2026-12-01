# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['run_agent.py'],
    pathex=['.'],
    binaries=[('agent/assets/SumatraPDF.exe', 'assets')],
    datas=[
        ('agent/assets/logo.ico', 'assets'),
        ('agent/assets/SUMATRAPDF_LICENSE.txt', 'assets'),
        ('agent/ui', 'ui'),
    ],
    hiddenimports=['pystray._win32', 'clr', 'webview'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Ankit Roy Print Agent',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    icon='agent/assets/logo.ico',
)
