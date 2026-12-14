"""Tests for English-to-Bangla alignment resolution and instant hover lookup."""

from cholopori.alignment_engine import AlignmentLookupIndex, build_aligned_document
from cholopori.models import GeminiAlignmentPairSchema, GeminiSentenceTranslationSchema
from cholopori.text_segmentation import segment_english_text


def test_build_aligned_document_and_lookup():
    source = (
        "The cat sat on the mat.\n\n"
        "She will take care of the garden."
    )
    src_sentences = segment_english_text(source)
    translated = [
        GeminiSentenceTranslationSchema(
            id=1,
            bn_text="বিড়ালটি মাদুরের উপর বসেছিল।",
            alignments=[
                GeminiAlignmentPairSchema(en_phrase="cat", bn_phrase="বিড়ালটি"),
                GeminiAlignmentPairSchema(en_phrase="mat", bn_phrase="মাদুরের"),
                GeminiAlignmentPairSchema(en_phrase="sat", bn_phrase="বসেছিল"),
            ],
        ),
        GeminiSentenceTranslationSchema(
            id=2,
            bn_text="সে বাগানের যত্ন নেবে।",
            alignments=[
                GeminiAlignmentPairSchema(en_phrase="She", bn_phrase="সে"),
                GeminiAlignmentPairSchema(en_phrase="take care of", bn_phrase="যত্ন নেবে"),
                GeminiAlignmentPairSchema(en_phrase="garden", bn_phrase="বাগানের"),
            ],
        ),
    ]

    doc = build_aligned_document(source, src_sentences, translated, model_used="gemini-2.5-flash")
    assert doc.translated_text == "বিড়ালটি মাদুরের উপর বসেছিল।\n\nসে বাগানের যত্ন নেবে।"
    assert len(doc.segments) == 2

    index = AlignmentLookupIndex(doc)

    # Hover on "cat" -> highlights full sentence 1 Bangla translation
    cat_pos = source.index("cat") + 1
    cat_match = index.lookup_at_english_pos(source, cat_pos)
    assert cat_match is not None
    assert not cat_match.is_sentence_fallback
    assert source[cat_match.en_word_start : cat_match.en_word_end] == "cat"
    assert doc.translated_text[cat_match.bn_start : cat_match.bn_end] == "বিড়ালটি মাদুরের উপর বসেছিল।"

    # Hover on "care" -> highlights full sentence 2 Bangla translation
    care_pos = source.index("care") + 1
    care_match = index.lookup_at_english_pos(source, care_pos)
    assert care_match is not None
    assert not care_match.is_sentence_fallback
    assert source[care_match.en_word_start : care_match.en_word_end] == "care"
    assert doc.translated_text[care_match.bn_start : care_match.bn_end] == "সে বাগানের যত্ন নেবে।"

    # Hover on "will" -> also highlights full sentence 2 Bangla translation
    will_pos = source.index("will") + 1
    will_match = index.lookup_at_english_pos(source, will_pos)
    assert will_match is not None
    assert doc.translated_text[will_match.bn_start : will_match.bn_end] == "সে বাগানের যত্ন নেবে।"

    # Hover on whitespace -> None
    space_pos = source.index(" ")
    assert index.lookup_at_english_pos(source, space_pos) is None


def test_duplicate_words_align_sequentially():
    source = "Read the book on the table."
    src_sentences = segment_english_text(source)
    translated = [
        GeminiSentenceTranslationSchema(
            id=1,
            bn_text="টেবিলের উপর বইটি পড়ো।",
            alignments=[
                GeminiAlignmentPairSchema(en_phrase="the", bn_phrase="বইটি"),
                GeminiAlignmentPairSchema(en_phrase="the", bn_phrase="টেবিলের"),
            ],
        )
    ]
    doc = build_aligned_document(source, src_sentences, translated)
    alignments = doc.segments[0].alignments
    assert len(alignments) == 2
    assert alignments[0].en_start < alignments[1].en_start


def test_wrapped_line_and_bangla_suffix_expansion():
    source = "Dengue has become a major public health\nchallenge in Bangladesh."
    src_sentences = segment_english_text(source)
    assert len(src_sentences) == 1

    translated = [
        GeminiSentenceTranslationSchema(
            id=1,
            bn_text="ডেঙ্গু বাংলাদেশের একটি প্রধান জনস্বাস্থ্য চ্যালেঞ্জ হয়ে উঠেছে।",
            alignments=[
                GeminiAlignmentPairSchema(en_phrase="Dengue", bn_phrase="ডেঙ্গু"),
                GeminiAlignmentPairSchema(en_phrase="public health", bn_phrase="জনস্বাস্থ্য"),
                GeminiAlignmentPairSchema(en_phrase="health challenge", bn_phrase="জনস্বাস্থ্য চ্যালেঞ্জ"),
                # Model emitted root "বাংলাদেশ" while bn_text has "বাংলাদেশের"
                GeminiAlignmentPairSchema(en_phrase="Bangladesh", bn_phrase="বাংলাদেশ"),
            ],
        )
    ]
    doc = build_aligned_document(source, src_sentences, translated)
    index = AlignmentLookupIndex(doc)

    bd_match = index.lookup_at_english_pos(source, source.index("Bangladesh") + 2)
    assert bd_match is not None
    assert not bd_match.is_sentence_fallback
    assert doc.translated_text[bd_match.bn_start : bd_match.bn_end] == (
        "ডেঙ্গু বাংলাদেশের একটি প্রধান জনস্বাস্থ্য চ্যালেঞ্জ হয়ে উঠেছে।"
    )

    health_match = index.lookup_at_english_pos(source, source.index("health") + 2)
    assert health_match is not None
    assert not health_match.is_sentence_fallback
    assert doc.translated_text[health_match.bn_start : health_match.bn_end] == (
        "ডেঙ্গু বাংলাদেশের একটি প্রধান জনস্বাস্থ্য চ্যালেঞ্জ হয়ে উঠেছে।"
    )


def test_punctuation_delimited_phrase_highlighting():
    source = (
        "Every morning before the city wakes up, thousands of readers turn to "
        "well-crafted editorials; meanwhile, others listen to the radio."
    )
    bn_text = (
        "প্রতিদিন সকালে শহর জেগে ওঠার আগে, হাজার হাজার পাঠক সুচিন্তিত সম্পাদকীয়র "
        "দিকে ঝুঁকে পড়েন; এদিকে, অন্যরা রেডিও শোনেন।"
    )
    doc = build_aligned_document(
        source,
        segment_english_text(source),
        [GeminiSentenceTranslationSchema(id=1, bn_text=bn_text, alignments=[])],
    )
    index = AlignmentLookupIndex(doc)

    # Hovering "morning" highlights only the 1st comma-delimited Bangla phrase
    m1 = index.lookup_at_english_pos(source, source.index("morning") + 2)
    assert m1 is not None
    assert doc.translated_text[m1.bn_start : m1.bn_end] == "প্রতিদিন সকালে শহর জেগে ওঠার আগে"

    # Hovering "editorials" highlights only the 2nd clause (between ',' and ';')
    m2 = index.lookup_at_english_pos(source, source.index("editorials") + 2)
    assert m2 is not None
    assert doc.translated_text[m2.bn_start : m2.bn_end] == (
        "হাজার হাজার পাঠক সুচিন্তিত সম্পাদকীয়র দিকে ঝুঁকে পড়েন"
    )

    # Hovering "radio" highlights only the final clause after the last comma
    m3 = index.lookup_at_english_pos(source, source.index("radio") + 1)
    assert m3 is not None
    assert doc.translated_text[m3.bn_start : m3.bn_end] == "অন্যরা রেডিও শোনেন"


def test_phrase_alignment_handles_mismatched_commas_and_reordered_clauses():
    # Case 1: 4 English comma-phrases vs 3 Bangla comma-phrases (with zero-width space)
    src1 = (
        "Beyond delivering news, thoughtful journalism teaches patience, "
        "nuance, and the quiet discipline of reading between the lines."
    )
    bn1 = (
        "সংবাদ পরিবেশনের বাইরে, চিন্তাশীল সাংবাদিকতা ধৈর্য, "
        "\u200b\u200bসূক্ষ্মতা এবং লাইনের মধ্যে পড়ার শান্ত শৃঙ্খলা শেখায়।"
    )
    doc1 = build_aligned_document(
        src1,
        segment_english_text(src1),
        [GeminiSentenceTranslationSchema(id=1, bn_text=bn1, alignments=[])],
    )
    idx1 = AlignmentLookupIndex(doc1)

    # Even without word_meanings, char-position proportion puts "nuance" in the 3rd Bangla phrase
    m_nuance = idx1.lookup_at_english_pos(src1, src1.index("nuance") + 2)
    assert m_nuance is not None
    assert "সূক্ষ্মতা" in doc1.translated_text[m_nuance.bn_start : m_nuance.bn_end]

    # With word_meanings, exact Bangla stem match also pinpoints the 3rd Bangla phrase
    m_nuance_meaning = idx1.lookup_at_english_pos(
        src1, src1.index("nuance") + 2, word_meanings=["সূক্ষ্মতা"]
    )
    assert m_nuance_meaning is not None
    assert "সূক্ষ্মতা" in doc1.translated_text[m_nuance_meaning.bn_start : m_nuance_meaning.bn_end]

    # Case 2: Reordered clauses (clause 0 & clause 1 swapped between English and Bangla)
    src2 = "We stayed home, because it was raining."
    bn2 = "বৃষ্টি হচ্ছিল বলে, আমরা বাড়িতেই ছিলাম।"
    doc2 = build_aligned_document(
        src2,
        segment_english_text(src2),
        [GeminiSentenceTranslationSchema(id=1, bn_text=bn2, alignments=[])],
    )
    idx2 = AlignmentLookupIndex(doc2)

    m_rain = idx2.lookup_at_english_pos(src2, src2.index("raining") + 2, word_meanings=["বৃষ্টি"])
    assert m_rain is not None
    assert doc2.translated_text[m_rain.bn_start : m_rain.bn_end] == "বৃষ্টি হচ্ছিল বলে"

    m_home = idx2.lookup_at_english_pos(src2, src2.index("home") + 1, word_meanings=["বাড়ি"])
    assert m_home is not None
    assert doc2.translated_text[m_home.bn_start : m_home.bn_end] == "আমরা বাড়িতেই ছিলাম"
