# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building CholoPori.exe on Windows."""

from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

ROOT = Path(SPECPATH).resolve().parent.parent

block_cipher = None

datas = [
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "build" / "icons" / "cholopori.png"), "assets"),
    (str(ROOT / "build" / "icons" / "cholopori.ico"), "assets"),
]
binaries = []

for pkg in (
    "rapidocr",
    "rapidocr_onnxruntime",
    "onnxruntime",
    "faster_whisper",
    "ctranslate2",
    "sounddevice",
    "_sounddevice_data",
    "tokenizers",
    "av",
):
    try:
        datas.extend(collect_data_files(pkg))
    except Exception:
        pass
    try:
        binaries.extend(collect_dynamic_libs(pkg))
    except Exception:
        pass

hiddenimports = [
    "keyring.backends.Windows",
    "win32timezone",
    "rapidocr",
    "rapidocr_onnxruntime",
    "onnxruntime",
    "faster_whisper",
    "ctranslate2",
    "sounddevice",
    "numpy",
    "av",
    "tokenizers",
    "huggingface_hub",
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CholoPori",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ROOT / "build" / "icons" / "cholopori.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CholoPori",
)
