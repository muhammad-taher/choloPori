# Building CholoPori for macOS

This branch contains everything needed to build a standalone **`CholoPori.app`** and **`CholoPori-macOS.dmg`** installer on any Mac (with Apple Vision OCR and Apple Speech Voice Mode pre-bundled so end users do **not** need Python or Xcode installed).

## Prerequisites (Build Machine Only)
- macOS 12+
- Python **3.10+** (`python3`)
- Apple Command Line Tools (`xcode-select --install`)

## Build Steps

```bash
git clone -b MacOs https://github.com/muhammad-taher/choloPori.git
cd choloPori
chmod +x build_macos.sh
./build_macos.sh
```

## Build Outputs
- `dist/CholoPori.app` — standalone macOS application bundle
- `dist/CholoPori-macOS.dmg` — drag-to-Applications disk image to share with other Mac users

## Note When Sharing with Other Mac Users
1. **First Launch (Gatekeeper):** Since the `.app` is unsigned/un-notarized, recipients should **Right-click → Open** on `CholoPori.app` (or approve in **System Settings → Privacy & Security → Open Anyway**) the first time.
2. **Voice Mode Permissions:** On first use of **Voice Mode**, macOS will prompt for **Microphone** and **Speech Recognition** access.
3. **Optional Local LLM:** Built-in **Google Translate** works immediately without setup. Users who want **Local Ollama** (`translategemma:4b`) install Ollama separately on their Mac.
