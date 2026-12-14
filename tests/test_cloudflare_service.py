"""Tests for CloudflareAIService, UnifiedAIService, and response_format/JSON fallbacks."""

import json

import pytest
import requests

from cholopori.ai_service import UnifiedAIService
from cholopori.api_key_manager import ApiKeyManager
from cholopori.cloudflare_service import CloudflareAIService, CloudflareServiceError
from cholopori.database import DatabaseManager
from cholopori.models import ApiKeyStatus, AppSettings


def _make_response(status_code: int, body: dict | str, headers: dict | None = None) -> requests.Response:
    resp = requests.Response()
    resp.status_code = status_code
    if headers:
        resp.headers.update(headers)
    if isinstance(body, dict):
        resp._content = json.dumps(body, ensure_ascii=False).encode("utf-8")
        resp.headers.setdefault("Content-Type", "application/json")
    else:
        resp._content = body.encode("utf-8")
    return resp


def test_cloudflare_translate_and_easy_bangla(tmp_path):
    db = DatabaseManager(tmp_path / "cf.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    token = "cf_test_token_1234567890abcdef"
    mgr.add_key(token, label="CF Free", provider="cloudflare", account_id="acct_12345")

    captured_urls: list[str] = []

    def fake_post(url, headers, payload, timeout):
        captured_urls.append(url)
        assert headers["Authorization"] == f"Bearer {token}"
        assert payload["model"] == "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
        user_msg = payload["messages"][-1]["content"]
        if "সহজ বাংলায়" in user_msg:
            content = json.dumps(
                {
                    "simple_meaning": "যেকোনো কঠিন অবস্থা সামলানো।",
                    "detailed_explanation": "বিপদের সময় ধৈর্য ধরে টিকে থাকার কথা বলা হয়েছে।",
                    "example": "সে কঠিন সময়টা সহজেই সামলে নিয়েছে।",
                    "difficult_words": [{"word": "কঠিন", "meaning": "শক্ত বা জটিল"}],
                },
                ensure_ascii=False,
            )
        else:
            content = json.dumps(
                {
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
                },
                ensure_ascii=False,
            )
        return _make_response(200, {"choices": [{"message": {"content": content}}]})

    service = CloudflareAIService(
        mgr,
        model_name="@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        http_post=fake_post,
    )

    doc = service.translate_and_align("Good books enrich the mind.")
    assert doc.translated_text == "ভালো বই মনকে সমৃদ্ধ করে।"
    assert doc.model_used == "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    assert len(doc.segments[0].alignments) == 3
    assert captured_urls[0].endswith("/accounts/acct_12345/ai/v1/chat/completions")

    exp = service.explain_in_easy_bangla("সমৃদ্ধ করে", bangla_context=doc.translated_text)
    assert exp.simple_meaning == "যেকোনো কঠিন অবস্থা সামলানো।"
    assert exp.difficult_words[0].word == "কঠিন"
    assert mgr.list_keys(provider="cloudflare")[0].status == ApiKeyStatus.WORKING
    assert mgr.list_keys(provider="cloudflare")[0].request_count == 2


def test_cloudflare_empty_sentences_rejected_and_retried(tmp_path):
    db = DatabaseManager(tmp_path / "cf_fb.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    mgr.add_key("cf_token_fallback_1234567890", provider="cloudflare", account_id="acct_fb")

    calls = {"n": 0}

    def fake_post(url, headers, payload, timeout):
        calls["n"] += 1
        assert "response_format" not in payload
        if calls["n"] == 1:
            # First attempt returns empty sentences -> must NOT silently return English
            return _make_response(200, {"choices": [{"message": {"content": '{"sentences":[]}'}}]})

        # Second attempt returns <think>...</think> + fenced JSON
        wrapped = (
            "<think>Translating carefully...</think>\n```json\n"
            + json.dumps(
                {
                    "sentences": [
                        {
                            "id": 1,
                            "bn_text": "স্বাগতম।",
                            "alignments": [{"en_phrase": "Welcome", "bn_phrase": "স্বাগতম"}],
                        }
                    ]
                },
                ensure_ascii=False,
            )
            + "\n```"
        )
        return _make_response(200, {"choices": [{"message": {"content": wrapped}}]})

    service = CloudflareAIService(
        mgr,
        model_name="@cf/deepseek-ai/deepseek-r1-distill-qwen-32b",
        http_post=fake_post,
    )
    doc = service.translate_and_align("Welcome.")
    assert calls["n"] == 2
    assert doc.translated_text == "স্বাগতম।"
    assert len(doc.segments[0].alignments) == 1


def test_cloudflare_auth_error_redacts_token_and_rate_limit(tmp_path):
    db = DatabaseManager(tmp_path / "cf_err.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    secret = "cf_secret_token_999999999"
    mgr.add_key(secret, provider="cloudflare", account_id="acct_err")

    def fake_auth_fail(url, headers, payload, timeout):
        return _make_response(401, {"errors": [{"code": 10000, "message": f"Authentication error for {secret}"}]})

    service = CloudflareAIService(mgr, http_post=fake_auth_fail)
    with pytest.raises(CloudflareServiceError) as exc_info:
        service.translate_and_align("Hello.")

    assert secret not in str(exc_info.value)
    assert mgr.list_keys(provider="cloudflare")[0].status == ApiKeyStatus.INVALID


def test_cloudflare_rate_limit_and_transient_retry(tmp_path):
    db = DatabaseManager(tmp_path / "cf_rl.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    mgr.add_key("cf_retry_token_1234567890", provider="cloudflare", account_id="acct_rl")

    calls = {"n": 0}

    def fake_flaky(url, headers, payload, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            return _make_response(503, {"errors": [{"message": "Model temporarily overloaded"}]})
        return _make_response(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"sentences": [{"id": 1, "bn_text": "হ্যালো।", "alignments": []}]},
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            },
        )

    service = CloudflareAIService(mgr, http_post=fake_flaky, retry_sleep=lambda _: None)
    doc = service.translate_and_align("Hello.")
    assert calls["n"] == 2
    assert doc.translated_text == "হ্যালো।"

    def fake_429(url, headers, payload, timeout):
        return _make_response(429, {"errors": [{"message": "Daily neuron quota exceeded"}]}, headers={"Retry-After": "45"})

    rl_service = CloudflareAIService(mgr, http_post=fake_429)
    with pytest.raises(CloudflareServiceError) as rl_err:
        rl_service.translate_and_align("Hello.")
    assert "45 seconds" in str(rl_err.value)
    assert mgr.list_keys(provider="cloudflare")[0].status == ApiKeyStatus.RATE_LIMITED


def test_cloudflare_fetch_models_and_unified_router(tmp_path):
    db = DatabaseManager(tmp_path / "cf_models.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    mgr.add_key("cf_models_token_123456789", provider="cloudflare", account_id="acct_cat")

    def fake_get(url, headers, params, timeout):
        assert "/accounts/acct_cat/ai/models/search" in url
        if params.get("task") == "Translation":
            return _make_response(
                200,
                {
                    "success": True,
                    "result": [
                        {"name": "@cf/meta/m2m100-1.2b", "description": "M2M100 1.2B Translation"},
                    ],
                },
            )
        return _make_response(
            200,
            {
                "success": True,
                "result": [
                    {"name": "@cf/google/gemma-3-12b-it", "description": "Gemma 3 12B"},
                    {"name": "@cf/meta/llama-3.3-70b-instruct-fp8-fast", "description": "Llama 3.3 70B"},
                ],
            },
        )

    cf = CloudflareAIService(mgr, http_get=fake_get)
    unified = UnifiedAIService(mgr, provider="cloudflare", cloudflare_service=cf)
    settings = AppSettings(
        ai_provider="cloudflare",
        cloudflare_account_id="acct_cat",
        cloudflare_model="@cf/google/gemma-3-12b-it",
    )
    unified.configure(settings)
    assert unified.model_name == "@cf/google/gemma-3-12b-it"

    models = unified.fetch_cloudflare_models()
    assert [m[0] for m in models] == [
        "@cf/google/gemma-3-12b-it",
        "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
        "@cf/meta/m2m100-1.2b",
    ]


def test_cloudflare_parallel_batches_preserve_order(tmp_path):
    db = DatabaseManager(tmp_path / "cf_par.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    mgr.add_key("cf_parallel_token_12345678", provider="cloudflare", account_id="acct_par")

    # 15 sentences forces 2 batches (12 + 3)
    sentences = [f"Sentence number {i} is here." for i in range(1, 16)]
    source = " ".join(sentences)

    def fake_post(url, headers, payload, timeout):
        user_msg = payload["messages"][-1]["content"]
        # Parse the JSON array after "Sentences to translate and align (JSON):"
        json_part = user_msg.split("Sentences to translate and align (JSON):\n", 1)[1]
        items = json.loads(json_part)
        out = [
            {"id": it["id"], "bn_text": f"বাক্য {it['id']}।", "alignments": []}
            for it in items
        ]
        return _make_response(
            200,
            {"choices": [{"message": {"content": json.dumps({"sentences": out}, ensure_ascii=False)}}]},
        )

    progress_events: list[tuple[int, int]] = []
    svc = CloudflareAIService(
        mgr,
        model_name="@cf/meta/llama-4-scout-17b-16e-instruct",
        http_post=fake_post,
    )
    doc = svc.translate_and_align(
        source,
        progress_callback=lambda done, total: progress_events.append((done, total)),
    )
    assert len(doc.segments) == 15
    assert [s.segment_id for s in doc.segments] == list(range(1, 16))
    assert doc.segments[0].bn_text == "বাক্য 1।"
    assert doc.segments[-1].bn_text == "বাক্য 15।"
    assert progress_events[-1] == (2, 2)


def test_cloudflare_m2m100_translation_and_easy_bangla_fallback(tmp_path):
    db = DatabaseManager(tmp_path / "cf_m2m.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    mgr.add_key("cf_m2m_token_1234567890", provider="cloudflare", account_id="acct_m2m")

    seen_urls: list[str] = []
    seen_chat_models: list[str] = []

    def fake_post(url, headers, payload, timeout):
        seen_urls.append(url)
        if "/ai/run/@cf/meta/m2m100-1.2b" in url:
            assert payload["source_lang"] == "english"
            assert payload["target_lang"] == "bengali"
            return _make_response(200, {"result": {"translated_text": f"বাংলা:{payload['text']}"}})
        seen_chat_models.append(payload["model"])
        return _make_response(
            200,
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "simple_meaning": "সহজ অর্থ",
                                    "detailed_explanation": "বিস্তারিত",
                                    "example": "",
                                    "difficult_words": [],
                                },
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            },
        )

    svc = CloudflareAIService(mgr, model_name="@cf/meta/m2m100-1.2b", http_post=fake_post)
    doc = svc.translate_and_align("First line.\n\nSecond line.")
    assert doc.model_used == "@cf/meta/m2m100-1.2b"
    assert doc.translated_text == "বাংলা:First line.\n\nবাংলা:Second line."
    assert any("/ai/run/@cf/meta/m2m100-1.2b" in u for u in seen_urls)

    exp = svc.explain_in_easy_bangla("সহজ", bangla_context=doc.translated_text)
    assert exp.simple_meaning == "সহজ অর্থ"
    assert seen_chat_models == ["@cf/meta/llama-3.3-70b-instruct-fp8-fast"]
