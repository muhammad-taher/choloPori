#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== CholoPori macOS Builder ==="

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is not installed. Install Python 3.10+ first." >&2
    exit 1
fi

if ! command -v swiftc >/dev/null 2>&1 && [ ! -x /usr/bin/swiftc ]; then
    echo "Error: Apple Command Line Tools (swiftc) are required to build the native OCR & Voice helpers." >&2
    echo "Run: xcode-select --install" >&2
    exit 1
fi

VENV_DIR="$SCRIPT_DIR/.venv"
if [ ! -d "$VENV_DIR" ]; then
    echo "[1/5] Creating virtual environment..."
    python3 -m venv "$VENV_DIR"
else
    echo "[1/5] Using existing virtual environment..."
fi

PYTHON_BIN="$VENV_DIR/bin/python"
PIP_BIN="$VENV_DIR/bin/pip"

echo "[2/5] Installing runtime & packaging dependencies..."
"$PYTHON_BIN" -m pip install --upgrade pip --quiet
"$PIP_BIN" install -r requirements.txt --quiet
"$PIP_BIN" install "pyinstaller>=6.0.0" --quiet

echo "[3/5] Generating macOS app icon (.icns & .png)..."
"$PYTHON_BIN" packaging/generate_icon.py --out build/icons

echo "[4/5] Pre-compiling Apple Vision OCR & Apple Speech Voice helpers..."
"$PYTHON_BIN" - <<'PY'
from pathlib import Path
from cholopori.ocr_service import OCRService
from cholopori.voice_service import VoiceRecognitionService

helpers_dir = Path("build/helpers")
ocr_bin = OCRService().export_vision_helper_binary(helpers_dir / "cholopori_vision_ocr")
voice_bin = VoiceRecognitionService().export_voice_helper_binary(helpers_dir / "cholopori_voice_listener")
print(f"Pre-compiled OCR helper:   {ocr_bin}")
print(f"Pre-compiled Voice helper: {voice_bin}")
PY

echo "[5/5] Building CholoPori.app and CholoPori-macOS.dmg..."
rm -rf dist/CholoPori dist/CholoPori.app dist/CholoPori-macOS.dmg
"$VENV_DIR/bin/pyinstaller" --noconfirm --clean packaging/macos/CholoPori.spec

DMG_STAGE="build/dmg_stage"
rm -rf "$DMG_STAGE"
mkdir -p "$DMG_STAGE"
cp -R "dist/CholoPori.app" "$DMG_STAGE/CholoPori.app"
ln -s /Applications "$DMG_STAGE/Applications"

hdiutil create \
    -volname "CholoPori" \
    -srcfolder "$DMG_STAGE" \
    -ov \
    -format UDZO \
    "dist/CholoPori-macOS.dmg" >/dev/null

rm -rf "$DMG_STAGE"

echo ""
echo "Build complete!"
echo "  App bundle: $SCRIPT_DIR/dist/CholoPori.app"
echo "  Installer:  $SCRIPT_DIR/dist/CholoPori-macOS.dmg"
echo ""
echo "Tip for other Mac users: Because the app is not Apple-notarized, tell users to"
echo "Right-Click -> Open on the first launch (or allow it in Privacy & Security)."
