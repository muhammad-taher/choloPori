"""Secure Gemini API key management using OS keyring with encrypted local fallback."""

from __future__ import annotations

import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
import keyring
from keyring.errors import KeyringError

from cholopori.config import KEYRING_SERVICE_NAME, get_app_data_dir
from cholopori.database import DatabaseManager
from cholopori.models import ApiKeyRecord, ApiKeyStatus, utc_now_iso

logger = logging.getLogger(__name__)

_KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z_\-]{16,}")


class ApiKeyError(Exception):
    """Base error for API key management."""


class NoAvailableApiKeyError(ApiKeyError):
    """Raised when no usable API key is configured or all keys are in cooldown."""


class RateLimitCooldownError(ApiKeyError):
    """Raised when a provider rate-limit / quota cooldown is active."""

    def __init__(self, message: str, retry_after_seconds: float) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


def mask_api_key(raw_key: str) -> str:
    """Return a safe masked representation of an API key."""
    cleaned = raw_key.strip()
    if len(cleaned) <= 10:
        return "*" * len(cleaned)
    return f"{cleaned[:6]}...{cleaned[-4:]}"


def redact_secrets(text: str, known_keys: list[str] | None = None) -> str:
    """Remove any API key tokens from logs or user-facing error strings."""
    if not text:
        return ""
    sanitized = _KEY_PATTERN.sub("[REDACTED_API_KEY]", text)
    if known_keys:
        for secret in known_keys:
            if secret and len(secret) >= 8:
                sanitized = sanitized.replace(secret, "[REDACTED_API_KEY]")
    return sanitized


class _SecretVault:
    """Stores secrets in the OS keyring, falling back to a locally encrypted SQLite vault."""

    def __init__(self, db: DatabaseManager, vault_key_path: Path | None = None) -> None:
        self._db = db
        self._vault_key_path = vault_key_path or (get_app_data_dir() / "cholopori_vault.key")
        self._memory_cache: dict[str, str] = {}

    def _get_or_create_fernet(self) -> Fernet:
        if self._vault_key_path.exists():
            key_bytes = self._vault_key_path.read_bytes().strip()
        else:
            self._vault_key_path.parent.mkdir(parents=True, exist_ok=True)
            key_bytes = Fernet.generate_key()
            self._vault_key_path.write_bytes(key_bytes)
            try:
                os.chmod(self._vault_key_path, 0o600)
            except OSError:
                pass
        return Fernet(key_bytes)

    def store_secret(self, key_id: str, secret: str) -> str:
        """Persist secret in OS keyring or encrypted SQLite fallback. Returns backend name."""
        self._memory_cache[key_id] = secret
        try:
            keyring.set_password(KEYRING_SERVICE_NAME, key_id, secret)
            self._db.delete_encrypted_secret(key_id)
            return "keyring"
        except (KeyringError, RuntimeError, OSError):
            fernet = self._get_or_create_fernet()
            token = fernet.encrypt(secret.encode("utf-8"))
            self._db.save_encrypted_secret(key_id, token)
            return "encrypted_local_vault"

    def load_secret(self, key_id: str) -> str | None:
        """Retrieve secret from memory cache, OS keyring, or encrypted SQLite fallback."""
        if key_id in self._memory_cache:
            return self._memory_cache[key_id]

        try:
            secret = keyring.get_password(KEYRING_SERVICE_NAME, key_id)
            if secret:
                self._memory_cache[key_id] = secret
                return secret
        except (KeyringError, RuntimeError, OSError):
            pass

        ciphertext = self._db.load_encrypted_secret(key_id)
        if ciphertext:
            try:
                fernet = self._get_or_create_fernet()
                secret = fernet.decrypt(ciphertext).decode("utf-8")
                self._memory_cache[key_id] = secret
                return secret
            except (InvalidToken, ValueError):
                logger.warning("Failed to decrypt stored credential for key_id=%s", key_id)
                return None
        return None

    def delete_secret(self, key_id: str) -> None:
        """Delete secret from all credential backends."""
        self._memory_cache.pop(key_id, None)
        try:
            keyring.delete_password(KEYRING_SERVICE_NAME, key_id)
        except (KeyringError, RuntimeError, OSError):
            pass
        self._db.delete_encrypted_secret(key_id)


class ApiKeyManager:
    """Manages multiple user-owned Gemini API keys with round-robin & rate-limit compliance."""

    def __init__(
        self,
        db: DatabaseManager,
        vault_key_path: Path | None = None,
        use_keyring: bool = True,
    ) -> None:
        self._db = db
        self._lock = threading.RLock()
        self._vault = _SecretVault(db, vault_key_path=vault_key_path)
        self._use_keyring = use_keyring
        self._rr_cursor: dict[str, int] = {}
        self._provider_cooldowns: dict[str, tuple[float, str]] = {}

    def import_env_keys_if_empty(self) -> int:
        """Optionally import Cloudflare/Gemini tokens from environment if none are configured yet."""
        with self._lock:
            existing = self._db.list_api_key_records()
            count = 0

            # Import Cloudflare tokens if none configured for Cloudflare yet
            if not any(r.provider == "cloudflare" for r in existing):
                cf_account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
                raw_cf = os.environ.get("CLOUDFLARE_API_TOKENS", "").strip()
                if not raw_cf:
                    raw_cf = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
                if raw_cf:
                    for idx, candidate in enumerate(raw_cf.split(","), start=1):
                        cleaned = candidate.strip()
                        if cleaned:
                            try:
                                self.add_key(
                                    cleaned,
                                    label=f"Cloudflare Env Token {idx}",
                                    provider="cloudflare",
                                    account_id=cf_account,
                                )
                                count += 1
                            except ApiKeyError:
                                pass

            # Import Gemini keys if none configured for Gemini yet
            if not any(r.provider == "gemini" for r in existing):
                raw_gem = os.environ.get("GEMINI_API_KEYS", "").strip()
                if not raw_gem:
                    raw_gem = os.environ.get("GEMINI_API_KEY", "").strip()
                if raw_gem:
                    for idx, candidate in enumerate(raw_gem.split(","), start=1):
                        cleaned = candidate.strip()
                        if cleaned:
                            try:
                                self.add_key(
                                    cleaned,
                                    label=f"Gemini Env Key {idx}",
                                    provider="gemini",
                                )
                                count += 1
                            except ApiKeyError:
                                pass

            return count

    def add_key(
        self,
        raw_key: str,
        label: str = "",
        provider: str | None = None,
        account_id: str = "",
    ) -> ApiKeyRecord:
        """Validate format, securely store secret, and persist non-secret metadata."""
        cleaned = raw_key.strip()
        if not cleaned or len(cleaned) < 16:
            raise ApiKeyError("Please enter a valid API token/key (at least 16 characters).")

        resolved_provider = (
            provider.strip().lower()
            if provider
            else ("gemini" if cleaned.startswith("AIza") else "cloudflare")
        )
        if resolved_provider not in ("cloudflare", "gemini"):
            raise ApiKeyError(f"Unsupported AI provider: {resolved_provider}")

        clean_account_id = account_id.strip()

        with self._lock:
            # Prevent accidental duplicate entries within the same provider
            existing_records = self._db.list_api_key_records()
            for existing in existing_records:
                if existing.provider != resolved_provider:
                    continue
                existing_secret = self._get_raw_secret(existing.key_id)
                if existing_secret == cleaned and existing.account_id == clean_account_id:
                    raise ApiKeyError("This API token/key is already configured.")

            key_id = uuid.uuid4().hex[:12]
            same_provider_count = sum(1 for r in existing_records if r.provider == resolved_provider)
            default_prefix = "Cloudflare Token" if resolved_provider == "cloudflare" else "Gemini Key"
            clean_label = label.strip() or f"{default_prefix} #{same_provider_count + 1}"
            record = ApiKeyRecord(
                key_id=key_id,
                label=clean_label,
                masked_key=mask_api_key(cleaned),
                provider=resolved_provider,
                account_id=clean_account_id,
                status=ApiKeyStatus.UNTESTED,
                enabled=True,
            )
            self._db.upsert_api_key_record(record)
            try:
                self._store_secret(key_id, cleaned)
            except Exception:
                self._db.delete_api_key_record(key_id)
                raise
            return record

    def _store_secret(self, key_id: str, secret: str) -> None:
        if self._use_keyring:
            self._vault.store_secret(key_id, secret)
        else:
            fernet = self._vault._get_or_create_fernet()
            self._vault._memory_cache[key_id] = secret
            self._db.save_encrypted_secret(key_id, fernet.encrypt(secret.encode("utf-8")))

    def _get_raw_secret(self, key_id: str) -> str | None:
        if self._use_keyring:
            return self._vault.load_secret(key_id)
        if key_id in self._vault._memory_cache:
            return self._vault._memory_cache[key_id]
        ciphertext = self._db.load_encrypted_secret(key_id)
        if not ciphertext:
            return None
        try:
            fernet = self._vault._get_or_create_fernet()
            secret = fernet.decrypt(ciphertext).decode("utf-8")
            self._vault._memory_cache[key_id] = secret
            return secret
        except (InvalidToken, ValueError):
            return None

    def remove_key(self, key_id: str) -> None:
        """Delete a key from credential storage and metadata database."""
        with self._lock:
            self._vault.delete_secret(key_id)
            self._db.delete_api_key_record(key_id)

    def set_key_enabled(self, key_id: str, enabled: bool) -> None:
        """Enable or disable a configured API key."""
        with self._lock:
            for rec in self._db.list_api_key_records():
                if rec.key_id == key_id:
                    rec.enabled = enabled
                    if not enabled:
                        rec.status = ApiKeyStatus.DISABLED
                    elif rec.status == ApiKeyStatus.DISABLED:
                        rec.status = ApiKeyStatus.UNTESTED
                    self._db.upsert_api_key_record(rec)
                    return

    def list_keys(self, provider: str | None = None) -> list[ApiKeyRecord]:
        """Return configured API key metadata records (refreshing expired cooldowns)."""
        now = time.time()
        with self._lock:
            records = self._db.list_api_key_records()
            for rec in records:
                if rec.status == ApiKeyStatus.RATE_LIMITED and rec.cooldown_until <= now:
                    rec.status = ApiKeyStatus.WORKING
                    rec.cooldown_until = 0.0
                    rec.last_error = ""
                    self._db.upsert_api_key_record(rec)
            if provider is not None:
                return [r for r in records if r.provider == provider]
            return records

    def get_secret_for_key(self, key_id: str) -> str | None:
        """Return the raw API key for internal API client use only."""
        with self._lock:
            return self._get_raw_secret(key_id)

    def all_known_secrets(self) -> list[str]:
        """Return raw secrets solely for log/error redaction."""
        with self._lock:
            secrets: list[str] = []
            for rec in self._db.list_api_key_records():
                sec = self._get_raw_secret(rec.key_id)
                if sec:
                    secrets.append(sec)
            return secrets

    def select_key(
        self,
        round_robin: bool = True,
        provider: str | None = None,
    ) -> tuple[ApiKeyRecord, str]:
        """
        Select an active API key/token for a provider request.

        Honors provider-imposed rate limits & cooldowns without rotating keys
        to bypass quota restrictions.
        """
        now = time.time()
        cooldown_bucket = provider or "__default__"
        provider_label = "Cloudflare Workers AI" if provider == "cloudflare" else (
            "Gemini API" if provider == "gemini" else "API"
        )
        with self._lock:
            for key_bucket in (cooldown_bucket, "__all__"):
                until, _reason = self._provider_cooldowns.get(key_bucket, (0.0, ""))
                if until > now:
                    remaining = max(1, int(until - now))
                    raise RateLimitCooldownError(
                        f"{provider_label} rate-limit cooldown is active. Please wait {remaining}s before retrying.",
                        retry_after_seconds=float(remaining),
                    )

            records = self.list_keys(provider=provider)
            if not records:
                raise NoAvailableApiKeyError(
                    f"No {provider_label} token/key is configured. "
                    "Open Settings -> AI Provider & Models to add one."
                )

            enabled_records = [r for r in records if r.enabled]
            if not enabled_records:
                raise NoAvailableApiKeyError(
                    f"All configured {provider_label} tokens/keys are disabled. Enable at least one in Settings."
                )

            eligible = [
                r
                for r in enabled_records
                if r.status in (ApiKeyStatus.WORKING, ApiKeyStatus.UNTESTED, ApiKeyStatus.ERROR)
                and r.cooldown_until <= now
            ]

            if not eligible:
                rate_limited = [r for r in enabled_records if r.status == ApiKeyStatus.RATE_LIMITED]
                if rate_limited:
                    earliest = min(r.cooldown_until for r in rate_limited)
                    wait_sec = max(1, int(earliest - now))
                    raise RateLimitCooldownError(
                        f"API quota/rate limit reached. Respecting provider retry window ({wait_sec}s remaining).",
                        retry_after_seconds=float(wait_sec),
                    )
                raise NoAvailableApiKeyError(
                    f"No working {provider_label} tokens/keys are available. Check statuses in Settings -> AI Provider & Models."
                )

            if round_robin:
                cursor = self._rr_cursor.get(cooldown_bucket, 0)
                idx = cursor % len(eligible)
                self._rr_cursor[cooldown_bucket] = (cursor + 1) % max(1, len(eligible))
                chosen = eligible[idx]
            else:
                # Prefer already verified working keys first
                working = [r for r in eligible if r.status == ApiKeyStatus.WORKING]
                chosen = working[0] if working else eligible[0]

            secret = self._get_raw_secret(chosen.key_id)
            if not secret:
                chosen.status = ApiKeyStatus.ERROR
                chosen.last_error = "Stored credential missing from OS keyring/vault. Please re-add this token/key."
                self._db.upsert_api_key_record(chosen)
                raise NoAvailableApiKeyError(chosen.last_error)

            return chosen, secret

    def mark_success(self, key_id: str) -> None:
        """Mark an API key as working after a successful request."""
        with self._lock:
            for rec in self._db.list_api_key_records():
                if rec.key_id == key_id:
                    rec.status = ApiKeyStatus.WORKING
                    rec.last_error = ""
                    rec.cooldown_until = 0.0
                    rec.request_count += 1
                    rec.last_used_at = utc_now_iso()
                    self._db.upsert_api_key_record(rec)
                    return

    def mark_invalid(self, key_id: str, message: str) -> None:
        """Mark an API key as invalid/unauthorized."""
        safe_msg = redact_secrets(message, self.all_known_secrets())
        with self._lock:
            for rec in self._db.list_api_key_records():
                if rec.key_id == key_id:
                    rec.status = ApiKeyStatus.INVALID
                    rec.last_error = safe_msg
                    self._db.upsert_api_key_record(rec)
                    return

    def mark_rate_limited(self, key_id: str, retry_after_seconds: float, message: str) -> None:
        """
        Record a provider rate-limit / quota response.

        Respects retry instructions by placing both the key and provider dispatch
        into cooldown so keys are never rotated to bypass provider limits.
        """
        safe_msg = redact_secrets(message, self.all_known_secrets())
        cooldown = max(5.0, float(retry_after_seconds))
        until = time.time() + cooldown
        with self._lock:
            for rec in self._db.list_api_key_records():
                if rec.key_id == key_id:
                    rec.status = ApiKeyStatus.RATE_LIMITED
                    rec.cooldown_until = until
                    rec.last_error = safe_msg
                    self._db.upsert_api_key_record(rec)
                    for bucket in (rec.provider, "__default__"):
                        prev_until, _ = self._provider_cooldowns.get(bucket, (0.0, ""))
                        if until > prev_until:
                            self._provider_cooldowns[bucket] = (until, safe_msg)
                    return

    def mark_error(self, key_id: str, message: str) -> None:
        """Record a transient or network error on a key."""
        safe_msg = redact_secrets(message, self.all_known_secrets())
        with self._lock:
            for rec in self._db.list_api_key_records():
                if rec.key_id == key_id:
                    rec.status = ApiKeyStatus.ERROR
                    rec.last_error = safe_msg
                    self._db.upsert_api_key_record(rec)
                    return

    def clear_provider_cooldown(self) -> None:
        """Reset provider-level cooldown (used primarily in tests or manual reset)."""
        with self._lock:
            self._provider_cooldowns.clear()
