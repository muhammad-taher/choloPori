# Building CholoPori for Android (`.apk`)

The `Android` branch contains the complete **Flutter** Android version of CholoPori inside `android_app/`:
- **3 Responsive Sections:** English Text, Bangla Translation, and Word Details (portrait stacked on phones, side-by-side in landscape / tablets).
- **3-Dot Overflow Menu:** Keeps all secondary tools clean in a single 3-dot menu (`History (Past 20)`, `Scan/Upload Image OCR`, `Find`, `Rotate Left/Right 90°`, `Themes`, `Save Session`, `Export/Share`, `Settings`).
- **Single-Touch Read Mode:** Turn on **Read** and lightly **touch** any English word (no hold required) to highlight it, its matching Bangla phrase, and its meaning + grammatical identity in Word Details.
- **Voice Mode + Offline Camera OCR:** Uses Android Speech Recognition + Google ML Kit Text Recognition (`Latin`).
- **AI Engines:** Instant free **Google Translate** (default), **Cloudflare Workers AI**, and **Google Gemini** (auto-lists all available Gemini models once an API key is added).

## Option 1: Download the APK Automatically from GitHub Actions (No Setup Needed!)
Every push to the `Android` branch automatically triggers **`.github/workflows/build-android.yml`**:
1. Open your repo on GitHub → **Actions** tab → click the latest **Build CholoPori Android APK** run.
2. Scroll down to **Artifacts** and download **`CholoPori-Android-APK`** → unzip to get **`CholoPori-Android.apk`**.
3. Copy it to your Android phone and tap to install.

## Option 2: Build Locally (If You Have Flutter + Android SDK Installed)
```bash
git clone -b Android https://github.com/muhammad-taher/choloPori.git
cd choloPori
./build_android.sh    # or build_android.bat on Windows
```
Output APK: `dist/CholoPori-Android.apk`.
