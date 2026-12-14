"""Instant free English-to-Bangla translation service using Google Translate (no API key)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import re
from typing import Any, Callable

import requests

from cholopori.ai_common import AIServiceError, batch_sentences
from cholopori.alignment_engine import build_aligned_document
from cholopori.models import GeminiSentenceTranslationSchema, TranslationDocument
from cholopori.text_segmentation import SourceSentence, segment_english_text

_GT_ENDPOINT = "https://translate.googleapis.com/translate_a/single"

GoogleHttpPostFn = Callable[
    [str, dict[str, Any], dict[str, Any], float | tuple[float, float]],
    requests.Response,
]


class GoogleTranslateServiceError(AIServiceError):
    """User-friendly error raised by GoogleTranslateService."""


class GoogleTranslateService:
    """Fast, free, no-key English-to-Bangla translator with sentence-level alignment."""

    def __init__(
        self,
        http_post: GoogleHttpPostFn | None = None,
        timeout_seconds: float | tuple[float, float] = (4.0, 10.0),
    ) -> None:
        self.model_name = "google-translate"
        self._session = requests.Session()
        self._http_post: GoogleHttpPostFn = http_post or (
            lambda url, params, data, timeout: self._session.post(
                url,
                params=params,
                data=data,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=timeout,
            )
        )
        self._timeout = timeout_seconds

    def _translate_raw(self, text: str) -> str:
        params = {
            "client": "gtx",
            "sl": "en",
            "tl": "bn",
            "dt": "t",
        }
        try:
            response = self._http_post(_GT_ENDPOINT, params, {"q": text}, self._timeout)
        except requests.RequestException as exc:
            raise GoogleTranslateServiceError(
                "Network error while contacting Google Translate. Please check your internet connection."
            ) from exc

        if response.status_code == 429:
            raise GoogleTranslateServiceError(
                "Google Translate temporarily rate-limited requests. Please wait a few seconds or switch to Cloudflare AI."
            )
        if response.status_code != 200:
            raise GoogleTranslateServiceError(
                f"Google Translate returned HTTP {response.status_code}. Please try again."
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise GoogleTranslateServiceError("Google Translate returned invalid response data.") from exc

        if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
            raise GoogleTranslateServiceError("Google Translate returned an unexpected response format.")

        parts: list[str] = []
        for chunk in payload[0]:
            if isinstance(chunk, list) and chunk and isinstance(chunk[0], str):
                parts.append(chunk[0])
        joined = "".join(parts).strip()
        if not joined:
            raise GoogleTranslateServiceError("Google Translate returned an empty translation.")
        return joined

    def _translate_batch(self, batch: list[SourceSentence]) -> list[GeminiSentenceTranslationSchema]:
        clean_texts = [re.sub(r"\s+", " ", s.text).strip() for s in batch]
        if len(batch) == 1:
            bn = self._translate_raw(clean_texts[0])
            return [GeminiSentenceTranslationSchema(id=batch[0].segment_id, bn_text=bn, alignments=[])]

        joined_source = "\n\n".join(clean_texts)
        translated_block = self._translate_raw(joined_source)
        pieces = [p.strip() for p in translated_block.split("\n\n") if p.strip()]

        if len(pieces) == len(batch):
            return [
                GeminiSentenceTranslationSchema(id=sent.segment_id, bn_text=bn, alignments=[])
                for sent, bn in zip(batch, pieces)
            ]

        # Safe parallel fallback if Google Translate altered blank-line boundaries in this batch
        with ThreadPoolExecutor(max_workers=min(4, len(batch))) as pool:
            results = list(pool.map(self._translate_raw, clean_texts))

        return [
            GeminiSentenceTranslationSchema(id=sent.segment_id, bn_text=bn, alignments=[])
            for sent, bn in zip(batch, results)
        ]

    def translate_and_align(
        self,
        english_text: str,
        *,
        round_robin: bool = True,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> TranslationDocument:
        """Translate English text into Bangla rapidly with exact sentence-level offsets."""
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

        batches = batch_sentences(
            source_sentences,
            max_sentences_per_batch=15,
            max_chars_per_batch=2600,
        )
        all_translated: list[GeminiSentenceTranslationSchema] = []

        if len(batches) == 1:
            if progress_callback:
                progress_callback(0, 1)
            all_translated.extend(self._translate_batch(batches[0]))
            if progress_callback:
                progress_callback(1, 1)
        else:
            if progress_callback:
                progress_callback(0, len(batches))
            with ThreadPoolExecutor(max_workers=min(4, len(batches))) as pool:
                batch_results = list(pool.map(self._translate_batch, batches))
            for idx, items in enumerate(batch_results, start=1):
                all_translated.extend(items)
                if progress_callback:
                    progress_callback(idx, len(batches))

        return build_aligned_document(
            source_text=english_text,
            source_sentences=source_sentences,
            translated_items=all_translated,
            model_used=self.model_name,
        )
