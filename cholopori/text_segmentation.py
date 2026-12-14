"""Paragraph and sentence segmentation preserving exact character offsets."""

from __future__ import annotations

from dataclasses import dataclass
import re

_ABBREVIATIONS = {
    "mr",
    "mrs",
    "ms",
    "dr",
    "prof",
    "sr",
    "jr",
    "st",
    "vs",
    "etc",
    "fig",
    "inc",
    "ltd",
    "co",
    "corp",
    "dept",
    "est",
    "vol",
    "no",
    "approx",
    "e.g",
    "i.e",
    "u.s",
    "u.k",
    "a.m",
    "p.m",
}

# Matches a paragraph separator containing at least one newline
_LINE_BREAK_RE = re.compile(r"\r?\n([ \t]*\r?\n)*")


def _is_wrapped_line_continuation(source_text: str, para_start: int, match: re.Match[str]) -> bool:
    """
    Return True when a single newline is a soft PDF/web line wrap inside the same sentence
    rather than a real paragraph or heading break.
    """
    sep = match.group(0)
    if sep.count("\n") != 1:
        return False

    # Find last non-whitespace character before newline
    prev_idx = match.start() - 1
    while prev_idx >= para_start and source_text[prev_idx] in " \t\r":
        prev_idx -= 1
    if prev_idx < para_start:
        return False
    prev_ch = source_text[prev_idx]
    if prev_ch in ".!?:\"'”’)]}":
        return False

    # Find first non-whitespace character after newline
    next_idx = match.end()
    while next_idx < len(source_text) and source_text[next_idx] in " \t\r":
        next_idx += 1
    if next_idx >= len(source_text) or source_text[next_idx] == "\n":
        return False
    next_ch = source_text[next_idx]

    if next_ch.islower() or prev_ch in ",;-–—":
        return True

    # Also merge wrapped prose lines ending in a lowercase word (e.g. "... in\nBangladesh.")
    line_before = source_text[para_start : match.start()].rstrip()
    if len(line_before) >= 25:
        last_word = line_before.split()[-1] if line_before.split() else ""
        if last_word and last_word[0].islower():
            return True

    return False


def _find_paragraph_break(source_text: str, pos: int) -> re.Match[str] | None:
    """Find the next genuine paragraph/line break starting at or after `pos`."""
    search_from = pos
    while search_from < len(source_text):
        match = _LINE_BREAK_RE.search(source_text, search_from)
        if not match:
            return None
        if _is_wrapped_line_continuation(source_text, pos, match):
            search_from = match.end()
            continue
        return match
    return None


@dataclass(frozen=True)
class SourceSentence:
    """An English sentence located inside the source document."""

    segment_id: int
    paragraph_index: int
    sentence_index: int
    text: str
    start: int
    end: int
    trailing_separator: str


def _is_sentence_boundary(text: str, punct_idx: int, paragraph_end: int) -> bool:
    """Return True if punctuation at `punct_idx` ends a sentence."""
    ch = text[punct_idx]
    if ch not in ".!?":
        return False

    # Ellipsis (...) inside a sentence vs end
    if ch == "." and punct_idx + 1 < paragraph_end and text[punct_idx + 1] == ".":
        return False

    # Decimal or version numbers like 3.14
    if (
        ch == "."
        and punct_idx > 0
        and punct_idx + 1 < paragraph_end
        and text[punct_idx - 1].isdigit()
        and text[punct_idx + 1].isdigit()
    ):
        return False

    # Look ahead past optional closing quotes/brackets
    look = punct_idx + 1
    while look < paragraph_end and text[look] in "\"')]}”’":
        look += 1

    if look >= paragraph_end:
        return True

    if not text[look].isspace():
        return False

    # Check common abbreviations before '.'
    if ch == ".":
        word_start = punct_idx - 1
        while word_start >= 0 and (text[word_start].isalpha() or text[word_start] == "."):
            word_start -= 1
        token = text[word_start + 1 : punct_idx].lower()
        if token in _ABBREVIATIONS or (len(token) == 1 and token.isalpha()):
            # Check if next non-space word looks like a lowercase continuation
            nxt = look
            while nxt < paragraph_end and text[nxt].isspace():
                nxt += 1
            if nxt < paragraph_end and text[nxt].islower():
                return False
            # Common titles like "Dr. Smith" shouldn't split before capitalized name
            if token in {"mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st"}:
                return False

    return True


def segment_english_text(source_text: str) -> list[SourceSentence]:
    """
    Split English text into paragraphs and sentences with exact character offsets.

    Preserves paragraph breaks and line breaks so translated Bangla output mirrors
    the original document structure.
    """
    if not source_text or not source_text.strip():
        return []

    sentences: list[SourceSentence] = []
    # Split into line/paragraph chunks while keeping exact separators
    pos = 0
    length = len(source_text)
    para_idx = 0
    seg_id = 1

    while pos < length:
        match = _find_paragraph_break(source_text, pos)
        if match:
            para_end = match.start()
            sep = match.group(0)
            next_pos = match.end()
        else:
            para_end = length
            sep = ""
            next_pos = length

        para_slice = source_text[pos:para_end]
        if para_slice.strip():
            # Split this paragraph into sentences
            sent_idx = 0
            cursor = pos
            # Trim leading whitespace in paragraph
            while cursor < para_end and source_text[cursor].isspace():
                cursor += 1

            scan = cursor
            while scan < para_end:
                if _is_sentence_boundary(source_text, scan, para_end):
                    end_idx = scan + 1
                    while end_idx < para_end and source_text[end_idx] in "\"')]}”’":
                        end_idx += 1

                    sent_text = source_text[cursor:end_idx].strip()
                    if sent_text:
                        actual_start = source_text.find(sent_text, cursor, end_idx)
                        if actual_start == -1:
                            actual_start = cursor
                        actual_end = actual_start + len(sent_text)

                        # Determine whether more sentences remain in this paragraph
                        rem = end_idx
                        while rem < para_end and source_text[rem].isspace():
                            rem += 1
                        is_last_in_para = rem >= para_end
                        trailing = sep if is_last_in_para else " "

                        sentences.append(
                            SourceSentence(
                                segment_id=seg_id,
                                paragraph_index=para_idx,
                                sentence_index=sent_idx,
                                text=sent_text,
                                start=actual_start,
                                end=actual_end,
                                trailing_separator=trailing,
                            )
                        )
                        seg_id += 1
                        sent_idx += 1

                    cursor = end_idx
                    while cursor < para_end and source_text[cursor].isspace():
                        cursor += 1
                    scan = cursor
                else:
                    scan += 1

            # Remainder of paragraph without terminal punctuation
            if cursor < para_end:
                tail = source_text[cursor:para_end].strip()
                if tail:
                    actual_start = source_text.find(tail, cursor, para_end)
                    if actual_start == -1:
                        actual_start = cursor
                    actual_end = actual_start + len(tail)
                    sentences.append(
                        SourceSentence(
                            segment_id=seg_id,
                            paragraph_index=para_idx,
                            sentence_index=sent_idx,
                            text=tail,
                            start=actual_start,
                            end=actual_end,
                            trailing_separator=sep,
                        )
                    )
                    seg_id += 1
            elif sentences and sentences[-1].paragraph_index == para_idx and sep:
                # Ensure the last sentence of this paragraph carries the paragraph separator
                last = sentences[-1]
                sentences[-1] = SourceSentence(
                    segment_id=last.segment_id,
                    paragraph_index=last.paragraph_index,
                    sentence_index=last.sentence_index,
                    text=last.text,
                    start=last.start,
                    end=last.end,
                    trailing_separator=sep,
                )

            para_idx += 1
        elif sentences and sep:
            # Blank lines between paragraphs: preserve extra newlines on previous sentence
            last = sentences[-1]
            sentences[-1] = SourceSentence(
                segment_id=last.segment_id,
                paragraph_index=last.paragraph_index,
                sentence_index=last.sentence_index,
                text=last.text,
                start=last.start,
                end=last.end,
                trailing_separator=last.trailing_separator + sep,
            )

        pos = next_pos

    return sentences
