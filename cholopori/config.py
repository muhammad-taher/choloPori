"""Application constants, paths, and model defaults for CholoPori."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "CholoPori"
ORG_NAME = "CholoPori"
KEYRING_SERVICE_NAME = "CholoPori.GeminiApiKeys"

AI_PROVIDERS: list[tuple[str, str]] = [
    ("cloudflare", "Cloudflare Workers AI — Free Hosted Models (10,000 Neurons/day)"),
    ("google_translate", "Google Translate — Instant Free + Word Links (No API Key)"),
    ("ollama", "Local Ollama — 100% Free & Offline Local Models"),
    ("gemini", "Google Gemini API — Optional Cloud Provider"),
]

DEFAULT_AI_PROVIDER = os.environ.get("CHOLOPORI_AI_PROVIDER", "cloudflare")

DEFAULT_OLLAMA_BASE_URL = os.environ.get("CHOLOPORI_OLLAMA_URL", "http://localhost:11434")
DEFAULT_OLLAMA_MODEL = os.environ.get("CHOLOPORI_OLLAMA_MODEL", "translategemma:4b")

SUPPORTED_OLLAMA_MODELS: list[tuple[str, str]] = [
    ("translategemma:4b", "TranslateGemma 4B — Specialized fast local translation model"),
    ("gemma3:4b", "Gemma 3 4B — Fast local multilingual & Bangla model"),
    ("qwen2.5:7b", "Qwen 2.5 7B — Strong local multilingual model"),
    ("llama3.2:3b", "Llama 3.2 3B — Lightweight local model"),
]

DEFAULT_CLOUDFLARE_MODEL = os.environ.get(
    "CHOLOPORI_CLOUDFLARE_MODEL",
    "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
)

SUPPORTED_CLOUDFLARE_MODELS: list[tuple[str, str]] = [
    (
        "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        "Llama 3.3 70B FP8 Fast — Best overall Bangla & alignment quality (Recommended)",
    ),
    (
        "@cf/meta/llama-4-scout-17b-16e-instruct",
        "Llama 4 Scout 17B — Fast next-gen multilingual MoE with word alignment",
    ),
    (
        "@cf/meta/llama-3.1-8b-instruct-fast",
        "Llama 3.1 8B Fast — Ultra-fast & low neuron cost with word alignment",
    ),
    (
        "@cf/meta/m2m100-1.2b",
        "M2M100 1.2B — Dedicated ultra-fast translation (~0.7 Neurons, sentence-level Read Mode)",
    ),
    (
        "@cf/google/gemma-3-12b-it",
        "Gemma 3 12B IT — Strong multilingual & Bangla fluency",
    ),
    (
        "@cf/google/gemma-4-26b-a4b-it",
        "Gemma 4 26B A4B IT — High-efficiency multilingual MoE",
    ),
    (
        "@cf/qwen/qwen3-30b-a3b-fp8",
        "Qwen 3 30B A3B FP8 — Fast reasoning & multilingual MoE",
    ),
    (
        "@cf/mistralai/mistral-small-3.1-24b-instruct",
        "Mistral Small 3.1 24B — Balanced speed & accuracy",
    ),
    (
        "@cf/meta/llama-3.1-8b-instruct",
        "Llama 3.1 8B — Lightweight standard model",
    ),
    (
        "@cf/deepseek-ai/deepseek-r1-distill-qwen-32b",
        "DeepSeek R1 Distill Qwen 32B — Deep reasoning model",
    ),
    (
        "@cf/openai/gpt-oss-120b",
        "GPT-OSS 120B — Large open-weights model",
    ),
    (
        "@cf/aisingapore/gemma-sea-lion-v4-27b-it",
        "Gemma SEA-LION v4 27B — Regional South/SE Asian language tuned",
    ),
]

DEFAULT_GEMINI_MODEL = os.environ.get("CHOLOPORI_GEMINI_MODEL", "gemini-2.5-flash")

SUPPORTED_GEMINI_MODELS: list[tuple[str, str]] = [
    ("gemini-2.5-flash", "Gemini 2.5 Flash — Fast, accurate & cost-effective (Recommended)"),
    ("gemini-2.5-pro", "Gemini 2.5 Pro — Deepest literary & nuanced translation"),
    ("gemini-2.5-flash-lite", "Gemini 2.5 Flash-Lite — Ultra-lightweight & rapid"),
    ("gemini-flash-latest", "Gemini Flash Latest — Always tracks the newest Flash model"),
    ("gemini-pro-latest", "Gemini Pro Latest — Always tracks the newest Pro model"),
    ("gemini-2.0-flash", "Gemini 2.0 Flash — Previous generation fast model"),
]


def get_app_data_dir() -> Path:
    """Return the cross-platform user data directory for CholoPori."""
    override = os.environ.get("CHOLOPORI_DATA_DIR")
    if override:
        path = Path(override).expanduser().resolve()
    elif sys.platform == "darwin":
        path = Path.home() / "Library" / "Application Support" / APP_NAME
    elif sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        path = base / APP_NAME
    else:
        xdg = os.environ.get("XDG_DATA_HOME")
        base = Path(xdg) if xdg else Path.home() / ".local" / "share"
        path = base / APP_NAME

    path.mkdir(parents=True, exist_ok=True)
    return path


def get_database_path() -> Path:
    """Return the default SQLite database path."""
    return get_app_data_dir() / "cholopori.db"


def get_custom_fonts_dir() -> Path:
    """Return the directory where user-imported font files are copied/cached."""
    fonts_dir = get_app_data_dir() / "fonts"
    fonts_dir.mkdir(parents=True, exist_ok=True)
    return fonts_dir


def get_bundle_root() -> Path:
    """Return the runtime bundle root (PyInstaller _MEIPASS when frozen, else repo root)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


def get_resource_path(*parts: str) -> Path:
    """Resolve a bundled resource path cleanly in dev and PyInstaller frozen builds."""
    return get_bundle_root().joinpath(*parts)


def get_bundled_helper_path(name: str) -> Path | None:
    """Locate a pre-compiled native helper binary bundled inside a packaged app."""
    candidates: list[Path] = [
        get_resource_path("helpers", name),
        get_resource_path(name),
    ]
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "helpers" / name)
        # PyInstaller macOS .app places data files under Contents/Resources/
        candidates.append(exe_dir.parent / "Resources" / "helpers" / name)

    for candidate in candidates:
        if candidate.is_file():
            if sys.platform.startswith("win") or os.access(candidate, os.X_OK):
                return candidate
    return None
