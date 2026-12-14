"""Modular Gemini API service for structured English-to-Bangla translation and Easy Bangla explanations."""

from __future__ import annotations

import time
from typing import Callable

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from cholopori.ai_common import (
    AIServiceError,
    EASY_BANGLA_SYSTEM_PROMPT,
    TRANSLATION_SYSTEM_PROMPT,
    batch_sentences,
    build_easy_bangla_user_prompt,
    build_translation_user_prompt,
    extract_retry_seconds,
    is_transient_server_error,
    parse_easy_bangla_response,
    parse_translation_response,
)
from cholopori.alignment_engine import build_aligned_document
from cholopori.api_key_manager import ApiKeyError, ApiKeyManager, redact_secrets
from cholopori.config import DEFAULT_GEMINI_MODEL
from cholopori.models import (
    DifficultWordItem,
    EasyBanglaExplanation,
    GeminiEasyBanglaResponseSchema,
    GeminiSentenceTranslationSchema,
    GeminiTranslationResponseSchema,
    TranslationDocument,
)
from cholopori.text_segmentation import segment_english_text


class GeminiServiceError(AIServiceError):
    """User-friendly error raised by GeminiService."""


class GeminiService:
    """Modular wrapper around Google's official `google-genai` SDK."""

    def __init__(
        self,
        key_manager: ApiKeyManager,
        model_name: str = DEFAULT_GEMINI_MODEL,
        client_factory: Callable[[str], genai.Client] | None = None,
        retry_sleep: Callable[[float], None] | None = None,
    ) -> None:
        self._key_manager = key_manager
        self.model_name = model_name or DEFAULT_GEMINI_MODEL
        self._client_factory = client_factory or (lambda api_key: genai.Client(api_key=api_key))
        self._retry_sleep = retry_sleep or time.sleep
        self.cached_live_models: list[tuple[str, str]] = []

    def set_model(self, model_name: str) -> None:
        """Update the active Gemini model name."""
        cleaned = model_name.strip()
        if cleaned:
            self.model_name = cleaned

    def _generate_with_transient_retry(
        self,
        secret: str,
        contents: str,
        config: types.GenerateContentConfig,
        *,
        max_retries: int = 2,
    ):
        """Retry transient 5xx server-overload spikes briefly on the same key."""
        client = self._client_factory(secret)
        last_exc: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                return client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=config,
                )
            except Exception as exc:
                last_exc = exc
                if attempt < max_retries and is_transient_server_error(exc):
                    self._retry_sleep(1.5 * (attempt + 1))
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    def _classify_and_raise(self, key_id: str, exc: Exception) -> None:
        raw_msg = str(exc)
        safe_msg = redact_secrets(raw_msg, self._key_manager.all_known_secrets())
        lower = safe_msg.lower()

        status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)

        if (
            status_code in (401, 403)
            or "api_key_invalid" in lower
            or "api key not valid" in lower
            or "permission_denied" in lower
            or "unauthenticated" in lower
        ):
            msg = "Invalid or unauthorized Gemini API key. Please check this key in Settings."
            self._key_manager.mark_invalid(key_id, msg)
            raise GeminiServiceError(msg) from exc

        if (
            status_code == 429
            or "resource_exhausted" in lower
            or "quota" in lower
            or "rate limit" in lower
            or "too many requests" in lower
        ):
            retry_after = extract_retry_seconds(safe_msg)
            msg = (
                f"Gemini API rate limit or quota reached. Please wait ~{int(retry_after)} seconds "
                "before trying again."
            )
            self._key_manager.mark_rate_limited(key_id, retry_after, msg)
            raise GeminiServiceError(msg) from exc

        if is_transient_server_error(exc):
            # Do not mark the user's API key broken for a Google server-side 503 spike.
            msg = (
                f"Google's '{self.model_name}' model is temporarily experiencing high demand (503). "
                "Your API key is fine — please try again in a few seconds, or switch to Cloudflare "
                "Workers AI (free tier) or another model in Settings → AI Provider & Models."
            )
            raise GeminiServiceError(msg) from exc

        if (
            "connect" in lower
            or "network" in lower
            or "timeout" in lower
            or "name or service not known" in lower
            or "nodename nor servname" in lower
            or isinstance(exc, (OSError, TimeoutError))
        ):
            msg = "Network error while contacting Gemini API. Please check your internet connection."
            self._key_manager.mark_error(key_id, msg)
            raise GeminiServiceError(msg) from exc

        if status_code == 404 or "not found" in lower:
            msg = f"Selected Gemini model '{self.model_name}' was not found or is unavailable for this key."
            self._key_manager.mark_error(key_id, msg)
            raise GeminiServiceError(msg) from exc

        msg = f"Gemini API request failed: {safe_msg[:260]}"
        self._key_manager.mark_error(key_id, msg)
        raise GeminiServiceError(msg) from exc

    def translate_and_align(
        self,
        english_text: str,
        *,
        round_robin: bool = True,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> TranslationDocument:
        """
        Translate English text into structured Bangla with sentence and word/phrase alignments.
        """
        if not english_text or not english_text.strip():
            return TranslationDocument(source_text=english_text, translated_text="", segments=[], model_used=self.model_name)

        source_sentences = segment_english_text(english_text)
        if not source_sentences:
            return TranslationDocument(source_text=english_text, translated_text="", segments=[], model_used=self.model_name)

        batches = batch_sentences(source_sentences, max_sentences_per_batch=10, max_chars_per_batch=1600)
        all_translated: list[GeminiSentenceTranslationSchema] = []

        for batch_idx, batch in enumerate(batches):
            if progress_callback:
                progress_callback(batch_idx, len(batches))

            record, secret = self._key_manager.select_key(round_robin=round_robin, provider="gemini")
            user_prompt = build_translation_user_prompt(batch, source_sentences)

            try:
                response = self._generate_with_transient_retry(
                    secret,
                    user_prompt,
                    types.GenerateContentConfig(
                        system_instruction=TRANSLATION_SYSTEM_PROMPT,
                        temperature=0.2,
                        response_mime_type="application/json",
                        response_schema=GeminiTranslationResponseSchema,
                    ),
                )
                raw_text = response.text or ""
                if not raw_text:
                    raise GeminiServiceError("Gemini returned an empty translation response.")
                batch_items = parse_translation_response(raw_text)
                all_translated.extend(batch_items)
                self._key_manager.mark_success(record.key_id)
            except GeminiServiceError:
                raise
            except AIServiceError as exc:
                raise GeminiServiceError(str(exc)) from exc
            except (genai_errors.APIError, OSError, TimeoutError, RuntimeError) as exc:
                self._classify_and_raise(record.key_id, exc)
            except Exception as exc:
                self._classify_and_raise(record.key_id, exc)

        if progress_callback:
            progress_callback(len(batches), len(batches))

        return build_aligned_document(
            source_text=english_text,
            source_sentences=source_sentences,
            translated_items=all_translated,
            model_used=self.model_name,
        )

    def explain_in_easy_bangla(
        self,
        selected_bangla: str,
        *,
        bangla_context: str = "",
        english_context: str = "",
        round_robin: bool = True,
    ) -> EasyBanglaExplanation:
        """Generate a learner-friendly Easy Bangla explanation for a selected Bangla snippet."""
        cleaned_selection = selected_bangla.strip()
        if not cleaned_selection:
            raise GeminiServiceError("Please select a Bangla word, phrase, or sentence first.")

        record, secret = self._key_manager.select_key(round_robin=round_robin, provider="gemini")
        user_prompt = build_easy_bangla_user_prompt(
            cleaned_selection,
            bangla_context=bangla_context,
            english_context=english_context,
        )

        try:
            response = self._generate_with_transient_retry(
                secret,
                user_prompt,
                types.GenerateContentConfig(
                    system_instruction=EASY_BANGLA_SYSTEM_PROMPT,
                    temperature=0.3,
                    response_mime_type="application/json",
                    response_schema=GeminiEasyBanglaResponseSchema,
                ),
            )
            raw_text = response.text or ""
            if not raw_text:
                raise GeminiServiceError("Gemini returned an empty explanation.")
            parsed = parse_easy_bangla_response(raw_text)
            self._key_manager.mark_success(record.key_id)
            return EasyBanglaExplanation(
                selected_text=cleaned_selection,
                simple_meaning=parsed.simple_meaning.strip(),
                detailed_explanation=parsed.detailed_explanation.strip(),
                example=parsed.example.strip(),
                difficult_words=[
                    DifficultWordItem(word=w.word.strip(), meaning=w.meaning.strip())
                    for w in parsed.difficult_words
                    if w.word.strip() and w.meaning.strip()
                ],
                model_used=self.model_name,
            )
        except GeminiServiceError:
            raise
        except AIServiceError as exc:
            raise GeminiServiceError(str(exc)) from exc
        except Exception as exc:
            self._classify_and_raise(record.key_id, exc)
            raise  # unreachable, satisfies type checker

    def test_api_key(self, key_id: str) -> tuple[bool, str]:
        """Verify a specific API key with a minimal Gemini request."""
        secret = self._key_manager.get_secret_for_key(key_id)
        if not secret:
            msg = "Stored API key secret could not be retrieved."
            self._key_manager.mark_error(key_id, msg)
            return False, msg

        try:
            client = self._client_factory(secret)
            response = client.models.generate_content(
                model=self.model_name,
                contents="Reply with OK",
                config=types.GenerateContentConfig(max_output_tokens=8, temperature=0.0),
            )
            _ = response.text
            self._key_manager.mark_success(key_id)
            return True, f"Verified working with {self.model_name}."
        except Exception as exc:
            try:
                self._classify_and_raise(key_id, exc)
            except GeminiServiceError as user_err:
                return False, str(user_err)
            return False, "Verification failed."

    def fetch_available_models(self) -> list[tuple[str, str]]:
        """
        Fetch all available text/translation Gemini models for the user's API key.
        Returns a list of `(model_id, description)` tuples.
        """
        try:
            record, secret = self._key_manager.select_key(
                round_robin=False, provider="gemini"
            )
        except ApiKeyError as exc:
            if not self._key_manager.list_keys(provider="gemini"):
                raise GeminiServiceError(
                    "Please add a Gemini API key first to fetch available Gemini models."
                ) from exc
            raise

        results: list[tuple[str, str]] = []
        seen: set[str] = set()
        skip_markers = ("embedding", "imagen", "veo", "aqa", "tts", "robotics")

        try:
            client = self._client_factory(secret)
            for model in client.models.list():
                raw_name = str(getattr(model, "name", "") or "").strip()
                if not raw_name:
                    continue
                model_id = raw_name[7:] if raw_name.startswith("models/") else raw_name
                if not model_id or model_id in seen:
                    continue

                actions = (
                    getattr(model, "supported_actions", None)
                    or getattr(model, "supported_generation_methods", None)
                )
                if actions:
                    normalized_actions = [str(a).lower() for a in actions]
                    if "generatecontent" not in normalized_actions:
                        continue

                low_id = model_id.lower()
                if any(marker in low_id for marker in skip_markers):
                    continue

                seen.add(model_id)
                display_name = str(getattr(model, "display_name", "") or "").strip()
                desc_raw = (
                    str(getattr(model, "description", "") or "")
                    .strip()
                    .replace("\n", " ")
                )
                if len(desc_raw) > 80:
                    desc_raw = desc_raw[:77].rstrip() + "..."
                if display_name and desc_raw and display_name.lower() != desc_raw.lower():
                    label = f"{display_name} — {desc_raw}"
                else:
                    label = display_name or desc_raw or model_id
                results.append((model_id, label))
        except GeminiServiceError:
            raise
        except Exception as exc:
            self._classify_and_raise(record.key_id, exc)
            raise  # unreachable

        if not results:
            raise GeminiServiceError(
                "No generateContent-capable Gemini models were returned for this API key."
            )

        self._key_manager.mark_success(record.key_id)
        self.cached_live_models = results
        return results
