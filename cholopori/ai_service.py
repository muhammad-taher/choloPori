"""Unified AI service facade routing between Cloudflare, Google Translate, Local Ollama, and Gemini."""

from __future__ import annotations

from typing import Callable

from cholopori.api_key_manager import ApiKeyManager
from cholopori.cloudflare_service import CloudflareAIService
from cholopori.config import (
    DEFAULT_AI_PROVIDER,
    DEFAULT_CLOUDFLARE_MODEL,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_OLLAMA_MODEL,
)
from cholopori.database import DatabaseManager
from cholopori.gemini_service import GeminiService
from cholopori.google_translate_service import (
    GoogleTranslateService,
    GoogleTranslateServiceError,
)
from cholopori.models import AppSettings, EasyBanglaExplanation, TranslationDocument
from cholopori.ollama_service import OllamaAIService, OllamaServiceError

_VALID_PROVIDERS = ("cloudflare", "google_translate", "ollama", "gemini")


class UnifiedAIService:
    """Facade delegating translation and Easy Bangla explanations across providers."""

    def __init__(
        self,
        key_manager: ApiKeyManager,
        provider: str = DEFAULT_AI_PROVIDER,
        cloudflare_service: CloudflareAIService | None = None,
        gemini_service: GeminiService | None = None,
        google_translate_service: GoogleTranslateService | None = None,
        ollama_service: OllamaAIService | None = None,
        db: DatabaseManager | None = None,
    ) -> None:
        self.key_manager = key_manager
        self.provider = provider if provider in _VALID_PROVIDERS else "cloudflare"
        self.cloudflare = cloudflare_service or CloudflareAIService(
            key_manager, model_name=DEFAULT_CLOUDFLARE_MODEL
        )
        self.gemini = gemini_service or GeminiService(
            key_manager, model_name=DEFAULT_GEMINI_MODEL
        )
        self.google_translate = google_translate_service or GoogleTranslateService()
        self.ollama = ollama_service or OllamaAIService(
            model_name=DEFAULT_OLLAMA_MODEL,
            base_url=DEFAULT_OLLAMA_BASE_URL,
        )
        self._db = db

    @property
    def model_name(self) -> str:
        if self.provider == "gemini":
            return self.gemini.model_name
        if self.provider == "google_translate":
            return self.google_translate.model_name
        if self.provider == "ollama":
            return self.ollama.model_name
        return self.cloudflare.model_name

    def configure(self, settings: AppSettings) -> None:
        """Synchronize provider, endpoints, and active model names from AppSettings."""
        self.provider = settings.ai_provider if settings.ai_provider in _VALID_PROVIDERS else "cloudflare"
        self.cloudflare.set_account_id(settings.cloudflare_account_id)
        self.cloudflare.set_model(settings.cloudflare_model)
        self.ollama.set_base_url(settings.ollama_base_url)
        self.ollama.set_model(settings.ollama_model)
        self.gemini.set_model(settings.gemini_model)

    def set_provider(self, provider: str) -> None:
        if provider in _VALID_PROVIDERS:
            self.provider = provider

    def set_model(self, model_name: str, provider: str | None = None) -> None:
        target = provider or self.provider
        if target == "gemini":
            self.gemini.set_model(model_name)
        elif target == "cloudflare":
            self.cloudflare.set_model(model_name)
        elif target == "ollama":
            self.ollama.set_model(model_name)

    def translate_and_align(
        self,
        english_text: str,
        *,
        round_robin: bool = True,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> TranslationDocument:
        if self.provider == "google_translate":
            try:
                doc = self.google_translate.translate_and_align(
                    english_text,
                    round_robin=round_robin,
                    progress_callback=progress_callback,
                )
            except GoogleTranslateServiceError as gt_err:
                try:
                    doc = self.ollama.translate_and_align(
                        english_text,
                        round_robin=round_robin,
                        progress_callback=progress_callback,
                    )
                    doc.model_used = f"{self.ollama.model_name} (Ollama fallback)"
                    doc.alignment_warnings.append(
                        f"Google Translate unavailable ({gt_err}); translated locally with Ollama."
                    )
                except OllamaServiceError as ol_err:
                    raise GoogleTranslateServiceError(
                        f"{gt_err} Local Ollama fallback also failed: {ol_err}"
                    ) from ol_err
        elif self.provider == "ollama":
            doc = self.ollama.translate_and_align(
                english_text,
                round_robin=round_robin,
                progress_callback=progress_callback,
            )
        elif self.provider == "gemini":
            doc = self.gemini.translate_and_align(
                english_text,
                round_robin=round_robin,
                progress_callback=progress_callback,
            )
        else:
            doc = self.cloudflare.translate_and_align(
                english_text,
                round_robin=round_robin,
                progress_callback=progress_callback,
            )

        return doc

    def explain_in_easy_bangla(
        self,
        selected_bangla: str,
        *,
        bangla_context: str = "",
        english_context: str = "",
        round_robin: bool = True,
    ) -> EasyBanglaExplanation:
        # Easy Bangla explanations stay on Cloudflare when Google Translate is selected
        if self.provider == "gemini":
            return self.gemini.explain_in_easy_bangla(
                selected_bangla,
                bangla_context=bangla_context,
                english_context=english_context,
                round_robin=round_robin,
            )
        if self.provider == "ollama":
            return self.ollama.explain_in_easy_bangla(
                selected_bangla,
                bangla_context=bangla_context,
                english_context=english_context,
                round_robin=round_robin,
            )
        return self.cloudflare.explain_in_easy_bangla(
            selected_bangla,
            bangla_context=bangla_context,
            english_context=english_context,
            round_robin=round_robin,
        )

    def test_api_key(self, key_id: str, provider: str | None = None) -> tuple[bool, str]:
        target_provider = provider
        if target_provider is None:
            rec = next((r for r in self.key_manager.list_keys() if r.key_id == key_id), None)
            target_provider = rec.provider if rec else self.provider
        if target_provider == "gemini":
            return self.gemini.test_api_key(key_id)
        return self.cloudflare.test_api_key(key_id)

    def fetch_cloudflare_models(self, account_id: str = "") -> list[tuple[str, str]]:
        return self.cloudflare.fetch_available_models(account_id=account_id)

    def fetch_ollama_models(self, base_url: str = "") -> list[tuple[str, str]]:
        if base_url.strip():
            self.ollama.set_base_url(base_url)
        return self.ollama.fetch_available_models()

    def fetch_gemini_models(self) -> list[tuple[str, str]]:
        return self.gemini.fetch_available_models()
