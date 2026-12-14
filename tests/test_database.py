"""Tests for SQLite DatabaseManager."""

from cholopori.database import DatabaseManager
from cholopori.models import AppSettings


def test_settings_history_and_sessions_persistence(tmp_path):
    db = DatabaseManager(tmp_path / "test.db")

    settings = AppSettings(
        theme_name="Sepia",
        ai_provider="cloudflare",
        cloudflare_account_id="acct_abc123",
        cloudflare_model="@cf/google/gemma-3-12b-it",
        gemini_model="gemini-2.5-pro",
        auto_translate=True,
    )
    settings.english_panel.font_size = 22
    settings.bangla_panel.font_size = 20
    db.save_settings(settings)

    loaded = db.load_settings()
    assert loaded.theme_name == "Sepia"
    assert loaded.ai_provider == "cloudflare"
    assert loaded.cloudflare_account_id == "acct_abc123"
    assert loaded.cloudflare_model == "@cf/google/gemma-3-12b-it"
    assert loaded.gemini_model == "gemini-2.5-pro"
    assert loaded.auto_translate is True
    assert loaded.english_panel.font_size == 22
    assert loaded.bangla_panel.font_size == 20

    # History CRUD
    hid = db.add_history("Sample Title", "Hello world.", "হ্যালো বিশ্ব।", "{}", "gemini-2.5-flash")
    entries = db.list_history()
    assert len(entries) == 1
    assert entries[0].entry_id == hid
    assert entries[0].title == "Sample Title"

    db.delete_history(hid)
    assert db.list_history() == []

    # Session CRUD
    sid = db.save_session("Morning Reading", "Article", "আর্টিকেল", "{}")
    sessions = db.list_sessions()
    assert len(sessions) == 1
    assert sessions[0].session_id == sid
    db.save_session("Updated Reading", "Article 2", "আর্টিকেল ২", "{}", session_id=sid)
    assert db.list_sessions()[0].name == "Updated Reading"
    db.delete_session(sid)
    assert db.list_sessions() == []
