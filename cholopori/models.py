"""Core data models, settings dataclasses, and Pydantic schemas for CholoPori."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from cholopori.config import (
    DEFAULT_AI_PROVIDER,
    DEFAULT_CLOUDFLARE_MODEL,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_OLLAMA_MODEL,
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# API Key Models
# ---------------------------------------------------------------------------


class ApiKeyStatus(str, Enum):
    """Health/availability status of a configured API key or token."""

    UNTESTED = "untested"
    WORKING = "working"
    INVALID = "invalid"
    RATE_LIMITED = "rate_limited"
    ERROR = "error"
    DISABLED = "disabled"


@dataclass
class ApiKeyRecord:
    """Metadata for a user-configured API key/token (secret stored separately)."""

    key_id: str
    label: str
    masked_key: str
    provider: str = "cloudflare"
    account_id: str = ""
    status: ApiKeyStatus = ApiKeyStatus.UNTESTED
    enabled: bool = True
    last_error: str = ""
    cooldown_until: float = 0.0
    request_count: int = 0
    last_used_at: str = ""
    added_at: str = field(default_factory=utc_now_iso)


# ---------------------------------------------------------------------------
# Pydantic Schemas for AI Structured Outputs
# ---------------------------------------------------------------------------


class GeminiAlignmentPairSchema(BaseModel):
    """Optional word/phrase alignment pair returned by an AI model."""

    en_phrase: str = ""
    bn_phrase: str = ""


class GeminiSentenceTranslationSchema(BaseModel):
    """Single translated sentence segment returned by an AI provider."""

    id: int
    bn_text: str = ""
    alignments: list[GeminiAlignmentPairSchema] = Field(default_factory=list)


class GeminiTranslationResponseSchema(BaseModel):
    """Top-level structured translation response."""

    sentences: list[GeminiSentenceTranslationSchema] = Field(default_factory=list)


class GeminiDifficultWordSchema(BaseModel):
    """Difficult word explanation entry in Easy Bangla response."""

    word: str = ""
    meaning: str = ""


class GeminiEasyBanglaResponseSchema(BaseModel):
    """Structured Easy Bangla explanation response."""

    simple_meaning: str = ""
    detailed_explanation: str = ""
    example: str = ""
    difficult_words: list[GeminiDifficultWordSchema] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Translation, Alignment & Word Details Domain Models
# ---------------------------------------------------------------------------


@dataclass
class WordAlignment:
    """Resolved character-offset span linking English text to Bangla text."""

    en_text: str
    en_start: int
    en_end: int
    bn_text: str
    bn_start: int
    bn_end: int
    confidence: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "en_text": self.en_text,
            "en_start": self.en_start,
            "en_end": self.en_end,
            "bn_text": self.bn_text,
            "bn_start": self.bn_start,
            "bn_end": self.bn_end,
            "confidence": self.confidence,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WordAlignment:
        return cls(
            en_text=str(data.get("en_text", "")),
            en_start=int(data.get("en_start", 0)),
            en_end=int(data.get("en_end", 0)),
            bn_text=str(data.get("bn_text", "")),
            bn_start=int(data.get("bn_start", 0)),
            bn_end=int(data.get("bn_end", 0)),
            confidence=float(data.get("confidence", 1.0)),
        )


@dataclass
class SentenceSegment:
    """One aligned English-to-Bangla sentence segment with exact character offsets."""

    segment_id: int
    paragraph_index: int
    sentence_index: int
    en_text: str
    en_start: int
    en_end: int
    bn_text: str
    bn_start: int
    bn_end: int
    alignments: list[WordAlignment] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "segment_id": self.segment_id,
            "paragraph_index": self.paragraph_index,
            "sentence_index": self.sentence_index,
            "en_text": self.en_text,
            "en_start": self.en_start,
            "en_end": self.en_end,
            "bn_text": self.bn_text,
            "bn_start": self.bn_start,
            "bn_end": self.bn_end,
            "alignments": [a.to_dict() for a in self.alignments],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SentenceSegment:
        return cls(
            segment_id=int(data.get("segment_id", 0)),
            paragraph_index=int(data.get("paragraph_index", 0)),
            sentence_index=int(data.get("sentence_index", 0)),
            en_text=str(data.get("en_text", "")),
            en_start=int(data.get("en_start", 0)),
            en_end=int(data.get("en_end", 0)),
            bn_text=str(data.get("bn_text", "")),
            bn_start=int(data.get("bn_start", 0)),
            bn_end=int(data.get("bn_end", 0)),
            alignments=[
                WordAlignment.from_dict(item)
                for item in data.get("alignments", [])
                if isinstance(item, dict)
            ],
        )


@dataclass
class TranslationDocument:
    """Full translated document with sentence-level offset mappings."""

    source_text: str
    translated_text: str
    segments: list[SentenceSegment] = field(default_factory=list)
    model_used: str = ""
    alignment_warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_text": self.source_text,
            "translated_text": self.translated_text,
            "segments": [s.to_dict() for s in self.segments],
            "model_used": self.model_used,
            "alignment_warnings": list(self.alignment_warnings),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TranslationDocument:
        return cls(
            source_text=str(data.get("source_text", "")),
            translated_text=str(data.get("translated_text", "")),
            segments=[
                SentenceSegment.from_dict(item)
                for item in data.get("segments", [])
                if isinstance(item, dict)
            ],
            model_used=str(data.get("model_used", "")),
            alignment_warnings=[str(w) for w in data.get("alignment_warnings", [])],
        )


@dataclass
class HighlightMatch:
    """Result of resolving a hovered English word to its corresponding Bangla sentence."""

    en_word_start: int
    en_word_end: int
    en_phrase_start: int
    en_phrase_end: int
    bn_start: int
    bn_end: int
    en_matched_text: str
    bn_matched_text: str
    is_sentence_fallback: bool = True
    segment: SentenceSegment | None = None


@dataclass
class WordLookupResult:
    """Google Translate meaning and grammatical identity for a hovered English word."""

    word: str
    bangla_meaning: str
    grammatical_identity: str
    extra_meanings: list[str] = field(default_factory=list)
    from_cache: bool = False


@dataclass
class DifficultWordItem:
    """One difficult word with its easy Bangla meaning."""

    word: str
    meaning: str


@dataclass
class EasyBanglaExplanation:
    """Structured Easy Bangla explanation for selected Bangla text."""

    selected_text: str
    simple_meaning: str
    detailed_explanation: str
    example: str = ""
    difficult_words: list[DifficultWordItem] = field(default_factory=list)
    model_used: str = ""


# ---------------------------------------------------------------------------
# Panel Style Settings
# ---------------------------------------------------------------------------


@dataclass
class PanelStyleSettings:
    """Independent typography and layout configuration for one reading panel."""

    font_family: str = "Georgia"
    font_size: int = 16
    font_weight: int = 400  # 300=Light, 400=Regular, 500=Medium, 600=SemiBold, 700=Bold
    line_spacing: float = 1.65
    letter_spacing: float = 0.0
    text_alignment: str = "left"  # left | justify | center | right
    background_color: str = "#FAF8F5"
    text_color: str = "#1C1B18"
    highlight_bg_color: str = "#FDE68A"
    highlight_text_color: str = "#111827"
    fallback_highlight_bg_color: str = "#FEF3C7"
    background_image_path: str = ""
    background_image_opacity: float = 0.18
    panel_opacity: float = 1.0
    margin_horizontal: int = 12
    margin_vertical: int = 14
    padding: int = 10
    max_reading_width: int = 1100

    def to_dict(self) -> dict[str, Any]:
        return {
            "font_family": self.font_family,
            "font_size": self.font_size,
            "font_weight": self.font_weight,
            "line_spacing": self.line_spacing,
            "letter_spacing": self.letter_spacing,
            "text_alignment": self.text_alignment,
            "background_color": self.background_color,
            "text_color": self.text_color,
            "highlight_bg_color": self.highlight_bg_color,
            "highlight_text_color": self.highlight_text_color,
            "fallback_highlight_bg_color": self.fallback_highlight_bg_color,
            "background_image_path": self.background_image_path,
            "background_image_opacity": self.background_image_opacity,
            "panel_opacity": self.panel_opacity,
            "margin_horizontal": self.margin_horizontal,
            "margin_vertical": self.margin_vertical,
            "padding": self.padding,
            "max_reading_width": self.max_reading_width,
        }

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any] | None,
        defaults: PanelStyleSettings | None = None,
    ) -> PanelStyleSettings:
        base = defaults or cls()
        if not isinstance(data, dict):
            return cls(**base.to_dict())
        return cls(
            font_family=str(data.get("font_family", base.font_family)) or base.font_family,
            font_size=int(data.get("font_size", base.font_size)),
            font_weight=int(data.get("font_weight", base.font_weight)),
            line_spacing=float(data.get("line_spacing", base.line_spacing)),
            letter_spacing=float(data.get("letter_spacing", base.letter_spacing)),
            text_alignment=str(data.get("text_alignment", base.text_alignment)) or base.text_alignment,
            background_color=str(data.get("background_color", base.background_color)) or base.background_color,
            text_color=str(data.get("text_color", base.text_color)) or base.text_color,
            highlight_bg_color=str(data.get("highlight_bg_color", base.highlight_bg_color)) or base.highlight_bg_color,
            highlight_text_color=str(data.get("highlight_text_color", base.highlight_text_color)) or base.highlight_text_color,
            fallback_highlight_bg_color=str(
                data.get("fallback_highlight_bg_color", base.fallback_highlight_bg_color)
            )
            or base.fallback_highlight_bg_color,
            background_image_path=str(data.get("background_image_path", base.background_image_path)),
            background_image_opacity=float(
                data.get("background_image_opacity", base.background_image_opacity)
            ),
            panel_opacity=float(data.get("panel_opacity", base.panel_opacity)),
            margin_horizontal=int(data.get("margin_horizontal", base.margin_horizontal)),
            margin_vertical=int(data.get("margin_vertical", base.margin_vertical)),
            padding=int(data.get("padding", base.padding)),
            max_reading_width=int(data.get("max_reading_width", base.max_reading_width)),
        )


# ---------------------------------------------------------------------------
# Application Settings
# ---------------------------------------------------------------------------


@dataclass
class AppSettings:
    """Persisted application-wide settings."""

    theme_name: str = "Newspaper"
    ai_provider: str = DEFAULT_AI_PROVIDER
    cloudflare_account_id: str = ""
    cloudflare_model: str = DEFAULT_CLOUDFLARE_MODEL
    ollama_base_url: str = DEFAULT_OLLAMA_BASE_URL
    ollama_model: str = DEFAULT_OLLAMA_MODEL
    gemini_model: str = DEFAULT_GEMINI_MODEL
    auto_translate: bool = False
    auto_translate_delay_ms: int = 1200
    round_robin_keys: bool = True
    read_mode_enabled: bool = False
    show_details_panel: bool = True
    rotation_angle: int = 0
    splitter_sizes: list[int] = field(default_factory=lambda: [640, 640])
    vertical_splitter_sizes: list[int] = field(default_factory=lambda: [660, 125])
    window_width: int = 1360
    window_height: int = 860
    english_panel: PanelStyleSettings = field(
        default_factory=lambda: PanelStyleSettings(
            font_family="Georgia",
            font_size=16,
            font_weight=400,
            line_spacing=1.65,
            letter_spacing=0.0,
            text_alignment="left",
            background_color="#FDFBF7",
            text_color="#1A1916",
            highlight_bg_color="#FDE047",
            highlight_text_color="#111827",
            fallback_highlight_bg_color="#FEF3C7",
            margin_horizontal=12,
            margin_vertical=14,
            padding=10,
            max_reading_width=1100,
        )
    )
    bangla_panel: PanelStyleSettings = field(
        default_factory=lambda: PanelStyleSettings(
            font_family="Kohinoor Bangla",
            font_size=16,
            font_weight=400,
            line_spacing=1.75,
            letter_spacing=0.0,
            text_alignment="left",
            background_color="#FAF7F0",
            text_color="#1E1C18",
            highlight_bg_color="#BAE6FD",
            highlight_text_color="#0C4A6E",
            fallback_highlight_bg_color="#E0F2FE",
            margin_horizontal=12,
            margin_vertical=14,
            padding=10,
            max_reading_width=1100,
        )
    )
    details_panel: PanelStyleSettings = field(
        default_factory=lambda: PanelStyleSettings(
            font_family="Kohinoor Bangla",
            font_size=14,
            font_weight=400,
            line_spacing=1.55,
            letter_spacing=0.0,
            text_alignment="left",
            background_color="#F6F2E9",
            text_color="#1E1C18",
            highlight_bg_color="#FDE68A",
            highlight_text_color="#1D4ED8",
            fallback_highlight_bg_color="#FEF3C7",
            margin_horizontal=12,
            margin_vertical=8,
            padding=8,
            max_reading_width=1400,
        )
    )

    def active_model(self) -> str:
        """Return the model ID for the currently active AI provider."""
        if self.ai_provider == "gemini":
            return self.gemini_model
        if self.ai_provider == "google_translate":
            return "google-translate"
        if self.ai_provider == "ollama":
            return self.ollama_model
        return self.cloudflare_model

    def to_dict(self) -> dict[str, Any]:
        return {
            "theme_name": self.theme_name,
            "ai_provider": self.ai_provider,
            "cloudflare_account_id": self.cloudflare_account_id,
            "cloudflare_model": self.cloudflare_model,
            "ollama_base_url": self.ollama_base_url,
            "ollama_model": self.ollama_model,
            "gemini_model": self.gemini_model,
            "auto_translate": self.auto_translate,
            "auto_translate_delay_ms": self.auto_translate_delay_ms,
            "round_robin_keys": self.round_robin_keys,
            "read_mode_enabled": self.read_mode_enabled,
            "show_details_panel": self.show_details_panel,
            "rotation_angle": self.rotation_angle,
            "splitter_sizes": list(self.splitter_sizes) if self.splitter_sizes else [],
            "vertical_splitter_sizes": (
                list(self.vertical_splitter_sizes) if self.vertical_splitter_sizes else []
            ),
            "window_width": self.window_width,
            "window_height": self.window_height,
            "english_panel": self.english_panel.to_dict(),
            "bangla_panel": self.bangla_panel.to_dict(),
            "details_panel": self.details_panel.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppSettings:
        defaults = cls()
        en_panel = PanelStyleSettings.from_dict(data.get("english_panel"), defaults.english_panel)
        bn_panel = PanelStyleSettings.from_dict(data.get("bangla_panel"), defaults.bangla_panel)
        det_panel = PanelStyleSettings.from_dict(data.get("details_panel"), defaults.details_panel)

        raw_provider = str(data.get("ai_provider", defaults.ai_provider)).strip().lower()
        provider = (
            raw_provider
            if raw_provider in ("cloudflare", "google_translate", "ollama", "gemini")
            else defaults.ai_provider
        )

        raw_split = data.get("splitter_sizes", defaults.splitter_sizes)
        splitter_sizes = [int(x) for x in raw_split] if isinstance(raw_split, list) else list(defaults.splitter_sizes)

        raw_vsplit = data.get("vertical_splitter_sizes", defaults.vertical_splitter_sizes)
        vsplitter_sizes = (
            [int(x) for x in raw_vsplit]
            if isinstance(raw_vsplit, list)
            else list(defaults.vertical_splitter_sizes)
        )

        raw_angle = data.get("rotation_angle")
        if raw_angle is None:
            rotation_angle = 90 if data.get("rotate_90") else 0
        else:
            try:
                parsed_angle = int(raw_angle)
            except (TypeError, ValueError):
                parsed_angle = 0
            rotation_angle = parsed_angle if parsed_angle in (-90, 0, 90) else 0

        return cls(
            theme_name=str(data.get("theme_name", defaults.theme_name)),
            ai_provider=provider,
            cloudflare_account_id=str(data.get("cloudflare_account_id", defaults.cloudflare_account_id)),
            cloudflare_model=str(data.get("cloudflare_model", defaults.cloudflare_model)) or defaults.cloudflare_model,
            ollama_base_url=str(data.get("ollama_base_url", defaults.ollama_base_url)) or defaults.ollama_base_url,
            ollama_model=str(data.get("ollama_model", defaults.ollama_model)) or defaults.ollama_model,
            gemini_model=str(data.get("gemini_model", defaults.gemini_model)) or defaults.gemini_model,
            auto_translate=bool(data.get("auto_translate", defaults.auto_translate)),
            auto_translate_delay_ms=int(data.get("auto_translate_delay_ms", defaults.auto_translate_delay_ms)),
            round_robin_keys=bool(data.get("round_robin_keys", defaults.round_robin_keys)),
            read_mode_enabled=bool(data.get("read_mode_enabled", defaults.read_mode_enabled)),
            show_details_panel=bool(data.get("show_details_panel", defaults.show_details_panel)),
            rotation_angle=rotation_angle,
            splitter_sizes=splitter_sizes,
            vertical_splitter_sizes=vsplitter_sizes,
            window_width=int(data.get("window_width", defaults.window_width)),
            window_height=int(data.get("window_height", defaults.window_height)),
            english_panel=en_panel,
            bangla_panel=bn_panel,
            details_panel=det_panel,
        )


# ---------------------------------------------------------------------------
# History & Session Models
# ---------------------------------------------------------------------------


@dataclass
class HistoryEntry:
    """Saved translation history record."""

    entry_id: int
    title: str
    source_text: str
    translated_text: str
    document_json: str
    model_used: str
    created_at: str


@dataclass
class ReadingSession:
    """Saved reading session record."""

    session_id: int
    name: str
    source_text: str
    translated_text: str
    document_json: str
    updated_at: str
