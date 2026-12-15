#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/android_app"

echo "=== CholoPori Android APK Builder ==="
if ! command -v flutter >/dev/null 2>&1; then
    echo "Error: Flutter SDK is not installed on PATH." >&2
    exit 1
fi

flutter create --platforms=android --org com.cholopori --project-name cholopori .
python3 tool/configure_android.py
flutter pub get
flutter analyze
flutter test
flutter build apk --release

mkdir -p ../dist
cp build/app/outputs/flutter-apk/app-release.apk ../dist/CholoPori-Android.apk
echo ""
echo "Build complete: $SCRIPT_DIR/dist/CholoPori-Android.apk"
