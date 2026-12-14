"""Tests for GeminiService with mocked google-genai client."""

import json
from types import SimpleNamespace

import pytest

from cholopori.api_key_manager import ApiKeyManager
from cholopori.database import DatabaseManager
from cholopori.gemini_service import GeminiService, GeminiServiceError
from cholopori.models import ApiKeyStatus


class _FakeModels:
    def __init__(self, handler, list_models=None):
        self._handler = handler
        self._list_models = list_models or []

    def generate_content(self, model, contents, config=None):
        return self._handler(model, contents, config)

    def list(self):
        return list(self._list_models)


class _FakeClient:
    def __init__(self, handler, list_models=None):
        self.models = _FakeModels(handler, list_models=list_models)


def test_translate_and_easy_bangla_structured(tmp_path):
    db = DatabaseManager(tmp_path / "gem.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    key_rec = mgr.add_key("AIzaSyMockTestKey1234567890")

    def handler(model, contents, config):
        if "Easy Bangla" in contents or "সহজ বাংলায়" in contents:
            payload = {
                "simple_meaning": "যেকোনো কঠিন পরিস্থিতি সামলে নেওয়া।",
                "detailed_explanation": "এখানে লেখক বোঝাতে চেয়েছেন যে বিপদের সময় ধৈর্য ধরে টিকে থাকা।",
                "example": "কঠিন সময়েও সে পরিস্থিতি সামলে নিয়েছে।",
                "difficult_words": [{"word": "পরিস্থিতি", "meaning": "অবস্থা বা পরিবেশ"}],
            }
        else:
            payload = {
                "sentences": [
                    {
                        "id": 1,
                        "bn_text": "ভালো বই মনকে সমৃদ্ধ করে।",
                        "alignments": [
                            {"en_phrase": "Good books", "bn_phrase": "ভালো বই"},
                            {"en_phrase": "enrich", "bn_phrase": "সমৃদ্ধ করে"},
                            {"en_phrase": "mind", "bn_phrase": "মনকে"},
                        ],
                    }
                ]
            }
        return SimpleNamespace(text=json.dumps(payload, ensure_ascii=False))

    service = GeminiService(mgr, model_name="gemini-2.5-flash", client_factory=lambda _: _FakeClient(handler))

    doc = service.translate_and_align("Good books enrich the mind.")
    assert doc.translated_text == "ভালো বই মনকে সমৃদ্ধ করে।"
    assert len(doc.segments) == 1
    assert len(doc.segments[0].alignments) == 3

    exp = service.explain_in_easy_bangla("সমৃদ্ধ করে", bangla_context=doc.translated_text)
    assert "সহজ" in exp.simple_meaning or len(exp.simple_meaning) > 0
    assert exp.difficult_words[0].word == "পরিস্থিতি"
    assert mgr.list_keys()[0].status == ApiKeyStatus.WORKING
    assert mgr.list_keys()[0].request_count == 2


def test_invalid_key_error_classification_redacts_secret(tmp_path):
    db = DatabaseManager(tmp_path / "gem_err.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    secret = "AIzaSyInvalidSecretKey99999"
    mgr.add_key(secret)

    def failing_handler(model, contents, config):
        raise RuntimeError(f"401 API_KEY_INVALID for key {secret}")

    service = GeminiService(mgr, client_factory=lambda _: _FakeClient(failing_handler))
    with pytest.raises(GeminiServiceError) as exc_info:
        service.translate_and_align("Hello world.")

    assert secret not in str(exc_info.value)
    assert mgr.list_keys()[0].status == ApiKeyStatus.INVALID


def test_503_transient_retry_recovers(tmp_path):
    db = DatabaseManager(tmp_path / "gem_503_ok.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    mgr.add_key("AIzaSyRetryTestKey1234567890")
    attempts = {"count": 0}

    def flaky_handler(model, contents, config):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand.")
        return SimpleNamespace(
            text=json.dumps(
                {
                    "sentences": [
                        {"id": 1, "bn_text": "হ্যালো।", "alignments": [{"en_phrase": "Hello", "bn_phrase": "হ্যালো"}]}
                    ]
                },
                ensure_ascii=False,
            )
        )

    service = GeminiService(
        mgr,
        client_factory=lambda _: _FakeClient(flaky_handler),
        retry_sleep=lambda _: None,
    )
    doc = service.translate_and_align("Hello.")
    assert attempts["count"] == 2
    assert doc.translated_text == "হ্যালো।"
    assert mgr.list_keys()[0].status == ApiKeyStatus.WORKING


def test_503_persistent_does_not_mark_key_broken(tmp_path):
    db = DatabaseManager(tmp_path / "gem_503_fail.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    mgr.add_key("AIzaSyOverloadKey1234567890")

    def overloaded_handler(model, contents, config):
        raise RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand.")

    service = GeminiService(
        mgr,
        model_name="gemini-2.5-flash",
        client_factory=lambda _: _FakeClient(overloaded_handler),
        retry_sleep=lambda _: None,
    )
    with pytest.raises(GeminiServiceError) as exc_info:
        service.translate_and_align("Hello.")

    assert "high demand (503)" in str(exc_info.value)
    assert "API key is fine" in str(exc_info.value)
    assert mgr.list_keys()[0].status == ApiKeyStatus.UNTESTED


def test_gemini_fetch_available_models_filters_and_strips_prefix(tmp_path):
    db = DatabaseManager(tmp_path / "gem_list.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    mgr.add_key("AIzaSyModelListKey1234567890", provider="gemini")

    fake_models = [
        SimpleNamespace(
            name="models/gemini-2.5-pro",
            display_name="Gemini 2.5 Pro",
            description="Reasoning model",
            supported_actions=["generateContent"],
        ),
        SimpleNamespace(
            name="models/gemini-3.0-flash",
            display_name="Gemini 3.0 Flash",
            description="Next-gen fast model",
            supported_actions=["generateContent"],
        ),
        SimpleNamespace(
            name="models/text-embedding-004",
            display_name="Text Embedding 004",
            description="Embedding only",
            supported_actions=["embedContent"],
        ),
        SimpleNamespace(
            name="models/imagen-3.0-generate-002",
            display_name="Imagen 3",
            description="Image generation",
            supported_actions=["generateContent"],
        ),
    ]

    service = GeminiService(
        mgr,
        client_factory=lambda _: _FakeClient(lambda *a, **k: None, list_models=fake_models),
    )
    models = service.fetch_available_models()
    ids = [m[0] for m in models]

    assert ids == ["gemini-2.5-pro", "gemini-3.0-flash"]
    assert "Gemini 3.0 Flash" in models[1][1]
    assert service.cached_live_models == models
