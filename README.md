# CholoPori — Cross-Platform English Reading & Bangla Companion

**CholoPori** is a modern, editorial-grade desktop reading companion built with **Python**, **PySide6**, **SQLite**, and **Cloudflare Workers AI** free-tier hosted models (with optional **Google Gemini** support). Designed for English learners and avid readers, it pairs a distraction-free side-by-side reading canvas with **instant synchronized Read Mode word/phrase highlighting** and **context-aware Easy Bangla explanations**.

---

## Key Features

- **Side-by-Side Editorial Reading Interface**
  - **Left Panel (English):** Distraction-free text editor preserving paragraphs, line breaks, and punctuation.
  - **Right Panel (Bangla):** Context-aware natural Bangla translation organized cleanly by original paragraphs and sentences.
  - Optional **Auto-Translate** with configurable debounce delay.
- **Read Mode — Synchronized Word & Phrase Highlighting**
  - Hover over any English word in the left panel without clicking.
  - The hovered English word instantly becomes **bold & highlighted**, while its context-aware Bangla equivalent word/phrase highlights simultaneously on the right.
  - Uses sentence segmentation + character-offset alignment resolution (with sentence-level fallback) instead of naive word-position matching.
- **Explain in Easy Bangla**
  - Select any Bangla word, phrase, or sentence on the right and click the floating **Explain in Easy Bangla** button (or right-click / press `Ctrl+E` / `Cmd+E`).
  - Displays a structured popup with **সহজ বাংলা অর্থ**, **সহজ ভাষায় বিস্তারিত ব্যাখ্যা**, **ছোট উদাহরণ**, and **কঠিন শব্দের সহজ অর্থ**.
- **Deep Visual & Typography Customization**
  - **6 Built-in Themes:** Newspaper (The Daily Star-inspired), Light, Warm Paper, Sepia, Dark, and Midnight.
  - **Independent English & Bangla Controls:** System font selector, custom `.ttf`/`.otf` font importer, font size, font weight, line spacing, letter spacing, text alignment, background/text/highlight colors, custom background images/textures, panel opacity, margins, padding, and max reading width.
  - All preferences persist automatically in SQLite.
- **Four Selectable Translation Engines (Cloudflare AI, Google Translate, Local Ollama, Gemini) + Universal Word-to-Word Aligner**
  - **Google Translate (Instant Free + Word Links):** Sub-second English → Bangla translation with zero API keys required, automatically paired with a SQLite-cached **Bidirectional Word Aligner** for exact word-to-word Read Mode links, while **Explain in Easy Bangla** uses Cloudflare Workers AI.
  - **Cloudflare Workers AI:** Free-tier (10,000 Neurons/day) hosted models with parallel batch execution (up to 3 concurrent requests), including `@cf/meta/llama-3.3-70b-instruct-fp8-fast`, `@cf/meta/llama-4-scout-17b-16e-instruct`, `@cf/meta/llama-3.1-8b-instruct-fast`, `@cf/meta/m2m100-1.2b` (ultra-fast ~0.7 Neuron translation + automatic word-to-word links), `@cf/google/gemma-3-12b-it`, `@cf/google/gemma-4-26b-a4b-it`, `@cf/qwen/qwen3-30b-a3b-fp8`, `@cf/mistralai/mistral-small-3.1-24b-instruct`, `@cf/deepseek-ai/deepseek-r1-distill-qwen-32b`, `@cf/openai/gpt-oss-120b`, or custom `@cf/...` IDs.
  - **Local Ollama (100% Free & Offline):** Connect to local Ollama (`http://localhost:11434`, e.g. `translategemma:4b`, `gemma3:4b`, `qwen2.5:7b`) with automatic word-to-word Read Mode alignment.
  - **Google Gemini (Optional):** Retained as a selectable cloud provider.
  - Includes quick provider & model switchers in the bottom status bar, **Fetch Live Models** / **Fetch Local Models** in Settings, OS keyring + Fernet-encrypted local credential storage, and full offline reading/themes/history.
- **Productivity Extras**
  - Import `.txt` files, export bilingual translations, save/reopen reading sessions, search either panel (`Ctrl/Cmd+F`), adjustable split panels, fullscreen reading mode (`F11`), and searchable translation history.

---

## Project Structure

```text
CholoPori/
├── main.py                         # Application entry point
├── requirements.txt                # Runtime Python dependencies
├── pyproject.toml                  # Project metadata and pytest config
├── .env.example                    # Optional environment variable template
├── .gitignore                      # Protects secrets, venvs, local DBs, builds
├── README.md                       # Documentation & packaging guide
├── assets/
│   └── sample_article.txt          # Multi-paragraph sample article for testing
├── cholopori/
│   ├── __init__.py
│   ├── config.py                   # App paths, defaults, supported models
│   ├── models.py                   # Dataclasses & Pydantic Gemini schemas
│   ├── database.py                 # Thread-safe SQLite persistence
│   ├── api_key_manager.py          # OS keyring + encrypted vault, key health, redaction
│   ├── text_segmentation.py        # Exact-offset paragraph & sentence segmenter
│   ├── alignment_engine.py         # Offset alignment resolver & O(log N) hover lookup
│   ├── ai_common.py                # Shared prompts, batching & JSON response parsers
│   ├── cloudflare_service.py       # Cloudflare Workers AI free-tier model service
│   ├── google_translate_service.py # Instant free Google Translate service (no key)
│   ├── ollama_service.py           # Local Ollama offline translation & explanation service
│   ├── word_aligner.py             # SQLite-cached bidirectional word-to-word aligner
│   ├── gemini_service.py           # Optional google-genai translation & explanation service
│   ├── ai_service.py               # Unified router + automatic word-to-word alignment
│   ├── theme_manager.py            # Editorial themes, QSS, and custom font loader
│   └── ui/
│       ├── widgets.py              # Base reading canvas, search bar, loading banner
│       ├── english_editor.py       # Left panel with instant hover tracking
│       ├── bangla_viewer.py        # Right panel with synced highlight & Easy Bangla trigger
│       ├── explanation_dialog.py   # Easy Bangla explanation popup card
│       ├── settings_dialog.py      # Tabbed customization & Gemini API key manager
│       ├── history_dialog.py       # Translation history & saved sessions browser
│       └── main_window.py          # Main window, shortcuts, workers, lifecycle
└── tests/                          # Automated unit & PySide6 UI tests
```

---

## Installation & Running

### Prerequisites
- Python **3.10+** (tested on Python 3.12)

### macOS & Linux

```bash
cd CholoPori
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

### Windows (PowerShell)

```powershell
cd CholoPori
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

---

## Configuring Cloudflare Workers AI (Free Tier)

1. Sign in to the [Cloudflare Dashboard](https://dash.cloudflare.com/) → **Workers & Pages** (or **AI → Workers AI**) and copy your **Account ID**.
2. Go to **My Profile → API Tokens → Create Token**, and create a token with **Workers AI: Read** and **Workers AI: Edit** permissions.
3. In CholoPori, open **Settings** (`Ctrl+,` or `Cmd+,`) → **AI Provider & Models**:
   - Keep **AI Provider** set to **Cloudflare Workers AI — Free Hosted Models**.
   - Paste your **Cloudflare Account ID**.
   - Choose a hosted model (e.g. `@cf/meta/llama-3.3-70b-instruct-fp8-fast`) or click **Fetch Live Models** to load all text-generation models on your account.
   - Paste your **Cloudflare API Token** and click **Add Token**, then **Test Selected**.
4. You can also switch Cloudflare models anytime using the **Model** selector in the bottom status bar.
5. *(Optional)* For local development, copy `.env.example` to `.env` and set `CLOUDFLARE_ACCOUNT_ID=...` and `CLOUDFLARE_API_TOKEN=...`.

> **Security Note:** Tokens and keys are never written to source files, logs, or error messages. Never commit `.env` or `*.key` files.

---

## Quick Usage Guide & Shortcuts

1. Click **Article & Sessions → Load Sample Article** (or paste any English text / import a `.txt` file).
2. Click **Translate** (`Ctrl+Enter` / `Cmd+Enter`).
3. Toggle **Read Mode** (`Ctrl+R` / `Cmd+R`) and hover your mouse over English words to see instant synchronized Bangla highlighting.
4. Select any Bangla word, phrase, or sentence on the right and click **Explain in Easy Bangla** (`Ctrl+E` / `Cmd+E`).

| Action | Windows / Linux | macOS |
| :--- | :--- | :--- |
| Translate Article | `Ctrl + Enter` | `Cmd + Enter` |
| Toggle Read Mode | `Ctrl + R` | `Cmd + R` |
| Explain in Easy Bangla | `Ctrl + E` | `Cmd + E` |
| Find in Article | `Ctrl + F` | `Cmd + F` |
| Import `.txt` File | `Ctrl + O` | `Cmd + O` |
| Save Reading Session | `Ctrl + S` | `Cmd + S` |
| Reading History | `Ctrl + H` | `Cmd + H` |
| Full-Screen Mode | `F11` | `F11` |
| Settings | `Ctrl + ,` | `Cmd + ,` |

---

## Running Tests

```bash
pip install pytest pytest-qt
QT_QPA_PLATFORM=offscreen pytest -v
```

---

## Packaging into Standalone Desktop Applications

Install PyInstaller inside your virtual environment:

```bash
pip install pyinstaller
```

### macOS (`.app` bundle)

```bash
pyinstaller --noconfirm --windowed --name "CholoPori" \
  --add-data "assets:assets" \
  main.py
```
The standalone app bundle will be generated at `dist/CholoPori.app`.

### Windows (`.exe` application)

```powershell
pyinstaller --noconfirm --windowed --name "CholoPori" `
  --add-data "assets;assets" `
  main.py
```
The executable folder will be generated at `dist\CholoPori\CholoPori.exe` (add `--onefile` if you prefer a single standalone `.exe`).

### Linux (Standalone Binary)

```bash
pyinstaller --noconfirm --windowed --name "CholoPori" \
  --add-data "assets:assets" \
  main.py
```
The executable will be generated at `dist/CholoPori/CholoPori`.
