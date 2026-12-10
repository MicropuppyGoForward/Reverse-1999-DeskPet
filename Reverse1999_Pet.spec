# -*- mode: python ; coding: utf-8 -*-
# Legacy reference only: build.bat is the authoritative build recipe; this spec is not invoked.


a = Analysis(
    ['panel.py'],
    pathex=[],
    binaries=[],
    datas=[('index.html', '.'), ('skill_ui.html', '.'), ('spine-player.js', '.'), ('icons', 'icons')],
    hiddenimports=['PySide6.QtMultimedia', 'pygame', 'persona', 'spider', 'i18n', 'tone', 'crosstalk', 'app_paths', 'secretbox', 'version', 'uninstall_cleanup'],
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
    [],
    exclude_binaries=True,
    name='Reverse1999_pet',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Reverse1999_pet',
)
