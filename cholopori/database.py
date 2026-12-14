"""SQLite local storage for settings, translation history, reading sessions, fonts, and key metadata."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from cholopori.config import get_database_path
from cholopori.models import (
    ApiKeyRecord,
    ApiKeyStatus,
    AppSettings,
    HistoryEntry,
    ReadingSession,
    utc_now_iso,
)


class DatabaseManager:
    """Thread-safe SQLite manager for CholoPori local persistence."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else get_database_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _initialize_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS translation_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    source_text TEXT NOT NULL,
                    translated_text TEXT NOT NULL,
                    document_json TEXT NOT NULL,
                    model_used TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reading_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    source_text TEXT NOT NULL,
                    translated_text TEXT NOT NULL,
                    document_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS custom_fonts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT NOT NULL UNIQUE,
                    family_name TEXT NOT NULL,
                    added_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS api_keys (
                    key_id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    masked_key TEXT NOT NULL,
                    provider TEXT NOT NULL DEFAULT 'cloudflare',
                    account_id TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'untested',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    last_error TEXT NOT NULL DEFAULT '',
                    cooldown_until REAL NOT NULL DEFAULT 0.0,
                    request_count INTEGER NOT NULL DEFAULT 0,
                    last_used_at TEXT NOT NULL DEFAULT '',
                    added_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS encrypted_secrets (
                    key_id TEXT PRIMARY KEY,
                    ciphertext BLOB NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (key_id) REFERENCES api_keys(key_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS word_lexicon (
                    src_lang TEXT NOT NULL,
                    tgt_lang TEXT NOT NULL,
                    word TEXT NOT NULL,
                    translations_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (src_lang, tgt_lang, word)
                );

                CREATE TABLE IF NOT EXISTS word_details_cache (
                    word TEXT PRIMARY KEY,
                    bangla_meaning TEXT NOT NULL,
                    grammatical_identity TEXT NOT NULL,
                    extra_meanings_json TEXT NOT NULL DEFAULT '[]',
                    updated_at TEXT NOT NULL
                );
                """
            )
            # Safe schema migration for existing v1 databases (prior rows were Gemini keys)
            cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(api_keys)").fetchall()}
            if "provider" not in cols:
                conn.execute("ALTER TABLE api_keys ADD COLUMN provider TEXT NOT NULL DEFAULT 'gemini'")
            if "account_id" not in cols:
                conn.execute("ALTER TABLE api_keys ADD COLUMN account_id TEXT NOT NULL DEFAULT ''")

    # ------------------------------------------------------------------
    # Application Settings
    # ------------------------------------------------------------------

    def load_settings(self) -> AppSettings:
        """Load persisted AppSettings or return defaults."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT value_json FROM app_settings WHERE key = ?",
                ("main_settings",),
            ).fetchone()
            if not row:
                return AppSettings()
            try:
                data: dict[str, Any] = json.loads(row["value_json"])
                return AppSettings.from_dict(data)
            except (json.JSONDecodeError, TypeError, ValueError):
                return AppSettings()

    def save_settings(self, settings: AppSettings) -> None:
        """Persist AppSettings to SQLite."""
        payload = json.dumps(settings.to_dict(), ensure_ascii=False)
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                ("main_settings", payload, now),
            )

    def get_meta_value(self, key: str, default: str | None = None) -> str | None:
        """Get a generic string/JSON metadata value."""
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value_json FROM app_settings WHERE key = ?", (key,)).fetchone()
            return str(row["value_json"]) if row else default

    def set_meta_value(self, key: str, value: str) -> None:
        """Set a generic string/JSON metadata value."""
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, value, now),
            )

    # ------------------------------------------------------------------
    # Translation History
    # ------------------------------------------------------------------

    def add_history(
        self,
        title: str,
        source_text: str,
        translated_text: str,
        document_json: str,
        model_used: str = "",
    ) -> int:
        """Insert a translation history entry and return its ID."""
        now = utc_now_iso()
        clean_title = title.strip() or "Untitled Reading"
        with self._lock, self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO translation_history (title, source_text, translated_text, document_json, model_used, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (clean_title, source_text, translated_text, document_json, model_used, now),
            )
            return int(cursor.lastrowid or 0)

    def list_history(self, limit: int = 100) -> list[HistoryEntry]:
        """Return translation history entries ordered newest first."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, source_text, translated_text, document_json, model_used, created_at
                FROM translation_history
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [
                HistoryEntry(
                    entry_id=int(r["id"]),
                    title=str(r["title"]),
                    source_text=str(r["source_text"]),
                    translated_text=str(r["translated_text"]),
                    document_json=str(r["document_json"]),
                    model_used=str(r["model_used"]),
                    created_at=str(r["created_at"]),
                )
                for r in rows
            ]

    def delete_history(self, entry_id: int) -> None:
        """Delete a single translation history entry."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM translation_history WHERE id = ?", (entry_id,))

    def clear_history(self) -> None:
        """Delete all translation history entries."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM translation_history")

    # ------------------------------------------------------------------
    # Reading Sessions
    # ------------------------------------------------------------------

    def save_session(
        self,
        name: str,
        source_text: str,
        translated_text: str,
        document_json: str,
        session_id: int | None = None,
    ) -> int:
        """Create or update a saved reading session."""
        now = utc_now_iso()
        clean_name = name.strip() or "Reading Session"
        with self._lock, self._connect() as conn:
            if session_id is not None:
                cursor = conn.execute(
                    """
                    UPDATE reading_sessions
                    SET name = ?, source_text = ?, translated_text = ?, document_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (clean_name, source_text, translated_text, document_json, now, session_id),
                )
                if cursor.rowcount > 0:
                    return session_id

            cursor = conn.execute(
                """
                INSERT INTO reading_sessions (name, source_text, translated_text, document_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (clean_name, source_text, translated_text, document_json, now),
            )
            return int(cursor.lastrowid or 0)

    def list_sessions(self) -> list[ReadingSession]:
        """List saved reading sessions newest first."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, source_text, translated_text, document_json, updated_at
                FROM reading_sessions
                ORDER BY updated_at DESC, id DESC
                """
            ).fetchall()
            return [
                ReadingSession(
                    session_id=int(r["id"]),
                    name=str(r["name"]),
                    source_text=str(r["source_text"]),
                    translated_text=str(r["translated_text"]),
                    document_json=str(r["document_json"]),
                    updated_at=str(r["updated_at"]),
                )
                for r in rows
            ]

    def delete_session(self, session_id: int) -> None:
        """Delete a saved reading session."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM reading_sessions WHERE id = ?", (session_id,))

    # ------------------------------------------------------------------
    # Custom Fonts
    # ------------------------------------------------------------------

    def add_custom_font(self, file_path: str, family_name: str) -> None:
        """Record an imported custom font file."""
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO custom_fonts (file_path, family_name, added_at)
                VALUES (?, ?, ?)
                ON CONFLICT(file_path) DO UPDATE SET family_name = excluded.family_name
                """,
                (file_path, family_name, now),
            )

    def list_custom_fonts(self) -> list[tuple[str, str]]:
        """Return list of (file_path, family_name)."""
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT file_path, family_name FROM custom_fonts ORDER BY id ASC").fetchall()
            return [(str(r["file_path"]), str(r["family_name"])) for r in rows]

    def remove_custom_font(self, file_path: str) -> None:
        """Remove a custom font entry."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM custom_fonts WHERE file_path = ?", (file_path,))

    # ------------------------------------------------------------------
    # API Key Metadata & Encrypted Secret Fallback
    # ------------------------------------------------------------------

    def upsert_api_key_record(self, record: ApiKeyRecord) -> None:
        """Insert or update metadata for an API key (never stores plaintext key)."""
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO api_keys (
                    key_id, label, masked_key, provider, account_id, status, enabled,
                    last_error, cooldown_until, request_count, last_used_at, added_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(key_id) DO UPDATE SET
                    label = excluded.label,
                    masked_key = excluded.masked_key,
                    provider = excluded.provider,
                    account_id = excluded.account_id,
                    status = excluded.status,
                    enabled = excluded.enabled,
                    last_error = excluded.last_error,
                    cooldown_until = excluded.cooldown_until,
                    request_count = excluded.request_count,
                    last_used_at = excluded.last_used_at
                """,
                (
                    record.key_id,
                    record.label,
                    record.masked_key,
                    record.provider,
                    record.account_id,
                    record.status.value,
                    1 if record.enabled else 0,
                    record.last_error,
                    record.cooldown_until,
                    record.request_count,
                    record.last_used_at,
                    record.added_at,
                ),
            )

    def list_api_key_records(self) -> list[ApiKeyRecord]:
        """List all configured API key metadata records."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT key_id, label, masked_key, provider, account_id, status, enabled,
                       last_error, cooldown_until, request_count, last_used_at, added_at
                FROM api_keys
                ORDER BY added_at ASC
                """
            ).fetchall()
            result: list[ApiKeyRecord] = []
            for r in rows:
                try:
                    status = ApiKeyStatus(str(r["status"]))
                except ValueError:
                    status = ApiKeyStatus.UNTESTED
                result.append(
                    ApiKeyRecord(
                        key_id=str(r["key_id"]),
                        label=str(r["label"]),
                        masked_key=str(r["masked_key"]),
                        provider=str(r["provider"] or "cloudflare"),
                        account_id=str(r["account_id"] or ""),
                        status=status,
                        enabled=bool(r["enabled"]),
                        last_error=str(r["last_error"]),
                        cooldown_until=float(r["cooldown_until"]),
                        request_count=int(r["request_count"]),
                        last_used_at=str(r["last_used_at"]),
                        added_at=str(r["added_at"]),
                    )
                )
            return result

    def delete_api_key_record(self, key_id: str) -> None:
        """Delete an API key record and any fallback secret."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM encrypted_secrets WHERE key_id = ?", (key_id,))
            conn.execute("DELETE FROM api_keys WHERE key_id = ?", (key_id,))

    def save_encrypted_secret(self, key_id: str, ciphertext: bytes) -> None:
        """Store encrypted secret bytes in fallback SQLite table."""
        now = utc_now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO encrypted_secrets (key_id, ciphertext, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key_id) DO UPDATE SET
                    ciphertext = excluded.ciphertext,
                    updated_at = excluded.updated_at
                """,
                (key_id, ciphertext, now),
            )

    def load_encrypted_secret(self, key_id: str) -> bytes | None:
        """Load encrypted secret bytes from fallback SQLite table."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT ciphertext FROM encrypted_secrets WHERE key_id = ?",
                (key_id,),
            ).fetchone()
            return bytes(row["ciphertext"]) if row else None

    def delete_encrypted_secret(self, key_id: str) -> None:
        """Remove encrypted secret bytes from fallback SQLite table."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM encrypted_secrets WHERE key_id = ?", (key_id,))

    # ------------------------------------------------------------------
    # Bilingual Word Lexicon Cache (for instant offline word-to-word alignment)
    # ------------------------------------------------------------------

    def get_lexicon_entries(
        self, src_lang: str, tgt_lang: str, words: list[str]
    ) -> dict[str, list[str]]:
        """Fetch cached word translation lists from SQLite."""
        cleaned = [w for w in dict.fromkeys(w.strip() for w in words) if w]
        if not cleaned:
            return {}
        found: dict[str, list[str]] = {}
        with self._lock, self._connect() as conn:
            # Chunk in 400-item slices to stay well below SQLite variable limits
            for idx in range(0, len(cleaned), 400):
                chunk = cleaned[idx : idx + 400]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"""
                    SELECT word, translations_json
                    FROM word_lexicon
                    WHERE src_lang = ? AND tgt_lang = ? AND word IN ({placeholders})
                    """,
                    [src_lang, tgt_lang, *chunk],
                ).fetchall()
                for r in rows:
                    try:
                        vals = json.loads(r["translations_json"])
                        if isinstance(vals, list):
                            found[str(r["word"])] = [str(v) for v in vals if str(v).strip()]
                    except (json.JSONDecodeError, TypeError):
                        pass
        return found

    def save_lexicon_entries(
        self, src_lang: str, tgt_lang: str, mapping: dict[str, list[str]]
    ) -> None:
        """Persist word translation lists to SQLite cache."""
        if not mapping:
            return
        now = utc_now_iso()
        rows = [
            (src_lang, tgt_lang, word.strip(), json.dumps(vals, ensure_ascii=False), now)
            for word, vals in mapping.items()
            if word.strip() and vals
        ]
        if not rows:
            return
        with self._lock, self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO word_lexicon (src_lang, tgt_lang, word, translations_json, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(src_lang, tgt_lang, word) DO UPDATE SET
                    translations_json = excluded.translations_json,
                    updated_at = excluded.updated_at
                """,
                rows,
            )

    # ------------------------------------------------------------------
    # Word Details Cache (Google Translate meaning + grammatical identity)
    # ------------------------------------------------------------------

    def get_word_details(self, word: str) -> dict[str, Any] | None:
        """Fetch cached Google Translate meaning and grammatical identity for a word."""
        cleaned = word.strip().lower()
        if not cleaned:
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT word, bangla_meaning, grammatical_identity, extra_meanings_json
                FROM word_details_cache
                WHERE word = ?
                """,
                (cleaned,),
            ).fetchone()
            if not row:
                return None
            try:
                extra = json.loads(row["extra_meanings_json"])
                if not isinstance(extra, list):
                    extra = []
            except (json.JSONDecodeError, TypeError):
                extra = []
            return {
                "word": str(row["word"]),
                "bangla_meaning": str(row["bangla_meaning"]),
                "grammatical_identity": str(row["grammatical_identity"]),
                "extra_meanings": [str(x) for x in extra if str(x).strip()],
            }

    def save_word_details(
        self,
        word: str,
        bangla_meaning: str,
        grammatical_identity: str,
        extra_meanings: list[str] | None = None,
    ) -> None:
        """Cache Google Translate meaning and grammatical identity for a word."""
        cleaned = word.strip().lower()
        if not cleaned or not bangla_meaning.strip():
            return
        now = utc_now_iso()
        extra_json = json.dumps(extra_meanings or [], ensure_ascii=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO word_details_cache (
                    word, bangla_meaning, grammatical_identity, extra_meanings_json, updated_at
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(word) DO UPDATE SET
                    bangla_meaning = excluded.bangla_meaning,
                    grammatical_identity = excluded.grammatical_identity,
                    extra_meanings_json = excluded.extra_meanings_json,
                    updated_at = excluded.updated_at
                """,
                (cleaned, bangla_meaning.strip(), grammatical_identity.strip(), extra_json, now),
            )

    def get_word_details_batch(self, words: list[str]) -> dict[str, dict[str, Any]]:
        """Fetch cached word details for many words in chunks."""
        cleaned = [w for w in dict.fromkeys(w.strip().lower() for w in words) if w]
        if not cleaned:
            return {}
        found: dict[str, dict[str, Any]] = {}
        with self._lock, self._connect() as conn:
            for idx in range(0, len(cleaned), 400):
                chunk = cleaned[idx : idx + 400]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"""
                    SELECT word, bangla_meaning, grammatical_identity, extra_meanings_json
                    FROM word_details_cache
                    WHERE word IN ({placeholders})
                    """,
                    chunk,
                ).fetchall()
                for row in rows:
                    try:
                        extra = json.loads(row["extra_meanings_json"])
                        if not isinstance(extra, list):
                            extra = []
                    except (json.JSONDecodeError, TypeError):
                        extra = []
                    w_key = str(row["word"])
                    found[w_key] = {
                        "word": w_key,
                        "bangla_meaning": str(row["bangla_meaning"]),
                        "grammatical_identity": str(row["grammatical_identity"]),
                        "extra_meanings": [str(x) for x in extra if str(x).strip()],
                    }
        return found

    def save_word_details_batch(
        self, entries: list[tuple[str, str, str, list[str]]]
    ) -> None:
        """Persist a batch of (word, bangla_meaning, grammatical_identity, extra_meanings) rows."""
        if not entries:
            return
        now = utc_now_iso()
        rows = [
            (
                word.strip().lower(),
                meaning.strip(),
                grammar.strip(),
                json.dumps(extra or [], ensure_ascii=False),
                now,
            )
            for word, meaning, grammar, extra in entries
            if word.strip() and meaning.strip()
        ]
        if not rows:
            return
        with self._lock, self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO word_details_cache (
                    word, bangla_meaning, grammatical_identity, extra_meanings_json, updated_at
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(word) DO UPDATE SET
                    bangla_meaning = excluded.bangla_meaning,
                    grammatical_identity = excluded.grammatical_identity,
                    extra_meanings_json = excluded.extra_meanings_json,
                    updated_at = excluded.updated_at
                """,
                rows,
            )
