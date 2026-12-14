"""Shared prompts, batching, and JSON parsing helpers for CholoPori AI providers."""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from cholopori.models import (
    GeminiEasyBanglaResponseSchema,
    GeminiSentenceTranslationSchema,
    GeminiTranslationResponseSchema,
)
from cholopori.text_segmentation import SourceSentence

_RETRY_DELAY_RE = re.compile(
    r"(?:retry(?:\s+in|\s+after)?\s*[:=]?\s*)(\d+(?:\.\d+)?)\s*s?", re.IGNORECASE
)
_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)

TRANSLATION_SYSTEM_PROMPT = """You are an expert English-to-Bangla literary and editorial translator and linguistic aligner.

Your task is to translate indexed English sentences into natural, accurate, idiomatic, context-aware Bangla, AND provide thorough word/phrase-level alignments between each English sentence and its Bangla translation.

Translation rules:
1. Translate into natural, fluent standard Bangla (প্রমিত বাংলা) suitable for educated editorial readers (like Prothom Alo or The Daily Star editorial quality). Do NOT translate word-for-word mechanically.
2. Always write the translation in Bengali script and use the proper Bangla dari (।) for sentence endings (never CJK '。').
3. Preserve the meaning, tone, punctuation intent, and paragraph context.
4. Keep each sentence's translation mapped to its exact input `id`.

Alignment rules (CRITICAL — user needs EXACT word-to-word hover links):
1. Provide WORD-BY-WORD alignments for EVERY meaningful word in each English sentence (nouns, verbs, adjectives, adverbs, numbers, pronouns, and key prepositions/conjunctions). Aim to align 85-100% of the words in `en_text`.
2. Keep each `en_phrase` as a SINGLE English word (1 word!) paired with its exact Bangla equivalent word (or short 2-word Bangla verb/compound) from `bn_text`.
   Example for "Good books enrich the mind." -> "ভালো বই মনকে সমৃদ্ধ করে।":
   [
     {"en_phrase": "Good", "bn_phrase": "ভালো"},
     {"en_phrase": "books", "bn_phrase": "বই"},
     {"en_phrase": "enrich", "bn_phrase": "সমৃদ্ধ করে"},
     {"en_phrase": "mind", "bn_phrase": "মনকে"}
   ]
3. NEVER group 3 or more unrelated English words into a single alignment entry (for example, do NOT write "is not simply a matter of" -> "শুধুমাত্র একটি বিষয় নয়"; instead align word-by-word: "not" -> "নয়", "simply" -> "শুধুমাত্র", "matter" -> "বিষয়"). Only pair 2-3 English words together if they form an indivisible idiom/phrasal verb (e.g. "take care of" -> "যত্ন নেওয়া").
4. `en_phrase` MUST be an exact substring copied from the English sentence (preserving exact spelling/case).
5. `bn_phrase` MUST be an exact substring copied from your `bn_text` translation (including attached Bangla case endings/suffixes like "মনকে", "বাজারে", "বাংলাদেশের").
6. List alignments in the order the English words appear in the sentence so repeated words align sequentially."""

EASY_BANGLA_SYSTEM_PROMPT = """আপনি একজন ধৈর্যশীল ও দক্ষ ইংরেজি-থেকে-বাংলা শিক্ষক। একজন শিক্ষার্থী ইংরেজি আর্টিকেল পড়ে বাংলা অনুবাদ দেখছে, কিন্তু নির্বাচিত বাংলা অংশটি তার কাছে কঠিন বা অস্পষ্ট মনে হয়েছে।

আপনার কাজ হলো নির্বাচিত বাংলা শব্দ, বাক্যাংশ বা বাক্যটিকে একদম সহজ, স্বাভাবিক, দৈনন্দিন বাংলায় ব্যাখ্যা করা — যাতে ইংরেজি শেখা একজন সাধারণ শিক্ষার্থী সহজেই বুঝতে পারে।

নির্দেশনা:
1. `simple_meaning`: খুব সহজ ও সাবলীল বাংলায় মূল অর্থ লিখুন।
2. `detailed_explanation`: আশেপাশের ইংরেজি ও বাংলা প্রসঙ্গ (context) বিবেচনা করে সহজ ভাষায় বিস্তারিত বুঝিয়ে দিন (কেন এই অর্থ হয়েছে, কোন ভাব বোঝাচ্ছে)। জটিল সাধু বা দুর্বোধ্য শব্দ এড়িয়ে চলুন।
3. `example`: প্রয়োজনে একটি ছোট, দৈনন্দিন জীবনের সহজ উদাহরণ দিন।
4. `difficult_words`: নির্বাচিত অংশে কোনো কঠিন বাংলা বা ইংরেজি শব্দ থাকলে সেগুলোর সহজ অর্থ তালিকাভুক্ত করুন।"""


class AIServiceError(Exception):
    """User-friendly error raised by AI translation/explanation providers."""


def extract_retry_seconds(error_text: str, default: float = 30.0) -> float:
    """Extract suggested retry delay in seconds from provider error text."""
    match = _RETRY_DELAY_RE.search(error_text)
    if match:
        try:
            return max(5.0, float(match.group(1)))
        except ValueError:
            pass
    return default


def is_transient_server_error(exc: Exception, status_code: int | None = None) -> bool:
    """Return True if an exception or HTTP status indicates a transient 5xx overload."""
    code = status_code or getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code in (500, 502, 503, 504):
        return True
    lower = str(exc).lower()
    return any(
        marker in lower
        for marker in (
            "503",
            "502",
            "504",
            "unavailable",
            "high demand",
            "overloaded",
            "temporarily unavailable",
            "internal error",
            "bad gateway",
            "service unavailable",
        )
    )


def strip_model_wrappers(raw_text: str) -> str:
    """Remove reasoning <think> blocks, markdown code fences, and surrounding prose."""
    text = _THINK_BLOCK_RE.sub("", raw_text).strip()
    if "```" in text:
        # Extract content inside the first fenced code block if present
        fence_match = re.search(r"```(?:json)?\s*\n(.*?)\n```", text, re.DOTALL | re.IGNORECASE)
        if fence_match:
            text = fence_match.group(1).strip()
        elif text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()

    # If the model wrapped JSON with leading/trailing commentary, isolate the JSON object/array
    if text and text[0] not in "{[":
        first_obj = text.find("{")
        first_arr = text.find("[")
        if first_obj != -1 and (first_arr == -1 or first_obj < first_arr):
            last_obj = text.rfind("}")
            if last_obj > first_obj:
                return text[first_obj : last_obj + 1].strip()
        elif first_arr != -1:
            last_arr = text.rfind("]")
            if last_arr > first_arr:
                return text[first_arr : last_arr + 1].strip()
    return text


def _extract_bangla_text_field(item: dict) -> str:
    for key in ("bn_text", "bangla", "translation", "translated_text", "bn", "target"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _normalize_bangla_punctuation(items: list[GeminiSentenceTranslationSchema]) -> list[GeminiSentenceTranslationSchema]:
    for sent in items:
        if "。" in sent.bn_text:
            sent.bn_text = sent.bn_text.replace("。", "।")
        for pair in sent.alignments:
            if "。" in pair.bn_phrase:
                pair.bn_phrase = pair.bn_phrase.replace("。", "।")
    return items


def parse_translation_response(raw_text: str) -> list[GeminiSentenceTranslationSchema]:
    """Parse structured translation JSON with tolerant fallback for partial responses."""
    cleaned = strip_model_wrappers(raw_text)
    try:
        parsed = GeminiTranslationResponseSchema.model_validate_json(cleaned)
        non_empty = [s for s in parsed.sentences if s.bn_text and s.bn_text.strip()]
        if non_empty:
            return _normalize_bangla_punctuation(non_empty)
    except (ValidationError, ValueError):
        pass

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise AIServiceError(
            "AI model returned an unreadable translation response. Please try translating again."
        ) from exc

    raw_items: list = []
    if isinstance(data, list):
        raw_items = data
    elif isinstance(data, dict):
        for key in ("sentences", "translations", "items", "results", "data"):
            candidate = data.get(key)
            if isinstance(candidate, list) and candidate:
                raw_items = candidate
                break

    salvaged: list[GeminiSentenceTranslationSchema] = []
    for idx, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            continue
        try:
            validated = GeminiSentenceTranslationSchema.model_validate(item)
            if validated.bn_text.strip():
                salvaged.append(validated)
                continue
        except ValidationError:
            pass

        bn_val = _extract_bangla_text_field(item)
        if bn_val:
            raw_id = item.get("id", idx)
            try:
                sent_id = int(raw_id)
            except (TypeError, ValueError):
                sent_id = idx
            salvaged.append(
                GeminiSentenceTranslationSchema(
                    id=sent_id,
                    bn_text=bn_val,
                    alignments=[],
                )
            )

    if not salvaged:
        raise AIServiceError(
            "The AI model returned an empty or incomplete translation. Please retry or switch models."
        )
    return _normalize_bangla_punctuation(salvaged)


def parse_easy_bangla_response(raw_text: str) -> GeminiEasyBanglaResponseSchema:
    """Parse structured Easy Bangla explanation JSON with plain-text fallback."""
    cleaned = strip_model_wrappers(raw_text)
    try:
        return GeminiEasyBanglaResponseSchema.model_validate_json(cleaned)
    except (ValidationError, ValueError):
        try:
            data = json.loads(cleaned)
            if isinstance(data, dict):
                return GeminiEasyBanglaResponseSchema.model_validate(data)
        except (json.JSONDecodeError, ValidationError):
            pass
        if cleaned:
            return GeminiEasyBanglaResponseSchema(
                simple_meaning=cleaned[:300],
                detailed_explanation=cleaned,
                example="",
                difficult_words=[],
            )
        raise AIServiceError("Could not parse Easy Bangla explanation from the AI response.")


def batch_sentences(
    sentences: list[SourceSentence],
    max_sentences_per_batch: int = 8,
    max_chars_per_batch: int = 1200,
) -> list[list[SourceSentence]]:
    """Group sentences into manageable context-preserving translation batches."""
    batches: list[list[SourceSentence]] = []
    current: list[SourceSentence] = []
    char_count = 0

    for sent in sentences:
        sent_len = len(sent.text)
        if current and (
            len(current) >= max_sentences_per_batch or char_count + sent_len > max_chars_per_batch
        ):
            batches.append(current)
            current = []
            char_count = 0
        current.append(sent)
        char_count += sent_len

    if current:
        batches.append(current)
    return batches


def build_translation_user_prompt(
    batch: list[SourceSentence],
    all_sentences: list[SourceSentence],
    *,
    explicit_json_schema: bool = False,
) -> str:
    """Build the user prompt for a sentence batch with surrounding context."""
    first_id = batch[0].segment_id
    last_id = batch[-1].segment_id
    prev_context = next((s.text for s in all_sentences if s.segment_id == first_id - 1), "")
    next_context = next((s.text for s in all_sentences if s.segment_id == last_id + 1), "")

    payload_sentences = [
        {"id": s.segment_id, "en_text": re.sub(r"\s+", " ", s.text).strip()}
        for s in batch
    ]
    schema_hint = ""
    if explicit_json_schema:
        schema_hint = (
            '\nReturn ONLY valid JSON matching: '
            '{"sentences": [{"id": <int>, "bn_text": "<string>", '
            '"alignments": [{"en_phrase": "<exact English substring>", "bn_phrase": "<exact Bangla substring>"}]}]}\n'
        )

    return (
        "Translate the following indexed English sentences to natural Bangla and provide "
        "accurate word/phrase alignments.\n"
        f"Previous context (for reference only, do not include in output): {prev_context or 'N/A'}\n"
        f"Following context (for reference only, do not include in output): {next_context or 'N/A'}\n"
        f"{schema_hint}\n"
        "Sentences to translate and align (JSON):\n"
        f"{json.dumps(payload_sentences, ensure_ascii=False, indent=2)}"
    )


def build_easy_bangla_user_prompt(
    selected_bangla: str,
    bangla_context: str = "",
    english_context: str = "",
    *,
    explicit_json_schema: bool = False,
) -> str:
    """Build the user prompt for Easy Bangla explanation."""
    schema_hint = ""
    if explicit_json_schema:
        schema_hint = (
            '\nReturn ONLY valid JSON matching: '
            '{"simple_meaning": "<string>", "detailed_explanation": "<string>", '
            '"example": "<string>", "difficult_words": [{"word": "<string>", "meaning": "<string>"}]}\n'
        )

    return (
        f"নির্বাচিত বাংলা অংশ (Selected text): {selected_bangla}\n\n"
        f"আশেপাশের বাংলা প্রসঙ্গ (Bangla context): {bangla_context.strip() or 'N/A'}\n\n"
        f"মূল ইংরেজি প্রসঙ্গ (Original English context): {english_context.strip() or 'N/A'}\n"
        f"{schema_hint}\n"
        "উপরের প্রসঙ্গ অনুযায়ী নির্বাচিত অংশটি একদম সহজ বাংলায় বুঝিয়ে দিন।"
    )
