"""Cloudflare Workers AI service for free-tier open-source Bangla translation & explanations."""

from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

import requests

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
from cholopori.api_key_manager import ApiKeyManager, redact_secrets
from cholopori.config import DEFAULT_CLOUDFLARE_MODEL
from cholopori.models import (
    DifficultWordItem,
    EasyBanglaExplanation,
    GeminiEasyBanglaResponseSchema,
    GeminiSentenceTranslationSchema,
    GeminiTranslationResponseSchema,
    TranslationDocument,
)
from cholopori.text_segmentation import segment_english_text

_CF_API_BASE = "https://api.cloudflare.com/client/v4/accounts"

HttpPostFn = Callable[[str, dict[str, str], dict[str, Any], float], requests.Response]
HttpGetFn = Callable[[str, dict[str, str], dict[str, Any], float], requests.Response]


class CloudflareServiceError(AIServiceError):
    """User-friendly error raised by CloudflareAIService."""


class CloudflareAIService:
    """Service client for Cloudflare Workers AI free-tier text-generation models."""

    def __init__(
        self,
        key_manager: ApiKeyManager,
        model_name: str = DEFAULT_CLOUDFLARE_MODEL,
        account_id: str = "",
        http_post: HttpPostFn | None = None,
        http_get: HttpGetFn | None = None,
        retry_sleep: Callable[[float], None] | None = None,
        timeout_seconds: float | tuple[float, float] = (15.0, 120.0),
    ) -> None:
        self._key_manager = key_manager
        self.model_name = model_name or DEFAULT_CLOUDFLARE_MODEL
        self.account_id = account_id.strip() or os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
        self._thread_local = threading.local()
        self._http_post: HttpPostFn = http_post or self._default_post
        self._http_get: HttpGetFn = http_get or self._default_get
        self._retry_sleep = retry_sleep or time.sleep
        self._timeout = timeout_seconds

    def _get_session(self) -> requests.Session:
        sess = getattr(self._thread_local, "session", None)
        if sess is None:
            sess = requests.Session()
            self._thread_local.session = sess
        return sess

    def _default_post(
        self, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float
    ) -> requests.Response:
        return self._get_session().post(url, headers=headers, json=payload, timeout=timeout)

    def _default_get(
        self, url: str, headers: dict[str, str], params: dict[str, Any], timeout: float
    ) -> requests.Response:
        return self._get_session().get(url, headers=headers, params=params, timeout=timeout)

    @staticmethod
    def _is_dedicated_translation_model(model_name: str) -> bool:
        return "m2m100" in model_name.lower()

    def set_model(self, model_name: str) -> None:
        """Update the active Cloudflare Workers AI model ID."""
        cleaned = model_name.strip()
        if cleaned:
            self.model_name = cleaned

    def set_account_id(self, account_id: str) -> None:
        """Update the default Cloudflare Account ID."""
        self.account_id = account_id.strip()

    def _resolve_account_id(self, record_account_id: str = "") -> str:
        account = (
            record_account_id.strip()
            or self.account_id
            or os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
        )
        if not account:
            raise CloudflareServiceError(
                "Cloudflare Account ID is missing. Open Settings → AI Provider & Models and enter "
                "your Cloudflare Account ID (found in Cloudflare Dashboard → Workers & Pages / AI)."
            )
        return account

    @staticmethod
    def _extract_error_detail(response: requests.Response) -> str:
        try:
            data = response.json()
        except ValueError:
            return response.text[:400] if response.text else f"HTTP {response.status_code}"

        if isinstance(data, dict):
            errors = data.get("errors")
            if isinstance(errors, list) and errors:
                parts = []
                for err in errors:
                    if isinstance(err, dict):
                        msg = err.get("message") or str(err)
                        code = err.get("code")
                        parts.append(f"[{code}] {msg}" if code else str(msg))
                    else:
                        parts.append(str(err))
                return "; ".join(parts)
            if "error" in data:
                err_obj = data["error"]
                if isinstance(err_obj, dict):
                    return str(err_obj.get("message") or err_obj)
                return str(err_obj)
            if "message" in data:
                return str(data["message"])
        return str(data)[:400]

    def _handle_http_error(self, key_id: str, response: requests.Response) -> None:
        status = response.status_code
        raw_detail = self._extract_error_detail(response)
        safe_detail = redact_secrets(raw_detail, self._key_manager.all_known_secrets())
        lower = safe_detail.lower()

        if status in (401, 403) or "authentication error" in lower or "invalid token" in lower:
            msg = (
                "Invalid or unauthorized Cloudflare API token (or wrong Account ID). "
                "Ensure your token has 'Workers AI: Read' & 'Workers AI: Edit' permissions."
            )
            self._key_manager.mark_invalid(key_id, msg)
            raise CloudflareServiceError(msg)

        if status == 429 or "rate limit" in lower or "quota" in lower or "neurons" in lower:
            retry_header = response.headers.get("Retry-After", "")
            try:
                retry_after = max(5.0, float(retry_header)) if retry_header else extract_retry_seconds(safe_detail, 60.0)
            except ValueError:
                retry_after = extract_retry_seconds(safe_detail, 60.0)
            msg = (
                f"Cloudflare Workers AI daily free quota or rate limit reached. "
                f"Please wait ~{int(retry_after)} seconds before trying again."
            )
            self._key_manager.mark_rate_limited(key_id, retry_after, msg)
            raise CloudflareServiceError(msg)

        if is_transient_server_error(RuntimeError(safe_detail), status_code=status):
            msg = (
                f"Cloudflare Workers AI model '{self.model_name}' is temporarily busy ({status}). "
                "Your API token is fine — please retry in a few seconds or pick another model."
            )
            raise CloudflareServiceError(msg)

        if status == 404 or "no such model" in lower or "not found" in lower:
            msg = (
                f"Cloudflare model '{self.model_name}' was not found or is unavailable for your Account ID. "
                "Select another model or click 'Fetch Live Models' in Settings."
            )
            self._key_manager.mark_error(key_id, msg)
            raise CloudflareServiceError(msg)

        msg = f"Cloudflare Workers AI error ({status}): {safe_detail[:260]}"
        self._key_manager.mark_error(key_id, msg)
        raise CloudflareServiceError(msg)

    def _classify_exception(self, key_id: str, exc: Exception) -> None:
        safe_msg = redact_secrets(str(exc), self._key_manager.all_known_secrets())
        lower = safe_msg.lower()

        if is_transient_server_error(exc):
            raise CloudflareServiceError(
                f"Cloudflare Workers AI is temporarily unavailable for '{self.model_name}'. "
                "Please try again in a few seconds."
            ) from exc

        if isinstance(exc, (requests.Timeout, TimeoutError)) or "timed out" in lower or "timeout" in lower:
            # Do not mark a valid API token as broken just because a large model took too long
            raise CloudflareServiceError(
                f"Cloudflare model '{self.model_name}' timed out before finishing the response. "
                "Try a faster model (such as @cf/meta/m2m100-1.2b, @cf/meta/llama-3.1-8b-instruct-fast, "
                "or Google Translate) or retry with shorter text."
            ) from exc

        if (
            isinstance(exc, (requests.RequestException, OSError))
            or "connect" in lower
            or "network" in lower
        ):
            detail = f"{type(exc).__name__}: {safe_msg[:140]}" if safe_msg else type(exc).__name__
            msg = f"Connection error contacting Cloudflare Workers AI ({detail})."
            self._key_manager.mark_error(key_id, msg)
            raise CloudflareServiceError(msg) from exc

        msg = f"Cloudflare Workers AI request failed: {safe_msg[:260]}"
        self._key_manager.mark_error(key_id, msg)
        raise CloudflareServiceError(msg) from exc

    def _post_chat_completion(
        self,
        key_id: str,
        secret: str,
        account_id: str,
        messages: list[dict[str, str]],
        *,
        model_override: str = "",
        temperature: float = 0.2,
        max_tokens: int = 4096,
    ) -> str:
        """
        Call Cloudflare's OpenAI-compatible chat completions endpoint.

        Note: We intentionally omit `response_format` (`json_schema` / `json_object`)
        because Cloudflare Workers AI's guided decoding causes models like Llama 3.3
        to return HTTP 200 with empty `{"sentences":[]}` or truncated tokens. Prompt-guided
        JSON with strict schema instructions works reliably across all hosted models.
        """
        url = f"{_CF_API_BASE}/{account_id}/ai/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": model_override or self.model_name,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        response = self._send_with_transient_retry(key_id, url, headers, payload)
        if response.status_code == 200:
            return self._extract_completion_text(response)

        self._handle_http_error(key_id, response)
        raise CloudflareServiceError("Cloudflare request failed.")  # unreachable

    def _run_m2m100_translation(
        self,
        key_id: str,
        secret: str,
        account_id: str,
        english_text: str,
    ) -> str:
        """Invoke Cloudflare's native /ai/run/@cf/meta/m2m100-1.2b endpoint."""
        url = f"{_CF_API_BASE}/{account_id}/ai/run/{self.model_name}"
        headers = {
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "text": english_text,
            "source_lang": "english",
            "target_lang": "bengali",
        }
        response = self._send_with_transient_retry(key_id, url, headers, payload)
        if response.status_code != 200:
            self._handle_http_error(key_id, response)

        try:
            data = response.json()
        except ValueError as exc:
            raise CloudflareServiceError("Cloudflare M2M100 returned invalid JSON.") from exc

        result = data.get("result") if isinstance(data, dict) else None
        if isinstance(result, dict):
            translated = str(result.get("translated_text") or "").strip()
            if translated:
                return translated
        raise CloudflareServiceError("Cloudflare M2M100 returned an empty translation.")

    @staticmethod
    def _is_retryable_request_error(exc: Exception) -> bool:
        if is_transient_server_error(exc):
            return True
        return isinstance(
            exc,
            (
                requests.Timeout,
                requests.ConnectionError,
                requests.exceptions.ChunkedEncodingError,
                TimeoutError,
                OSError,
            ),
        )

    def _send_with_transient_retry(
        self,
        key_id: str,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        max_retries: int = 2,
    ) -> requests.Response:
        last_exc: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                response = self._http_post(url, headers, payload, self._timeout)
                if (
                    attempt < max_retries
                    and is_transient_server_error(RuntimeError(), status_code=response.status_code)
                ):
                    self._retry_sleep(1.5 * (attempt + 1))
                    continue
                return response
            except Exception as exc:
                last_exc = exc
                if attempt < max_retries and self._is_retryable_request_error(exc):
                    self._retry_sleep(1.5 * (attempt + 1))
                    continue
                self._classify_exception(key_id, exc)
        assert last_exc is not None
        self._classify_exception(key_id, last_exc)
        raise CloudflareServiceError("Cloudflare request failed.")

    @staticmethod
    def _extract_completion_text(response: requests.Response) -> str:
        try:
            data = response.json()
        except ValueError as exc:
            raise CloudflareServiceError("Cloudflare returned non-JSON response data.") from exc

        if not isinstance(data, dict):
            raise CloudflareServiceError("Unexpected response format from Cloudflare Workers AI.")

        # OpenAI-compatible format
        choices = data.get("choices")
        if isinstance(choices, list) and choices:
            first = choices[0]
            if isinstance(first, dict):
                message = first.get("message")
                if isinstance(message, dict) and message.get("content") is not None:
                    content = message["content"]
                    if isinstance(content, str):
                        return content
                    return json.dumps(content, ensure_ascii=False)
                if isinstance(first.get("text"), str):
                    return first["text"]

        # Native Cloudflare envelope fallback
        result = data.get("result")
        if isinstance(result, dict):
            if result.get("response") is not None:
                resp_val = result["response"]
                return resp_val if isinstance(resp_val, str) else json.dumps(resp_val, ensure_ascii=False)

        raise CloudflareServiceError("Cloudflare Workers AI returned an empty response.")

    def _translate_llm_batch(
        self,
        batch: list[Any],
        all_sentences: list[Any],
        round_robin: bool,
    ) -> list[GeminiSentenceTranslationSchema]:
        record, secret = self._key_manager.select_key(
            round_robin=round_robin, provider="cloudflare"
        )
        account_id = self._resolve_account_id(record.account_id)
        user_prompt = build_translation_user_prompt(
            batch, all_sentences, explicit_json_schema=True
        )

        # Retry once if the model occasionally emits malformed or empty JSON
        batch_items: list[GeminiSentenceTranslationSchema] | None = None
        last_parse_err: AIServiceError | None = None
        for attempt in range(2):
            raw_text = self._post_chat_completion(
                record.key_id,
                secret,
                account_id,
                [
                    {"role": "system", "content": TRANSLATION_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2 if attempt == 0 else 0.1,
                max_tokens=4096,
            )
            try:
                batch_items = parse_translation_response(raw_text)
                break
            except AIServiceError as err:
                last_parse_err = err
                continue

        if batch_items is None:
            assert last_parse_err is not None
            raise last_parse_err

        self._key_manager.mark_success(record.key_id)
        return batch_items

    def _translate_m2m100_sentence(
        self,
        sent: Any,
        round_robin: bool,
    ) -> GeminiSentenceTranslationSchema:
        record, secret = self._key_manager.select_key(
            round_robin=round_robin, provider="cloudflare"
        )
        account_id = self._resolve_account_id(record.account_id)
        bn_text = self._run_m2m100_translation(record.key_id, secret, account_id, sent.text)
        self._key_manager.mark_success(record.key_id)
        return GeminiSentenceTranslationSchema(
            id=sent.segment_id,
            bn_text=bn_text.replace("。", "।"),
            alignments=[],
        )

    def translate_and_align(
        self,
        english_text: str,
        *,
        round_robin: bool = True,
        progress_callback: Callable[[int, int], None] | None = None,
        max_concurrency: int = 3,
    ) -> TranslationDocument:
        """
        Translate English text into structured Bangla using Cloudflare Workers AI.

        Uses parallel workers (up to 4 concurrent requests) and larger batches for
        5-8x faster throughput, and routes M2M100 models to Cloudflare's native
        translation endpoint.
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

        all_translated: list[GeminiSentenceTranslationSchema] = []

        if self._is_dedicated_translation_model(self.model_name):
            total = len(source_sentences)
            if progress_callback:
                progress_callback(0, total)
            ordered_sents: list[GeminiSentenceTranslationSchema | None] = [None] * total
            workers = max(1, min(max_concurrency, total))
            if workers == 1:
                ordered_sents[0] = self._translate_m2m100_sentence(source_sentences[0], round_robin)
                if progress_callback:
                    progress_callback(1, total)
            else:
                completed = 0
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    future_map = {
                        pool.submit(self._translate_m2m100_sentence, sent, round_robin): idx
                        for idx, sent in enumerate(source_sentences)
                    }
                    for fut in as_completed(future_map):
                        idx = future_map[fut]
                        ordered_sents[idx] = fut.result()
                        completed += 1
                        if progress_callback:
                            progress_callback(completed, total)
            all_translated = [item for item in ordered_sents if item is not None]
        else:
            batches = batch_sentences(
                source_sentences,
                max_sentences_per_batch=12,
                max_chars_per_batch=2400,
            )
            total = len(batches)
            if progress_callback:
                progress_callback(0, total)

            ordered_batches: list[list[GeminiSentenceTranslationSchema] | None] = [None] * total
            workers = max(1, min(max_concurrency, total))
            if workers == 1:
                ordered_batches[0] = self._translate_llm_batch(
                    batches[0], source_sentences, round_robin
                )
                if progress_callback:
                    progress_callback(1, total)
            else:
                completed = 0
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    future_map = {
                        pool.submit(
                            self._translate_llm_batch, batch, source_sentences, round_robin
                        ): idx
                        for idx, batch in enumerate(batches)
                    }
                    for fut in as_completed(future_map):
                        idx = future_map[fut]
                        ordered_batches[idx] = fut.result()
                        completed += 1
                        if progress_callback:
                            progress_callback(completed, total)

            for items in ordered_batches:
                if items:
                    all_translated.extend(items)

        doc = build_aligned_document(
            source_text=english_text,
            source_sentences=source_sentences,
            translated_items=all_translated,
            model_used=self.model_name,
        )
        if doc.segments and all(s.bn_text == s.en_text for s in doc.segments):
            raise CloudflareServiceError(
                f"Model '{self.model_name}' did not return Bangla translations. "
                "Please retry or select another model (such as @cf/meta/llama-3.3-70b-instruct-fp8-fast or @cf/google/gemma-3-12b-it)."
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
        """Generate a learner-friendly Easy Bangla explanation using Cloudflare Workers AI."""
        cleaned_selection = selected_bangla.strip()
        if not cleaned_selection:
            raise CloudflareServiceError("Please select a Bangla word, phrase, or sentence first.")

        record, secret = self._key_manager.select_key(
            round_robin=round_robin, provider="cloudflare"
        )
        account_id = self._resolve_account_id(record.account_id)
        user_prompt = build_easy_bangla_user_prompt(
            cleaned_selection,
            bangla_context=bangla_context,
            english_context=english_context,
            explicit_json_schema=True,
        )

        # Dedicated translation models (like m2m100) cannot generate explanations;
        # use the default instruction model for Easy Bangla in that case.
        explain_model = (
            DEFAULT_CLOUDFLARE_MODEL
            if self._is_dedicated_translation_model(self.model_name)
            else self.model_name
        )

        raw_text = self._post_chat_completion(
            record.key_id,
            secret,
            account_id,
            [
                {"role": "system", "content": EASY_BANGLA_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            model_override=explain_model,
            temperature=0.3,
            max_tokens=2048,
        )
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
            model_used=explain_model,
        )

    def test_api_key(self, key_id: str) -> tuple[bool, str]:
        """Verify a Cloudflare API token + Account ID against the selected model."""
        secret = self._key_manager.get_secret_for_key(key_id)
        if not secret:
            msg = "Stored API token secret could not be retrieved."
            self._key_manager.mark_error(key_id, msg)
            return False, msg

        record = next((r for r in self._key_manager.list_keys() if r.key_id == key_id), None)
        try:
            account_id = self._resolve_account_id(record.account_id if record else "")
            if self._is_dedicated_translation_model(self.model_name):
                _ = self._run_m2m100_translation(key_id, secret, account_id, "Hello.")
            else:
                _ = self._post_chat_completion(
                    key_id,
                    secret,
                    account_id,
                    [{"role": "user", "content": "Reply with OK"}],
                    temperature=0.0,
                    max_tokens=16,
                )
            self._key_manager.mark_success(key_id)
            return True, f"Verified working with Cloudflare model {self.model_name}."
        except AIServiceError as err:
            return False, str(err)
        except Exception as exc:
            try:
                self._classify_exception(key_id, exc)
            except AIServiceError as user_err:
                return False, str(user_err)
            return False, "Cloudflare verification failed."

    def fetch_available_models(self, account_id: str = "") -> list[tuple[str, str]]:
        """
        Fetch live Text Generation and Translation models hosted on Cloudflare Workers AI.
        Returns list of (model_id, description).
        """
        record, secret = self._key_manager.select_key(round_robin=False, provider="cloudflare")
        resolved_account = self._resolve_account_id(account_id or record.account_id)
        url = f"{_CF_API_BASE}/{resolved_account}/ai/models/search"
        headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"}

        models: list[tuple[str, str]] = []
        seen: set[str] = set()
        for task_name in ("Text Generation", "Translation"):
            params = {
                "task": task_name,
                "hide_experimental": "true",
                "per_page": 100,
            }
            try:
                response = self._http_get(url, headers, params, 30.0)
            except Exception as exc:
                self._classify_exception(record.key_id, exc)
                raise  # unreachable

            if response.status_code != 200:
                self._handle_http_error(record.key_id, response)

            try:
                data = response.json()
            except ValueError as exc:
                raise CloudflareServiceError("Invalid JSON received from Cloudflare models catalog.") from exc

            results = data.get("result", []) if isinstance(data, dict) else []
            for item in results:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name", "")).strip()
                if not name or name in seen:
                    continue
                seen.add(name)
                desc = str(item.get("description", "")).strip().replace("\n", " ")
                if len(desc) > 85:
                    desc = desc[:82].rstrip() + "..."
                models.append((name, desc or "Cloudflare Workers AI hosted model"))

        models.sort(key=lambda pair: pair[0])
        return models
