"""Tests for GoogleTranslateService and hybrid Google Translate + Cloudflare Easy Bangla routing."""

import json

import pytest
import requests

from cholopori.ai_service import UnifiedAIService
from cholopori.alignment_engine import AlignmentLookupIndex
from cholopori.api_key_manager import ApiKeyManager
from cholopori.cloudflare_service import CloudflareAIService
from cholopori.database import DatabaseManager
from cholopori.google_translate_service import GoogleTranslateService, GoogleTranslateServiceError
from cholopori.models import AppSettings
from cholopori.ollama_service import OllamaAIService


def _gt_response(status_code: int, body: object) -> requests.Response:
    resp = requests.Response()
    resp.status_code = status_code
    resp._content = json.dumps(body, ensure_ascii=False).encode("utf-8")
    resp.headers["Content-Type"] = "application/json"
    return resp


def test_google_translate_preserves_paragraphs_and_sentence_alignment():
    def fake_post(url, params, data, timeout):
        assert params["sl"] == "en"
        assert params["tl"] == "bn"
        q = data["q"]
        lines = [part.strip() for part in q.split("\n\n") if part.strip()]
        mapping = {
            "First sentence.": "প্রথম বাক্য।",
            "Second sentence!": "দ্বিতীয় বাক্য!",
            "New paragraph here.": "এখানে নতুন অনুচ্ছেদ।",
        }
        chunks = []
        for idx, line in enumerate(lines):
            suffix = "\n\n" if idx < len(lines) - 1 else ""
            chunks.append([mapping[line] + suffix, line + suffix])
        return _gt_response(200, [chunks])

    svc = GoogleTranslateService(http_post=fake_post)
    source = "First sentence. Second sentence!\n\nNew paragraph here."
    doc = svc.translate_and_align(source)

    assert doc.model_used == "google-translate"
    assert doc.translated_text == "প্রথম বাক্য। দ্বিতীয় বাক্য!\n\nএখানে নতুন অনুচ্ছেদ।"
    assert len(doc.segments) == 3

    index = AlignmentLookupIndex(doc)
    match = index.lookup_at_english_pos(source, source.index("paragraph") + 2)
    assert match is not None
    assert doc.translated_text[match.bn_start : match.bn_end] == "এখানে নতুন অনুচ্ছেদ।"


def test_google_translate_fallback_when_batch_split_mismatches():
    calls = {"n": 0}

    def fake_post(url, params, data, timeout):
        calls["n"] += 1
        q = data["q"]
        if "\n\n" in q:
            # Simulate merged response with wrong chunk count
            return _gt_response(200, [[["একত্রে অনুবাদ।", q]]])
        return _gt_response(200, [[[f"বাংলা:{q}", q]]])

    svc = GoogleTranslateService(http_post=fake_post)
    doc = svc.translate_and_align("One. Two.")
    assert calls["n"] == 3
    assert doc.translated_text == "বাংলা:One. বাংলা:Two."


def test_google_translate_error_handling():
    def fake_429(url, params, data, timeout):
        return _gt_response(429, {})

    svc = GoogleTranslateService(http_post=fake_429)
    with pytest.raises(GoogleTranslateServiceError):
        svc.translate_and_align("Hello.")


def test_unified_service_uses_cloudflare_for_easy_bangla_when_google_translate_active(tmp_path):
    db = DatabaseManager(tmp_path / "hybrid.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    mgr.add_key("cf_hybrid_token_1234567890", provider="cloudflare", account_id="acct_hyb")

    def fake_gt_post(url, params, data, timeout):
        return _gt_response(200, [[["ভালো বই মনকে সমৃদ্ধ করে।", data["q"]]]])

    def fake_cf_post(url, headers, payload, timeout):
        resp = requests.Response()
        resp.status_code = 200
        resp._content = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "simple_meaning": "মনকে উন্নত করে",
                                    "detailed_explanation": "ভালো বই জ্ঞান বাড়িয়ে মনকে আরও সুন্দর করে।",
                                    "example": "প্রতিদিন বই পড়া ভালো।",
                                    "difficult_words": [],
                                },
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            },
            ensure_ascii=False,
        ).encode("utf-8")
        return resp

    cf = CloudflareAIService(mgr, http_post=fake_cf_post)
    gt = GoogleTranslateService(http_post=fake_gt_post)
    unified = UnifiedAIService(mgr, cloudflare_service=cf, google_translate_service=gt)
    unified.configure(AppSettings(ai_provider="google_translate", cloudflare_account_id="acct_hyb"))

    doc = unified.translate_and_align("Good books enrich the mind.")
    assert doc.model_used == "google-translate"
    assert doc.translated_text == "ভালো বই মনকে সমৃদ্ধ করে।"

    exp = unified.explain_in_easy_bangla("সমৃদ্ধ করে", bangla_context=doc.translated_text)
    assert exp.simple_meaning == "মনকে উন্নত করে"


def test_unified_google_translate_falls_back_to_local_ollama_on_429(tmp_path):
    db = DatabaseManager(tmp_path / "gt_ol_fallback.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)

    def fake_gt_429(url, params, data, timeout):
        return _gt_response(429, {})

    def fake_ollama_post(url, payload, timeout):
        assert url.endswith("/api/chat")
        return _gt_response(200, {"message": {"content": "ভালো বই জ্ঞান বাড়ায়।"}})

    gt = GoogleTranslateService(http_post=fake_gt_429)
    ol = OllamaAIService(model_name="translategemma:4b", http_post=fake_ollama_post)
    unified = UnifiedAIService(
        mgr,
        provider="google_translate",
        google_translate_service=gt,
        ollama_service=ol,
        db=db,
    )
    unified.configure(AppSettings(ai_provider="google_translate", ollama_model="translategemma:4b"))

    doc = unified.translate_and_align("Good books build wisdom.")
    assert doc.translated_text == "ভালো বই জ্ঞান বাড়ায়।"
    assert "Ollama fallback" in doc.model_used
    assert any("Ollama" in w for w in doc.alignment_warnings)
