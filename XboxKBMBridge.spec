# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec to build standalone XboxKBMBridge.exe (no console window)."""

from PyInstaller.utils.hooks import collect_all

vg_datas, vg_binaries, vg_hidden = collect_all("vgamepad")

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=vg_binaries,
    datas=[("config.json", ".")] + vg_datas,
    hiddenimports=[
        "pynput.keyboard._win32",
        "pynput.mouse._win32",
        "winsound",
    ] + vg_hidden,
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
    name="XboxKBMBridge",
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
