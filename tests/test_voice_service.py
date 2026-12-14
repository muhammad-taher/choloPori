"""Tests for continuous Voice Mode word matching and macOS Speech helper compilation."""

import sys
import threading

import pytest

from cholopori.voice_service import (
    _VOICE_SWIFT_SOURCE,
    VoiceRecognitionService,
    _extract_whisper_words,
    extract_visible_hints,
    find_spoken_word_match,
)


def test_find_spoken_word_match_visible_window_only():
    text = (
        "Hidden introductory paragraph with telescope.\n\n"
        "Visible morning readers enjoy newspaper editorials."
    )
    vis_start = text.index("Visible")
    vis_end = len(text)

    # Spoken word outside the visible window must be ignored
    assert find_spoken_word_match(text, (vis_start, vis_end), ["telescope"]) is None

    # Spoken word inside the visible window matches exact character span
    hit = find_spoken_word_match(text, (vis_start, vis_end), ["um", "newspaper"])
    assert hit is not None
    s, e, matched = hit
    assert text[s:e] == "newspaper"
    assert matched == "newspaper"

    hints = extract_visible_hints(text, (vis_start, vis_end))
    assert "telescope" not in hints
    assert "newspaper" in hints


def test_find_spoken_word_match_stem_hyphen_fuzzy_and_anchor():
    text = (
        "Readers turn to well-crafted editorials. "
        "The resilient readers also value freedom and resilient habits."
    )
    vis = (0, len(text))

    # Stem/inflection match: "editorial" -> "editorials"
    h1 = find_spoken_word_match(text, vis, ["editorial"])
    assert h1 is not None and text[h1[0] : h1[1]] == "editorials"

    # Adjacent 2-word hyphenated match: ["well", "crafted"] -> "well-crafted"
    h2 = find_spoken_word_match(text, vis, ["well", "crafted"])
    assert h2 is not None and text[h2[0] : h2[1]] == "well-crafted"

    # Fuzzy ASR match: "resiliant" -> "resilient"
    h3 = find_spoken_word_match(text, vis, ["resiliant"])
    assert h3 is not None and text[h3[0] : h3[1]] == "resilient"

    # Repeated word chooses occurrence nearest/ahead of anchor_pos
    second_resilient = text.rindex("resilient")
    h4 = find_spoken_word_match(
        text, vis, ["resilient"], anchor_pos=text.index("freedom")
    )
    assert h4 is not None and h4[0] == second_resilient


@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Speech helper only compiles on macOS")
def test_macos_voice_helper_compiles_cleanly(tmp_path):
    svc = VoiceRecognitionService(cache_dir=tmp_path / "voice_bin")
    binary = svc._ensure_voice_binary()
    assert binary.exists()


def test_voice_swift_source_guards_stale_cancellation():
    assert "myTaskID == self.taskID" in _VOICE_SWIFT_SOURCE
    assert "301" in _VOICE_SWIFT_SOURCE
    assert "kLSRErrorDomain" in _VOICE_SWIFT_SOURCE
    assert "AVAudioEngineConfigurationChange" in _VOICE_SWIFT_SOURCE
    assert "useOnDevice" in _VOICE_SWIFT_SOURCE
    assert "immediateFailureCount" in _VOICE_SWIFT_SOURCE
    assert "isReconfiguringAudio" in _VOICE_SWIFT_SOURCE


def test_extract_whisper_words_filters_hallucinations():
    assert _extract_whisper_words("Morning newspaper editorial.") == [
        "Morning",
        "newspaper",
        "editorial",
    ]
    assert _extract_whisper_words("Thank you.") == []
    assert _extract_whisper_words("Thanks for watching!") == []
    assert _extract_whisper_words("thank you so much.") == []
    assert _extract_whisper_words("   ") == []


def test_windows_prefers_whisper_when_available(monkeypatch, tmp_path):
    svc = VoiceRecognitionService(cache_dir=tmp_path / "voice_bin")
    called = {"whisper": False}

    def fake_whisper(**kwargs):
        called["whisper"] = True
        kwargs["on_ready"](True)
        kwargs["on_words"](["newspaper"])

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(svc, "_whisper_available", lambda: True)
    monkeypatch.setattr(svc, "_run_whisper_session", fake_whisper)

    stop_event = threading.Event()
    ready_flags = []
    heard = []
    errors = []
    svc.run_session(
        stop_event=stop_event,
        contextual_words=["newspaper"],
        on_ready=ready_flags.append,
        on_words=heard.extend,
        on_error=errors.append,
    )

    assert called["whisper"] is True
    assert ready_flags == [True]
    assert heard == ["newspaper"]
    assert errors == []


def test_whisper_audio_resample_and_normalize():
    np = pytest.importorskip("numpy")
    from cholopori.voice_service import _normalize_speech_audio, _resample_audio_16k

    # 48 kHz -> 16 kHz reduces length by 3x
    src = np.ones(4800, dtype=np.float32) * 0.01
    resampled = _resample_audio_16k(src, 48000)
    assert resampled.size == 1600

    # Quiet laptop mic signal gets amplified cleanly into Whisper sweet spot
    boosted = _normalize_speech_audio(resampled)
    assert float(np.max(np.abs(boosted))) > 0.15


def test_voice_whisper_has_sensitive_threshold_and_resampling():
    from cholopori import voice_service

    src_text = open(voice_service.__file__, encoding="utf-8").read()
    assert "_resample_audio_16k" in src_text
    assert "_normalize_speech_audio" in src_text
    assert "0.0028" in src_text
