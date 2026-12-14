"""Tests for secure ApiKeyManager, round-robin selection, and rate-limit compliance."""

import pytest

from cholopori.api_key_manager import (
    ApiKeyError,
    ApiKeyManager,
    RateLimitCooldownError,
    mask_api_key,
    redact_secrets,
)
from cholopori.database import DatabaseManager
from cholopori.models import ApiKeyStatus


def test_encrypted_vault_round_robin_and_redaction(tmp_path):
    db = DatabaseManager(tmp_path / "keys.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)

    k1 = mgr.add_key("AIzaSyDummyKeyOne1234567890", label="Key 1")
    k2 = mgr.add_key("AIzaSyDummyKeyTwo0987654321", label="Key 2")

    assert k1.masked_key == mask_api_key("AIzaSyDummyKeyOne1234567890")
    assert "DummyKeyOne" not in k1.masked_key

    # Duplicate key rejected
    with pytest.raises(ApiKeyError):
        mgr.add_key("AIzaSyDummyKeyOne1234567890")

    # Round-robin alternates healthy keys
    first_rec, _ = mgr.select_key(round_robin=True)
    second_rec, _ = mgr.select_key(round_robin=True)
    assert {first_rec.key_id, second_rec.key_id} == {k1.key_id, k2.key_id}

    # Redaction removes any raw key leak
    leaked = f"Error using AIzaSyDummyKeyOne1234567890 on server"
    assert "DummyKeyOne" not in redact_secrets(leaked, mgr.all_known_secrets())


def test_rate_limit_blocks_rotation_bypass(tmp_path):
    db = DatabaseManager(tmp_path / "keys_rl.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)

    k1 = mgr.add_key("AIzaSyRateKeyOne1234567890")
    mgr.add_key("AIzaSyRateKeyTwo1234567890")

    mgr.mark_rate_limited(k1.key_id, retry_after_seconds=20, message="429 quota exceeded")
    assert any(r.status == ApiKeyStatus.RATE_LIMITED for r in mgr.list_keys())

    # Provider cooldown prevents rotating to key 2 to bypass rate limits
    with pytest.raises(RateLimitCooldownError):
        mgr.select_key(round_robin=True)


def test_provider_separation_and_env_import(tmp_path, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "cf_env_acct_001")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "cf_env_token_1234567890")
    monkeypatch.delenv("GEMINI_API_KEYS", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    db = DatabaseManager(tmp_path / "keys_multi.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    imported = mgr.import_env_keys_if_empty()
    assert imported == 1

    cf_keys = mgr.list_keys(provider="cloudflare")
    assert len(cf_keys) == 1
    assert cf_keys[0].account_id == "cf_env_acct_001"
    assert mgr.list_keys(provider="gemini") == []

    mgr.add_key("AIzaSyGeminiKeyOne12345678", label="Gem 1", provider="gemini")
    chosen_cf, _ = mgr.select_key(provider="cloudflare")
    chosen_gem, _ = mgr.select_key(provider="gemini")
    assert chosen_cf.provider == "cloudflare"
    assert chosen_gem.provider == "gemini"
