"""Tests for paragraph and sentence segmentation."""

from cholopori.text_segmentation import segment_english_text


def test_multi_paragraph_offsets_and_separators():
    text = (
        "First sentence here. Second sentence follows!\n\n"
        "Dr. Smith visited the U.S. yesterday. Water boils at 100.0 degrees."
    )
    segments = segment_english_text(text)
    assert len(segments) == 4

    for seg in segments:
        assert text[seg.start : seg.end] == seg.text

    assert segments[0].paragraph_index == 0
    assert segments[1].paragraph_index == 0
    assert segments[1].trailing_separator == "\n\n"

    assert segments[2].paragraph_index == 1
    assert segments[2].text == "Dr. Smith visited the U.S. yesterday."
    assert segments[3].text == "Water boils at 100.0 degrees."


def test_empty_and_whitespace_only():
    assert segment_english_text("") == []
    assert segment_english_text("   \n\n  ") == []


def test_wrapped_lines_stay_in_same_sentence_while_paragraphs_split():
    text = (
        "Food Security for Informal Workers\n"
        "The problem: Food security is not simply a matter of\n"
        "producing enough rice or keeping markets supplied.\n\n"
        "Introduction: Dengue has become a major public health\n"
        "challenge in Bangladesh."
    )
    segs = segment_english_text(text)
    assert len(segs) == 3
    assert segs[0].text == "Food Security for Informal Workers"
    assert "a matter of\nproducing enough rice" in segs[1].text
    assert "public health\nchallenge in Bangladesh." in segs[2].text
    for seg in segs:
        assert text[seg.start : seg.end] == seg.text
