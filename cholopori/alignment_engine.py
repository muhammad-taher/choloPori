"""Word and phrase alignment resolver and instant Read Mode hover lookup engine."""

from __future__ import annotations

import bisect
import re
from typing import Iterable

from cholopori.models import (
    GeminiSentenceTranslationSchema,
    HighlightMatch,
    SentenceSegment,
    TranslationDocument,
    WordAlignment,
)
from cholopori.text_segmentation import SourceSentence

_EN_PUNCT_STRIP = " \t\n\r\"'.,!?;:()[]{}“”‘’—–-"
_BN_PUNCT_STRIP = " \t\n\r\"'.,!?;:()[]{}“”‘’—–-।॥\u200b\u200c\u200d\ufeff"

_BN_COMMON_SUFFIXES = (
    "গুলোর", "গুলো", "গুল", "দেরকে", "দের", "েরই", "তেই", "কেউ",
    "য়ের", "য়ে", "ের", "তে", "কে", "রা", "টা", "টি", "য়", "ে", "র",
)


def _clean_bn_token(text: str) -> str:
    return text.replace("\u200b", "").replace("\ufeff", "").strip(_BN_PUNCT_STRIP)


def _bn_stem(word: str) -> str:
    w = _clean_bn_token(word)
    for suf in _BN_COMMON_SUFFIXES:
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def _score_bangla_phrase_for_meanings(bn_phrase: str, meanings: list[str]) -> float:
    """
    Score how strongly `bn_phrase` matches any of the candidate Bangla meanings
    of a hovered English word (handling Bangla suffixes and zero-width chars).
    """
    if not bn_phrase or not meanings:
        return 0.0

    clean_phrase = bn_phrase.replace("\u200b", "").replace("\ufeff", "")
    bn_tokens = [_clean_bn_token(tok) for tok in clean_phrase.split()]
    bn_tokens = [t for t in bn_tokens if t]
    if not bn_tokens:
        return 0.0
    bn_stems = [_bn_stem(t) for t in bn_tokens]

    best = 0.0
    for idx, raw_meaning in enumerate(meanings):
        # Primary Google Translate meaning gets slight priority over secondary synonyms
        rank_weight = 1.0 if idx == 0 else 0.85
        m_clean = _clean_bn_token(raw_meaning)
        if not m_clean:
            continue

        # Multi-word exact phrase substring match
        if " " in m_clean and m_clean in clean_phrase:
            best = max(best, 1.0 * rank_weight)

        for sub in m_clean.split():
            sub_clean = _clean_bn_token(sub)
            if len(sub_clean) < 2:
                continue
            sub_stem = _bn_stem(sub_clean)

            for tok, tok_stem in zip(bn_tokens, bn_stems):
                if sub_clean == tok:
                    best = max(best, 1.0 * rank_weight)
                elif len(sub_stem) >= 2 and sub_stem == tok_stem:
                    best = max(best, 0.92 * rank_weight)
                elif len(sub_stem) >= 3 and len(tok_stem) >= 3 and (
                    sub_stem in tok_stem or tok_stem in sub_stem
                ):
                    best = max(best, 0.85 * rank_weight)
                elif len(sub_stem) >= 4 and len(tok_stem) >= 4:
                    # Common prefix check for inflected Bangla forms (e.g. বৃষ্টি / বৃষ্টির)
                    prefix_len = 0
                    for a, b in zip(sub_stem, tok_stem):
                        if a == b:
                            prefix_len += 1
                        else:
                            break
                    if prefix_len >= 4 and prefix_len / min(len(sub_stem), len(tok_stem)) >= 0.7:
                        best = max(best, 0.78 * rank_weight)
    return best

# Word characters for English hover detection (supports hyphenated/apostrophe words like don't, well-known)
_EN_WORD_CHAR_RE = re.compile(r"[A-Za-z0-9'\u2019-]")

# Phrase boundary punctuation (commas, semicolons, colons, dashes, sentence-enders, brackets)
# Excludes hyphens inside words (e.g. well-crafted) and punctuation between digits (1,000 / 10:30 / 3.14)
_EN_PHRASE_SPLIT_RE = re.compile(
    r"(?<!\d)[,;:.!?](?!\d)|[—–()\[\]]|\s+-\s+"
)
_BN_PHRASE_SPLIT_RE = re.compile(
    r"(?<!\d)[,;:.!?।॥](?!\d)|[—–()\[\]]|\s+-\s+"
)


_EN_ABBREVS = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc",
    "fig", "inc", "ltd", "co", "corp", "dept", "est", "vol", "no",
    "approx", "e.g", "i.e", "u.s", "u.k", "a.m", "p.m",
}


def _is_abbreviation_dot(text: str, dot_idx: int) -> bool:
    if dot_idx < 0 or dot_idx >= len(text) or text[dot_idx] != ".":
        return False
    # Ellipsis (...)
    if (dot_idx + 1 < len(text) and text[dot_idx + 1] == ".") or (
        dot_idx > 0 and text[dot_idx - 1] == "."
    ):
        return False
    word_start = dot_idx - 1
    while word_start >= 0 and (text[word_start].isalpha() or text[word_start] == "."):
        word_start -= 1
    token = text[word_start + 1 : dot_idx].lower()
    return token in _EN_ABBREVS or (len(token) == 1 and token.isalpha())


def split_into_phrases(text: str, *, is_english: bool = True) -> list[tuple[int, int]]:
    """
    Split a sentence into punctuation-delimited phrase spans [(start, end), ...].

    Phrases are separated by commas, semicolons, colons, dashes, parentheses,
    and terminal punctuation (., !, ?, ।, ॥) while keeping numbers like 1,000 / 3.14,
    abbreviations like Dr. / U.S., and hyphenated words intact.
    """
    if not text or not text.strip():
        return []

    splitter = _EN_PHRASE_SPLIT_RE if is_english else _BN_PHRASE_SPLIT_RE
    spans: list[tuple[int, int]] = []
    pos = 0
    length = len(text)

    for match in splitter.finditer(text):
        if is_english and match.group(0) == "." and _is_abbreviation_dot(text, match.start()):
            continue
        seg_start = pos
        seg_end = match.start()
        # Trim whitespace & edge quotes/punctuation from phrase bounds
        while seg_start < seg_end and text[seg_start].isspace():
            seg_start += 1
        while seg_end > seg_start and text[seg_end - 1].isspace():
            seg_end -= 1
        if seg_end > seg_start:
            chunk = text[seg_start:seg_end]
            # Keep only chunks that contain at least one alphanumeric / Bengali character
            if any(ch.isalnum() or ("\u0980" <= ch <= "\u09FF") for ch in chunk):
                spans.append((seg_start, seg_end))
        pos = match.end()

    # Trailing remainder after last punctuation
    if pos < length:
        seg_start = pos
        seg_end = length
        while seg_start < seg_end and text[seg_start].isspace():
            seg_start += 1
        while seg_end > seg_start and text[seg_end - 1].isspace():
            seg_end -= 1
        if seg_end > seg_start:
            chunk = text[seg_start:seg_end]
            if any(ch.isalnum() or ("\u0980" <= ch <= "\u09FF") for ch in chunk):
                spans.append((seg_start, seg_end))

    if not spans:
        s = 0
        e = length
        while s < e and text[s].isspace():
            s += 1
        while e > s and text[e - 1].isspace():
            e -= 1
        return [(s, e)] if e > s else []
    return spans


def _strip_edge_punct(text: str, punct_chars: str) -> str:
    return text.strip(punct_chars)


def _is_word_boundary(text: str, start: int, end: int, is_english: bool = True) -> bool:
    """Check if span [start, end) starts and ends on natural word boundaries."""
    if is_english:
        left_ok = start == 0 or not (text[start - 1].isalnum())
        right_ok = end == len(text) or not (text[end].isalnum())
        return left_ok and right_ok
    else:
        # For Bangla, boundary means whitespace or punctuation (avoid splitting inside a word/matra)
        left_ok = start == 0 or text[start - 1].isspace() or text[start - 1] in _BN_PUNCT_STRIP
        right_ok = end == len(text) or text[end].isspace() or text[end] in _BN_PUNCT_STRIP
        return left_ok and right_ok


def _expand_bangla_word_bounds(text: str, start: int, end: int) -> tuple[int, int]:
    """Expand a Bangla match to full Bangla word boundaries so matras/suffixes aren't clipped."""
    while start > 0 and not text[start - 1].isspace() and text[start - 1] not in _BN_PUNCT_STRIP:
        start -= 1
    while end < len(text) and not text[end].isspace() and text[end] not in _BN_PUNCT_STRIP:
        end += 1
    return start, end


def _find_whitespace_flexible_span(
    haystack: str,
    needle: str,
    used_spans: list[tuple[int, int]],
    *,
    case_fold: bool,
    is_english: bool,
) -> tuple[int, int] | None:
    """Match multi-word needles across line wraps / irregular whitespace."""
    tokens = needle.split()
    if len(tokens) < 2:
        return None
    pattern = r"\s+".join(re.escape(tok) for tok in tokens)
    flags = re.IGNORECASE if (case_fold and is_english) else 0
    for m in re.finditer(pattern, haystack, flags=flags):
        s, e = m.start(), m.end()
        if not _is_word_boundary(haystack, s, e, is_english=is_english):
            continue
        if any(s < ue and e > us for us, ue in used_spans):
            continue
        return s, e
    return None


def _find_span_with_cursor(
    haystack: str,
    needle: str,
    used_spans: list[tuple[int, int]],
    *,
    is_english: bool,
) -> tuple[int, int] | None:
    """
    Find the best matching span for `needle` in `haystack`.

    Avoids reusing already-matched spans when duplicate words exist in the same sentence,
    so repeated words like "the" or "করে" align in order.
    """
    if not haystack or not needle:
        return None

    punct = _EN_PUNCT_STRIP if is_english else _BN_PUNCT_STRIP
    candidates = [needle.strip(), _strip_edge_punct(needle, punct)]
    seen_candidates: list[str] = []
    for c in candidates:
        if c and c not in seen_candidates:
            seen_candidates.append(c)

    def overlaps_used(s: int, e: int) -> bool:
        for us, ue in used_spans:
            if s < ue and e > us:
                return True
        return False

    # Pass 1: exact boundary-aware unused match
    # Pass 2: case-insensitive (English) boundary-aware unused match
    # Pass 3: substring unused match (expanding Bangla root hits to full word bounds)
    # Pass 4: boundary-aware match even if overlapping (for multi-word phrases sharing a word)
    search_modes = [
        (False, True, True),
        (True, True, True),
        (True, False, True),
        (True, True, False),
    ]

    hay_lower = haystack.lower() if is_english else haystack

    for case_fold, require_boundary, avoid_used in search_modes:
        target_hay = hay_lower if case_fold else haystack
        for cand in seen_candidates:
            target_cand = cand.lower() if (case_fold and is_english) else cand
            if not target_cand:
                continue
            start_at = 0
            while True:
                idx = target_hay.find(target_cand, start_at)
                if idx == -1:
                    break
                end_idx = idx + len(target_cand)
                if not is_english and not require_boundary:
                    # Expand partial Bangla word/root match to full word bounds when safe
                    if len(target_cand) >= 2:
                        exp_s, exp_e = _expand_bangla_word_bounds(haystack, idx, end_idx)
                        if not avoid_used or not overlaps_used(exp_s, exp_e):
                            return exp_s, exp_e
                boundary_ok = not require_boundary or _is_word_boundary(
                    haystack, idx, end_idx, is_english=is_english
                )
                used_ok = not avoid_used or not overlaps_used(idx, end_idx)
                if boundary_ok and used_ok:
                    return idx, end_idx
                start_at = idx + 1

            # Handle wrapped lines / newlines inside multi-word English or Bangla phrases
            if " " in cand and require_boundary and avoid_used:
                flex = _find_whitespace_flexible_span(
                    haystack, cand, used_spans, case_fold=case_fold, is_english=is_english
                )
                if flex is not None:
                    return flex

    # Bangla root fallback: if model output has a slightly different Bangla suffix (e.g. 'বাংলাদেশ' vs 'বাংলাদেশে')
    if not is_english:
        for cand in seen_candidates:
            if " " in cand or len(cand) < 4:
                continue
            for stem_len in range(len(cand) - 1, 2, -1):
                stem = cand[:stem_len]
                start_at = 0
                while True:
                    idx = haystack.find(stem, start_at)
                    if idx == -1:
                        break
                    if idx == 0 or haystack[idx - 1].isspace() or haystack[idx - 1] in _BN_PUNCT_STRIP:
                        exp_s, exp_e = _expand_bangla_word_bounds(haystack, idx, idx + len(stem))
                        if not overlaps_used(exp_s, exp_e):
                            return exp_s, exp_e
                    start_at = idx + 1

    return None


def build_aligned_document(
    source_text: str,
    source_sentences: list[SourceSentence],
    translated_items: list[GeminiSentenceTranslationSchema],
    model_used: str = "",
) -> TranslationDocument:
    """
    Assemble the full Bangla translation and resolve exact character offsets
    for all sentences and word/phrase alignments.
    """
    by_id: dict[int, GeminiSentenceTranslationSchema] = {item.id: item for item in translated_items}
    warnings: list[str] = []
    segments: list[SentenceSegment] = []
    bangla_parts: list[str] = []
    bn_cursor = 0

    for idx, src in enumerate(source_sentences):
        translated_item = by_id.get(src.segment_id)
        if translated_item is None and idx < len(translated_items):
            # Positional fallback if model renumbered IDs
            translated_item = translated_items[idx]
            warnings.append(f"Sentence {src.segment_id} matched positionally.")

        bn_sentence = (translated_item.bn_text if translated_item else "").strip()
        if not bn_sentence:
            bn_sentence = src.text  # Safe fallback so no paragraph disappears
            warnings.append(f"Missing translation for sentence {src.segment_id}; kept source text.")

        bn_start = bn_cursor
        bn_end = bn_start + len(bn_sentence)

        bangla_parts.append(bn_sentence)
        bn_cursor = bn_end

        if idx < len(source_sentences) - 1:
            sep = src.trailing_separator if src.trailing_separator else " "
            bangla_parts.append(sep)
            bn_cursor += len(sep)

        # Resolve word/phrase alignments within this sentence
        resolved_alignments: list[WordAlignment] = []
        used_en_spans: list[tuple[int, int]] = []
        used_bn_spans: list[tuple[int, int]] = []

        if translated_item and translated_item.alignments:
            # Resolve single-word pairs before multi-word phrases (stable sort preserves duplicate order)
            ordered_pairs = sorted(
                translated_item.alignments,
                key=lambda p: len(p.en_phrase.split()),
            )
            for pair in ordered_pairs:
                en_phrase = pair.en_phrase.strip()
                bn_phrase = pair.bn_phrase.strip()
                if not en_phrase or not bn_phrase:
                    continue

                en_local = _find_span_with_cursor(
                    src.text, en_phrase, used_en_spans, is_english=True
                )
                bn_local = _find_span_with_cursor(
                    bn_sentence, bn_phrase, used_bn_spans, is_english=False
                )
                if en_local is None or bn_local is None:
                    continue

                used_en_spans.append(en_local)
                used_bn_spans.append(bn_local)
                resolved_alignments.append(
                    WordAlignment(
                        en_text=src.text[en_local[0] : en_local[1]],
                        en_start=src.start + en_local[0],
                        en_end=src.start + en_local[1],
                        bn_text=bn_sentence[bn_local[0] : bn_local[1]],
                        bn_start=bn_start + bn_local[0],
                        bn_end=bn_start + bn_local[1],
                        confidence=1.0,
                    )
                )

        segments.append(
            SentenceSegment(
                segment_id=src.segment_id,
                paragraph_index=src.paragraph_index,
                sentence_index=src.sentence_index,
                en_text=src.text,
                en_start=src.start,
                en_end=src.end,
                bn_text=bn_sentence,
                bn_start=bn_start,
                bn_end=bn_end,
                alignments=resolved_alignments,
            )
        )

    full_bangla = "".join(bangla_parts)
    return TranslationDocument(
        source_text=source_text,
        translated_text=full_bangla,
        segments=segments,
        model_used=model_used,
        alignment_warnings=warnings,
    )


def extract_english_word_bounds(text: str, char_pos: int) -> tuple[int, int] | None:
    """Return [start, end) character bounds of the English word at `char_pos`, or None."""
    if not text or char_pos < 0 or char_pos >= len(text):
        return None

    ch = text[char_pos]
    if not _EN_WORD_CHAR_RE.match(ch):
        return None

    start = char_pos
    while start > 0 and _EN_WORD_CHAR_RE.match(text[start - 1]):
        start -= 1

    end = char_pos + 1
    while end < len(text) and _EN_WORD_CHAR_RE.match(text[end]):
        end += 1

    # Strip leading/trailing hyphens or apostrophes so quotes don't stick
    while start < end and text[start] in "-'\u2019":
        start += 1
    while end > start and text[end - 1] in "-'\u2019":
        end -= 1

    if start >= end:
        return None
    return start, end


class AlignmentLookupIndex:
    """Fast O(log N) lookup index for synchronized Read Mode hover highlighting."""

    def __init__(self, document: TranslationDocument | None) -> None:
        self.document = document
        self._segments: list[SentenceSegment] = []
        self._seg_starts: list[int] = []
        if document and document.segments:
            self._segments = sorted(document.segments, key=lambda s: s.en_start)
            self._seg_starts = [s.en_start for s in self._segments]

    def is_ready(self) -> bool:
        return bool(self._segments)

    def _find_segment(self, char_pos: int) -> SentenceSegment | None:
        if not self._segments:
            return None
        idx = bisect.bisect_right(self._seg_starts, char_pos) - 1
        if idx < 0:
            return None
        seg = self._segments[idx]
        if seg.en_start <= char_pos < seg.en_end:
            return seg
        return None

    def lookup_at_english_pos(
        self,
        source_text: str,
        char_pos: int,
        *,
        word_meanings: list[str] | None = None,
    ) -> HighlightMatch | None:
        """
        Resolve the English word under `char_pos` to its corresponding punctuation-delimited
        Bangla phrase within the aligned sentence.

        Priority for choosing the exact Bangla phrase when a sentence has multiple phrases:
        1. Direct Bangla meaning match (from Google Translate word lookup) — handles
           mismatched commas and reordered clauses accurately.
        2. Existing LLM word/phrase alignment vote (if present on the segment).
        3. Character-offset proportion (far more accurate than raw phrase-count ratio
           when one clause is short like 'However,' or 'nuance,').
        """
        word_bounds = extract_english_word_bounds(source_text, char_pos)
        if word_bounds is None:
            return None

        word_start, word_end = word_bounds
        segment = self._find_segment(char_pos)
        if segment is None:
            # Check edge case where word_start is inside a segment
            segment = self._find_segment(word_start)
        if segment is None:
            return None

        en_phrases = split_into_phrases(segment.en_text, is_english=True)
        bn_phrases = split_into_phrases(segment.bn_text, is_english=False)

        rel_word_start = max(0, word_start - segment.en_start)
        rel_word_end = min(len(segment.en_text), word_end - segment.en_start)
        rel_word_mid = (rel_word_start + rel_word_end) / 2.0

        # Locate the English phrase containing the hovered word
        en_local_start, en_local_end = rel_word_start, rel_word_end
        if en_phrases:
            matched_idx = -1
            for idx, (ps, pe) in enumerate(en_phrases):
                if ps <= rel_word_start < pe or ps < rel_word_end <= pe:
                    matched_idx = idx
                    break
            if matched_idx == -1:
                matched_idx = min(
                    range(len(en_phrases)),
                    key=lambda idx: abs(((en_phrases[idx][0] + en_phrases[idx][1]) / 2.0) - rel_word_mid),
                )
            en_local_start, en_local_end = en_phrases[matched_idx]

        # Resolve the matching punctuation-delimited Bangla phrase
        if bn_phrases and len(bn_phrases) > 1:
            chosen_idx: int | None = None

            # 1. Direct Bangla meaning match (from Google Translate lookup)
            if word_meanings:
                best_score = 0.0
                best_idx = -1
                for j, (bs, be) in enumerate(bn_phrases):
                    sc = _score_bangla_phrase_for_meanings(segment.bn_text[bs:be], word_meanings)
                    if sc > best_score:
                        best_score = sc
                        best_idx = j
                if best_score >= 0.75 and best_idx >= 0:
                    chosen_idx = best_idx

            # 2. Existing LLM alignment vote for the hovered word (or its English phrase)
            if chosen_idx is None and segment.alignments:
                overlapping_word = [
                    a
                    for a in segment.alignments
                    if a.en_start < word_end and a.en_end > word_start and a.bn_end > a.bn_start
                ]
                if overlapping_word:
                    a = overlapping_word[0]
                    rel_bn_mid = ((a.bn_start + a.bn_end) / 2.0) - segment.bn_start
                    chosen_idx = min(
                        range(len(bn_phrases)),
                        key=lambda j: (
                            0 if bn_phrases[j][0] <= rel_bn_mid <= bn_phrases[j][1] else 1,
                            abs(((bn_phrases[j][0] + bn_phrases[j][1]) / 2.0) - rel_bn_mid),
                        ),
                    )
                else:
                    en_p_abs_s = segment.en_start + en_local_start
                    en_p_abs_e = segment.en_start + en_local_end
                    votes = [0] * len(bn_phrases)
                    for a in segment.alignments:
                        if a.en_start < en_p_abs_e and a.en_end > en_p_abs_s and a.bn_end > a.bn_start:
                            rel_bn_mid = ((a.bn_start + a.bn_end) / 2.0) - segment.bn_start
                            for j, (bs, be) in enumerate(bn_phrases):
                                if bs <= rel_bn_mid <= be:
                                    votes[j] += 1
                                    break
                    if max(votes) > 0:
                        chosen_idx = votes.index(max(votes))

            # 3. Character-position proportion fallback (respects actual clause lengths)
            if chosen_idx is None:
                en_len = max(1, len(segment.en_text))
                bn_len = max(1, len(segment.bn_text))
                target_bn_pos = (rel_word_mid / en_len) * bn_len
                chosen_idx = min(
                    range(len(bn_phrases)),
                    key=lambda j: (
                        0 if bn_phrases[j][0] <= target_bn_pos <= bn_phrases[j][1] else 1,
                        abs(((bn_phrases[j][0] + bn_phrases[j][1]) / 2.0) - target_bn_pos),
                    ),
                )

            bn_local_s, bn_local_e = bn_phrases[chosen_idx]
            bn_start = segment.bn_start + bn_local_s
            bn_end = segment.bn_start + bn_local_e
            bn_matched = segment.bn_text[bn_local_s:bn_local_e]
        else:
            bn_start = segment.bn_start
            bn_end = segment.bn_end
            bn_matched = segment.bn_text

        return HighlightMatch(
            en_word_start=word_start,
            en_word_end=word_end,
            en_phrase_start=segment.en_start + en_local_start,
            en_phrase_end=segment.en_start + en_local_end,
            bn_start=bn_start,
            bn_end=bn_end,
            en_matched_text=source_text[word_start:word_end],
            bn_matched_text=bn_matched,
            is_sentence_fallback=False,
            segment=segment,
        )

    def find_sentence_at_bangla_pos(self, bn_pos: int) -> SentenceSegment | None:
        """Find the SentenceSegment containing a Bangla character offset (for context in Easy Bangla)."""
        for seg in self._segments:
            if seg.bn_start <= bn_pos <= seg.bn_end:
                return seg
        return None


def python_index_to_utf16_offset(text: str, py_index: int) -> int:
    """Convert Python codepoint index to Qt UTF-16 code unit offset (safe for non-BMP chars)."""
    if py_index <= 0:
        return 0
    prefix = text[:py_index]
    return len(prefix.encode("utf-16-le")) // 2


def utf16_offset_to_python_index(text: str, utf16_pos: int) -> int:
    """Convert Qt UTF-16 code unit offset to Python codepoint index."""
    if utf16_pos <= 0:
        return 0
    if len(text) == len(text.encode("utf-16-le")) // 2:
        # Fast path: all characters are BMP (true for almost all English + Bangla text)
        return min(utf16_pos, len(text))
    acc = 0
    for idx, ch in enumerate(text):
        if acc >= utf16_pos:
            return idx
        acc += 2 if ord(ch) > 0xFFFF else 1
    return len(text)
