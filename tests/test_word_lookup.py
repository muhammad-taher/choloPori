"""Tests for WordLookupService, grammatical identity classification, SQLite caching, and services."""

import json

import pytest
import requests

from cholopori.ai_service import UnifiedAIService
from cholopori.api_key_manager import ApiKeyManager
from cholopori.cloudflare_service import CloudflareAIService, CloudflareServiceError
from cholopori.database import DatabaseManager
from cholopori.models import ApiKeyStatus, AppSettings
from cholopori.ollama_service import OllamaAIService
from cholopori.word_lookup_service import WordLookupService, classify_grammatical_identity


def _json_resp(status: int, body: object) -> requests.Response:
    r = requests.Response()
    r.status_code = status
    r._content = json.dumps(body, ensure_ascii=False).encode("utf-8")
    r.headers["Content-Type"] = "application/json"
    return r


def test_grammatical_identity_classification():
    assert classify_grammatical_identity("become") == "Copulative Verb"
    assert classify_grammatical_identity("is") == "Copulative Verb"
    assert classify_grammatical_identity("seems") == "Copulative Verb"
    assert classify_grammatical_identity("database") == "Compound Noun"
    assert classify_grammatical_identity("early-warning") == "Compound Noun"
    assert classify_grammatical_identity("newspaper") == "Compound Noun"
    assert classify_grammatical_identity("should") == "Modal Verb"
    assert classify_grammatical_identity("the") == "Definite Article"
    assert classify_grammatical_identity("quickly") == "Adverb"
    assert classify_grammatical_identity("freedom", gt_pos_tags=["noun"]) == "Noun"


def test_word_lookup_service_fetches_and_caches_in_sqlite(tmp_path):
    db = DatabaseManager(tmp_path / "word_lookup.db")
    calls = {"n": 0}

    def fake_gt_get(url, params, timeout):
        calls["n"] += 1
        assert params["q"] == "newspaper"
        return _json_resp(
            200,
            [
                [["সংবাদপত্র", "newspaper"]],
                [["noun", ["সংবাদপত্র", "খবরের কাগজ", "পত্রিকা"]]],
            ],
        )

    svc = WordLookupService(db=db, http_get=fake_gt_get)
    res = svc.lookup_word("newspaper")

    assert res.word == "newspaper"
    assert res.bangla_meaning == "সংবাদপত্র"
    assert res.grammatical_identity == "Compound Noun"
    assert "খবরের কাগজ" in res.extra_meanings
    assert calls["n"] == 1

    # Fresh service instance using same SQLite DB must serve from cache with 0 network calls
    svc2 = WordLookupService(
        db=db,
        http_get=lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Should not call network")),
    )
    cached = svc2.get_cached("Newspaper")
    assert cached is not None
    assert cached.bangla_meaning == "সংবাদপত্র"
    assert cached.grammatical_identity == "Compound Noun"
    assert cached.from_cache is True


def test_offline_core_dict_serves_common_words_without_network(tmp_path):
    db = DatabaseManager(tmp_path / "core_dict.db")

    def fail_if_called(*args, **kwargs):
        raise AssertionError("Network should not be called for offline core words")

    svc = WordLookupService(db=db, http_get=fail_if_called, http_post=fail_if_called)
    for word, expected_grammar in [
        ("the", "Definite Article"),
        ("become", "Copulative Verb"),
        ("however", "Subordinating Conjunction"),
        ("government", "Noun"),
    ]:
        res = svc.lookup_word(word)
        assert res.bangla_meaning
        assert res.grammatical_identity == expected_grammar
        assert res.from_cache is True


def test_batch_prefetch_caches_whole_article_in_one_request(tmp_path):
    db = DatabaseManager(tmp_path / "prefetch.db")
    post_calls = {"n": 0, "sent_words": []}

    def fake_gt_post(url, params, data, timeout):
        post_calls["n"] += 1
        words = data["q"].splitlines()
        post_calls["sent_words"] = words
        mapping = {
            "thoughtful": "চিন্তাশীল",
            "journalism": "সাংবাদিকতা",
            "helps": "সাহায্য করে",
            "resilient": "সহনশীল",
            "daunting": "কঠিন",
            "problems": "সমস্যাগুলো",
        }
        out = "\n".join(mapping.get(w, w) for w in words)
        return _json_resp(200, [[[out, data["q"]]]])

    svc = WordLookupService(
        db=db,
        http_get=lambda *a, **kw: (_ for _ in ()).throw(AssertionError("GET should not run")),
        http_post=fake_gt_post,
        min_request_interval=0.0,
        batch_pause_seconds=0.0,
    )

    article = "Thoughtful journalism helps the government stay resilient against daunting problems."
    added = svc.prefetch_words_for_text(article)

    assert post_calls["n"] == 1
    assert "the" not in post_calls["sent_words"]
    assert "government" not in post_calls["sent_words"]
    assert set(post_calls["sent_words"]) == {
        "thoughtful",
        "journalism",
        "helps",
        "resilient",
        "daunting",
        "problems",
    }
    assert added == 6

    # Fresh service backed by same SQLite DB resolves all words in 0ms with 0 network calls
    offline_svc = WordLookupService(
        db=db,
        http_get=lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Network should not run")),
        http_post=lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Network should not run")),
    )
    hit = offline_svc.get_cached("journalism")
    assert hit is not None
    assert hit.bangla_meaning == "সাংবাদিকতা"
    assert hit.from_cache is True


def test_google_429_falls_back_to_mymemory_and_sets_cooldown(tmp_path):
    db = DatabaseManager(tmp_path / "fallback.db")
    calls: list[str] = []

    def fake_http_get(url, params, timeout):
        calls.append(url)
        if "translate.googleapis.com" in url:
            return _json_resp(429, {"error": "Too Many Requests"})
        if "mymemory" in url:
            if params["q"] == "editorial":
                return _json_resp(200, {"responseData": {"translatedText": "সম্পাদকীয়"}})
            return _json_resp(200, {"responseData": {"translatedText": "সহনশীলতা"}})
        raise AssertionError(f"Unexpected URL: {url}")

    svc = WordLookupService(
        db=db,
        http_get=fake_http_get,
        min_request_interval=0.0,
    )
    res = svc.lookup_word("editorial")
    assert res.bangla_meaning == "সম্পাদকীয়"
    assert len(calls) == 2  # Google 429 -> MyMemory 200

    # Subsequent lookup during cooldown skips Google completely and uses MyMemory directly
    res2 = svc.lookup_word("resilience")
    assert res2.bangla_meaning == "সহনশীলতা"
    assert len(calls) == 3
    assert "mymemory" in calls[-1]
    assert svc.get_cached("editorial").bangla_meaning == "সম্পাদকীয়"


def test_word_lookup_and_prefetch_fall_back_to_local_ollama_on_google_429(tmp_path):
    db = DatabaseManager(tmp_path / "ollama_fallback.db")

    def fake_gt_429_get(url, params, timeout):
        if "mymemory" in url:
            raise AssertionError("MyMemory should not be called when Ollama succeeds")
        return _json_resp(429, {})

    def fake_gt_429_post(url, params, data, timeout):
        return _json_resp(429, {})

    def fake_ollama_post(url, payload, timeout):
        content = payload["messages"][0]["content"]
        if "editorial" in content:
            return _json_resp(200, {"message": {"content": "সম্পাদকীয়"}})
        # Batch prompt containing "nuance", "companion", "daunting" (simulate 1 CJK/Hindi pollution on "nuance")
        return _json_resp(200, {"message": {"content": "微妙তা\nসঙ্গী\nকঠিন"}})

    svc = WordLookupService(
        db=db,
        http_get=fake_gt_429_get,
        http_post=fake_gt_429_post,
        ollama_post=fake_ollama_post,
        enable_ollama_fallback=True,
        min_request_interval=0.0,
        batch_pause_seconds=0.0,
    )

    # 1. Single word lookup hits Google 429 -> falls back immediately to Local Ollama
    res = svc.lookup_word("editorial")
    assert res.bangla_meaning == "সম্পাদকীয়"
    assert svc.get_cached("editorial").bangla_meaning == "সম্পাদকীয়"

    # 2. Batch prefetch during Google cooldown hands off to Local Ollama and skips CJK line
    added = svc.prefetch_words_for_text("nuance companion daunting")
    assert added == 2
    assert svc.get_cached("companion").bangla_meaning == "সঙ্গী"
    assert svc.get_cached("daunting").bangla_meaning == "কঠিন"
    assert svc.get_cached("nuance") is None


def test_cloudflare_timeout_retries_and_does_not_mark_token_invalid(tmp_path):
    db = DatabaseManager(tmp_path / "cf_to.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    mgr.add_key("cf_timeout_token_12345678", provider="cloudflare", account_id="acct_to")

    attempts = {"n": 0}

    def always_timeout(url, headers, payload, timeout):
        attempts["n"] += 1
        raise requests.exceptions.ReadTimeout("HTTPSConnectionPool: Read timed out.")

    svc = CloudflareAIService(
        mgr,
        model_name="@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        http_post=always_timeout,
        retry_sleep=lambda _: None,
    )
    with pytest.raises(CloudflareServiceError) as exc_info:
        svc.translate_and_align("Hello.")

    assert attempts["n"] == 3  # initial + 2 retries
    assert "timed out" in str(exc_info.value).lower()
    assert mgr.list_keys(provider="cloudflare")[0].status == ApiKeyStatus.UNTESTED


def test_ollama_service_and_unified_translation(tmp_path):
    db = DatabaseManager(tmp_path / "ol.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)

    def fake_ollama_post(url, payload, timeout):
        assert url == "http://localhost:11434/api/chat"
        assert "format" not in payload
        return _json_resp(
            200,
            {"message": {"content": "ভালো বই জ্ঞান বাড়ায়।"}},
        )

    def fake_ollama_get(url, timeout):
        assert url == "http://localhost:11434/api/tags"
        return _json_resp(200, {"models": [{"name": "translategemma:4b", "size": 3 * 1024**3}]})

    ol = OllamaAIService(http_post=fake_ollama_post, http_get=fake_ollama_get)
    models = ol.fetch_available_models()
    assert models[0][0] == "translategemma:4b"

    unified = UnifiedAIService(
        mgr,
        provider="ollama",
        ollama_service=ol,
        db=db,
    )
    unified.configure(AppSettings(ai_provider="ollama", ollama_model="translategemma:4b"))
    doc = unified.translate_and_align("Good books build wisdom.")

    assert doc.translated_text == "ভালো বই জ্ঞান বাড়ায়।"
    assert len(doc.segments) == 1
    assert doc.segments[0].bn_text == "ভালো বই জ্ঞান বাড়ায়।"
