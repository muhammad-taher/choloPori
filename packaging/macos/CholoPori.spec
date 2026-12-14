# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building CholoPori.app on macOS."""

from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent.parent

block_cipher = None

datas = [
    (str(ROOT / "assets"), "assets"),
    (str(ROOT / "build" / "icons" / "cholopori.png"), "assets"),
    (str(ROOT / "build" / "helpers" / "cholopori_vision_ocr"), "helpers"),
    (str(ROOT / "build" / "helpers" / "cholopori_voice_listener"), "helpers"),
]

hiddenimports = [
    "keyring.backends.macOS",
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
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
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "build" / "icons" / "cholopori.icns"),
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

app = BUNDLE(
    coll,
    name="CholoPori.app",
    icon=str(ROOT / "build" / "icons" / "cholopori.icns"),
    bundle_identifier="com.cholopori.app",
    info_plist={
        "CFBundleName": "CholoPori",
        "CFBundleDisplayName": "CholoPori",
        "CFBundleShortVersionString": "1.0.0",
        "CFBundleVersion": "1.0.0",
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": (
            "CholoPori uses the microphone in Voice Mode to detect English words you speak while reading."
        ),
        "NSSpeechRecognitionUsageDescription": (
            "CholoPori uses Apple Speech Recognition in Voice Mode to highlight spoken English words on screen."
        ),
    },
)
