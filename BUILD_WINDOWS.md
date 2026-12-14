# Building CholoPori for Windows

This branch contains everything needed to build a standalone Windows application (`CholoPori.exe`, a portable `.zip`, and optionally a `CholoPori-Setup.exe` installer) on any Windows 10/11 PC.

End users who install your built app do **not** need Python installed—Image OCR (bundled offline **RapidOCR** + Windows OCR fallback), **Voice Mode** (built-in offline Windows `System.Speech`), **Google Translate**, Word Details, History, Phrase Highlighting, and 90° Rotation all work out of the box.

## Prerequisites (Build Machine Only)
- Windows 10 or Windows 11 (64-bit)
- Python **3.10 – 3.12** installed with **"Add python.exe to PATH"** checked
- *(Optional)* [Inno Setup 6](https://jrsoftware.org/isdl.php) if you also want a single `CholoPori-Setup.exe` installer (otherwise you still get `CholoPori-Windows-Portable.zip`)

## Build Steps (Command Prompt or PowerShell)

```bat
git clone -b Windows https://github.com/muhammad-taher/choloPori.git
cd choloPori
build_windows.bat
```

Or double-click **`build_windows.bat`** in File Explorer (or run `.\build_windows.ps1` in PowerShell).

## Build Outputs
- `dist\CholoPori\CholoPori.exe` — standalone app folder
- `dist\CholoPori-Windows-Portable.zip` — extract and run `CholoPori.exe` on any Windows PC
- `dist\CholoPori-Setup.exe` — full Windows installer with Start Menu & optional Desktop shortcut (generated automatically if Inno Setup 6 is installed)

## Notes When Sharing with Other Windows Users
1. **Windows SmartScreen:** Since the `.exe` is unsigned, recipients may see *"Windows protected your PC"* on the first run—click **More info → Run anyway**.
2. **Voice Mode:** Uses Windows built-in Speech Recognition (`System.Speech`) with microphone access enabled in **Settings → Privacy & security → Microphone**.
3. **Optional Local LLM:** Built-in **Google Translate** works immediately without setup. Users who want **Local Ollama** (`translategemma:4b`) install Ollama for Windows separately.
