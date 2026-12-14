"""Local Ollama service for free, offline English-to-Bangla translation & Easy Bangla explanations."""

from __future__ import annotations

import re
from typing import Any, Callable

import requests

from cholopori.ai_common import (
    AIServiceError,
    EASY_BANGLA_SYSTEM_PROMPT,
    batch_sentences,
    build_easy_bangla_user_prompt,
    parse_easy_bangla_response,
    strip_model_wrappers,
)
from cholopori.alignment_engine import build_aligned_document
from cholopori.config import DEFAULT_OLLAMA_BASE_URL, DEFAULT_OLLAMA_MODEL
from cholopori.models import (
    DifficultWordItem,
    EasyBanglaExplanation,
    GeminiSentenceTranslationSchema,
    TranslationDocument,
)
from cholopori.text_segmentation import SourceSentence, segment_english_text

_OLLAMA_PLAIN_SYSTEM_PROMPT = (
    "You are an expert English-to-Bangla translator. Translate the given English text "
    "into natural, fluent standard Bangla (প্রমিত বাংলা) using Bengali script and Bangla dari (।). "
    "Output ONLY the Bangla translation with no explanations, notes, or English repetition."
)

OllamaHttpPostFn = Callable[[str, dict[str, Any], float | tuple[float, float]], requests.Response]
OllamaHttpGetFn = Callable[[str, float], requests.Response]


class OllamaServiceError(AIServiceError):
    """User-friendly error raised by OllamaAIService."""


class OllamaAIService:
    """Service client for local Ollama models (no API key, 100% offline/free)."""

    def __init__(
        self,
        model_name: str = DEFAULT_OLLAMA_MODEL,
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        http_post: OllamaHttpPostFn | None = None,
        http_get: OllamaHttpGetFn | None = None,
        timeout_seconds: float | tuple[float, float] = (15.0, 300.0),
    ) -> None:
        self.model_name = model_name or DEFAULT_OLLAMA_MODEL
        self.base_url = (base_url or DEFAULT_OLLAMA_BASE_URL).rstrip("/")
        self._session = requests.Session()
        self._http_post: OllamaHttpPostFn = http_post or (
            lambda url, payload, timeout: self._session.post(url, json=payload, timeout=timeout)
        )
        self._http_get: OllamaHttpGetFn = http_get or (
            lambda url, timeout: self._session.get(url, timeout=timeout)
        )
        self._timeout = timeout_seconds

    def set_model(self, model_name: str) -> None:
        cleaned = model_name.strip()
        if cleaned:
            self.model_name = cleaned

    def set_base_url(self, base_url: str) -> None:
        cleaned = base_url.strip().rstrip("/")
        if cleaned:
            self.base_url = cleaned

    def _chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.15,
        json_mode: bool = False,
        num_predict: int = 1024,
    ) -> str:
        url = f"{self.base_url}/api/chat"
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": messages,
            "stream": False,
            "keep_alive": "15m",
            "options": {
                "temperature": temperature,
                "num_predict": num_predict,
            },
        }
        if json_mode:
            payload["format"] = "json"

        try:
            resp = self._http_post(url, payload, self._timeout)
        except requests.ConnectionError as exc:
            raise OllamaServiceError(
                f"Could not connect to local Ollama at {self.base_url}. "
                "Start Ollama ('ollama serve' or open the Ollama app) first."
            ) from exc
        except requests.Timeout as exc:
            raise OllamaServiceError(
                f"Local Ollama timed out waiting for '{self.model_name}'. Try a smaller model or shorter text."
            ) from exc
        except requests.RequestException as exc:
            raise OllamaServiceError(f"Ollama request error: {exc}") from exc

        if resp.status_code == 404:
            raise OllamaServiceError(
                f"Local Ollama model '{self.model_name}' was not found. "
                f"Run 'ollama pull {self.model_name}' or click 'Fetch Local Models' in Settings."
            )
        if resp.status_code != 200:
            raise OllamaServiceError(f"Ollama error ({resp.status_code}): {resp.text[:240]}")

        try:
            data = resp.json()
        except ValueError as exc:
            raise OllamaServiceError("Local Ollama returned invalid JSON.") from exc

        msg = data.get("message") if isinstance(data, dict) else None
        if isinstance(msg, dict) and isinstance(msg.get("content"), str) and msg["content"].strip():
            return msg["content"]
        if isinstance(data, dict) and isinstance(data.get("response"), str) and data["response"].strip():
            return data["response"]
        raise OllamaServiceError("Local Ollama returned an empty response.")

    def _translate_single_sentence(self, text: str) -> str:
        clean = re.sub(r"\s+", " ", text).strip()
        raw = self._chat(
            [
                {"role": "system", "content": _OLLAMA_PLAIN_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Translate the following English sentence into natural Bangla:\n\n{clean}",
                },
            ],
            temperature=0.1,
            json_mode=False,
            num_predict=512,
        )
        cleaned = strip_model_wrappers(raw).replace("。", "।").strip()
        # Strip accidental surrounding quotes if model echoed them
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
            cleaned = cleaned[1:-1].strip()
        return cleaned

    def _translate_batch(self, batch: list[SourceSentence]) -> list[GeminiSentenceTranslationSchema]:
        clean_texts = [re.sub(r"\s+", " ", s.text).strip() for s in batch]
        if len(batch) == 1:
            bn = self._translate_single_sentence(clean_texts[0])
            return [GeminiSentenceTranslationSchema(id=batch[0].segment_id, bn_text=bn, alignments=[])]

        joined = "\n\n".join(clean_texts)
        raw = self._chat(
            [
                {"role": "system", "content": _OLLAMA_PLAIN_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"Translate each of the following {len(batch)} English blocks into natural Bangla. "
                        "Keep one Bangla block per input block separated by a blank line (no numbering):\n\n"
                        f"{joined}"
                    ),
                },
            ],
            temperature=0.1,
            json_mode=False,
            num_predict=1200,
        )
        cleaned = strip_model_wrappers(raw).replace("。", "।").strip()
        parts = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]
        if len(parts) == len(batch):
            return [
                GeminiSentenceTranslationSchema(id=sent.segment_id, bn_text=bn, alignments=[])
                for sent, bn in zip(batch, parts)
            ]

        # Exact 1-by-1 fallback if model merged or split blank lines in this small batch
        return [
            GeminiSentenceTranslationSchema(
                id=sent.segment_id,
                bn_text=self._translate_single_sentence(txt),
                alignments=[],
            )
            for sent, txt in zip(batch, clean_texts)
        ]

    def translate_and_align(
        self,
        english_text: str,
        *,
        round_robin: bool = True,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> TranslationDocument:
        """
        Translate English sentences locally with Ollama using fast plain-text batches
        (avoiding JSON schema stalls on local translation models).
        """
        if not english_text or not english_text.strip():
            return TranslationDocument(
                source_text=english_text,
                translated_text="",
                segments=[],
                model_used=self.model_name,
            )

        source_sentences = segment_english_text(english_text)
        if not source_sentences:
            return TranslationDocument(
                source_text=english_text,
                translated_text="",
                segments=[],
                model_used=self.model_name,
            )

        batches = batch_sentences(source_sentences, max_sentences_per_batch=5, max_chars_per_batch=1100)
        all_translated: list[GeminiSentenceTranslationSchema] = []

        if progress_callback:
            progress_callback(0, len(batches))

        for idx, batch in enumerate(batches, start=1):
            all_translated.extend(self._translate_batch(batch))
            if progress_callback:
                progress_callback(idx, len(batches))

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
        cleaned = selected_bangla.strip()
        if not cleaned:
            raise OllamaServiceError("Please select a Bangla word, phrase, or sentence first.")

        user_prompt = build_easy_bangla_user_prompt(
            cleaned,
            bangla_context=bangla_context,
            english_context=english_context,
            explicit_json_schema=True,
        )
        raw = self._chat(
            [
                {"role": "system", "content": EASY_BANGLA_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.3,
            json_mode=True,
            num_predict=1024,
        )
        parsed = parse_easy_bangla_response(raw)
        return EasyBanglaExplanation(
            selected_text=cleaned,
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

    def fetch_available_models(self) -> list[tuple[str, str]]:
        """Query local Ollama `/api/tags` for installed models."""
        url = f"{self.base_url}/api/tags"
        try:
            resp = self._http_get(url, 10.0)
        except requests.ConnectionError as exc:
            raise OllamaServiceError(
                f"Could not connect to local Ollama at {self.base_url}. Start Ollama first."
            ) from exc
        except requests.RequestException as exc:
            raise OllamaServiceError(f"Failed to query Ollama models: {exc}") from exc

        if resp.status_code != 200:
            raise OllamaServiceError(f"Ollama returned HTTP {resp.status_code}.")

        try:
            data = resp.json()
        except ValueError as exc:
            raise OllamaServiceError("Invalid JSON from Ollama /api/tags.") from exc

        models: list[tuple[str, str]] = []
        for item in data.get("models", []) if isinstance(data, dict) else []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "")).strip()
            if not name:
                continue
            size_bytes = item.get("size")
            if isinstance(size_bytes, (int, float)) and size_bytes > 0:
                gb = size_bytes / (1024 ** 3)
                desc = f"Local Ollama model ({gb:.1f} GB)"
            else:
                desc = "Local Ollama model"
            models.append((name, desc))
        models.sort(key=lambda pair: pair[0])
        return models
