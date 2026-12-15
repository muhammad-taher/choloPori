"""PySide6 UI tests for MainWindow, Read Mode highlighting, Easy Bangla dialog, Settings, and History."""

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from cholopori.alignment_engine import build_aligned_document
from cholopori.api_key_manager import ApiKeyManager
from cholopori.database import DatabaseManager
from cholopori.gemini_service import GeminiService
from cholopori.models import GeminiAlignmentPairSchema, GeminiSentenceTranslationSchema
from cholopori.ocr_service import OCRService
from cholopori.text_segmentation import segment_english_text
from cholopori.ui.explanation_dialog import EasyBanglaDialog
from cholopori.ui.history_dialog import HistoryAndSessionsDialog
from cholopori.ui.main_window import MainWindow
from cholopori.ui.settings_dialog import SettingsDialog
from cholopori.voice_service import VoiceRecognitionService
from cholopori.word_lookup_service import WordLookupService


def test_main_window_offline_read_mode_and_bangla_selection(qtbot, tmp_path):
    db = DatabaseManager(tmp_path / "ui.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    service = GeminiService(mgr)

    win = MainWindow(db=db, key_manager=mgr, gemini_service=service)
    qtbot.addWidget(win)

    source = "Knowledge brings freedom."
    segs = segment_english_text(source)
    doc = build_aligned_document(
        source,
        segs,
        [
            GeminiSentenceTranslationSchema(
                id=1,
                bn_text="জ্ঞান স্বাধীনতা আনে।",
                alignments=[
                    GeminiAlignmentPairSchema(en_phrase="Knowledge", bn_phrase="জ্ঞান"),
                    GeminiAlignmentPairSchema(en_phrase="freedom", bn_phrase="স্বাধীনতা"),
                ],
            )
        ],
    )
    win._load_translation_document(doc, save_to_history=True)
    assert win.bangla_viewer.toPlainText() == "জ্ঞান স্বাধীনতা আনে।"

    # Enable Read Mode and simulate hovering over "freedom"
    win.read_mode_btn.setChecked(True)
    freedom_pos = source.index("freedom") + 2
    win._on_english_hovered(freedom_pos)

    assert len(win.english_editor._read_selections) == 1
    assert len(win.bangla_viewer._read_selections) == 1
    assert "স্বাধীনতা" in win.read_hover_status.text()

    # Verify Bangla selection triggers explainRequested without blocking modal dialog
    win.bangla_viewer.explainRequested.disconnect(win._on_explain_requested)
    received = []
    win.bangla_viewer.explainRequested.connect(lambda txt, s, e: received.append((txt, s, e)))
    cur = win.bangla_viewer.textCursor()
    cur.setPosition(0)
    cur.setPosition(5, cur.MoveMode.KeepAnchor)
    win.bangla_viewer.setTextCursor(cur)
    win.bangla_viewer._trigger_explain_from_selection()
    assert len(received) == 1
    assert received[0][0] == "জ্ঞান"

    # Theme quick switch works offline without API key
    win._on_quick_theme_changed("Midnight")
    assert win.settings.theme_name == "Midnight"

    # Search works in both sections
    total, active = win.english_editor.highlight_search_matches("freedom")
    assert (total, active) == (1, 1)

    win.clear_btn.click()
    assert win.english_editor.toPlainText() == ""
    assert win.bangla_viewer.toPlainText() == ""


def test_dialogs_render_cleanly(qtbot, tmp_path):
    db = DatabaseManager(tmp_path / "dialogs.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    mgr.add_key("AIzaSyUiDialogTestKey123456", label="UI Key")
    service = GeminiService(mgr)
    settings = db.load_settings()

    settings_dlg = SettingsDialog(settings, db, mgr, service)
    qtbot.addWidget(settings_dlg)
    assert settings_dlg.keys_table.rowCount() == 1

    history_dlg = HistoryAndSessionsDialog(db)
    qtbot.addWidget(history_dlg)
    assert history_dlg.tabs.count() == 2

    exp_dlg = EasyBanglaDialog("স্বাধীনতা", bangla_font_family="Kohinoor Bangla")
    qtbot.addWidget(exp_dlg)
    assert exp_dlg.selected_label.text() == "স্বাধীনতা"


def test_font_size_dropdown_palette_and_wide_margins(qtbot, tmp_path):
    db = DatabaseManager(tmp_path / "style.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    win = MainWindow(db=db, key_manager=mgr, gemini_service=GeminiService(mgr))
    qtbot.addWidget(win)
    win.show()

    win.english_editor.setPlainText("Editorial reading width test paragraph with plenty of words.")
    win.bangla_viewer.setPlainText("সম্পাদকীয় পড়ার প্রস্থ পরীক্ষার জন্য একটি দীর্ঘ বাংলা বাক্য।")

    # Increase font size and verify document char format & widget font actually update
    win.settings.english_panel.font_size = 26
    win.settings.bangla_panel.font_size = 24
    win._apply_all_styles()

    en_cur = win.english_editor.textCursor()
    en_cur.setPosition(1)
    assert en_cur.charFormat().fontPointSize() == 26.0
    assert "font-size: 26pt" in win.english_editor.styleSheet()

    bn_cur = win.bangla_viewer.textCursor()
    bn_cur.setPosition(1)
    assert bn_cur.charFormat().fontPointSize() == 24.0
    assert "font-size: 24pt" in win.bangla_viewer.styleSheet()

    # Verify dropdown popup QSS & light theme palette are explicitly styled (not black on macOS dark mode)
    win._on_quick_theme_changed("Newspaper")
    assert "QComboBox QAbstractItemView" in win.styleSheet()
    assert "QMenu::item" in win.styleSheet()
    assert win.palette().window().color().lightness() > 180

    # Verify comfortable wider margins
    assert win.settings.english_panel.max_reading_width >= 1000
    assert win.english_editor.viewportMargins().left() <= 40


def test_read_mode_hover_survives_theme_and_font_changes(qtbot, tmp_path):
    db = DatabaseManager(tmp_path / "read_hover.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    win = MainWindow(db=db, key_manager=mgr, gemini_service=GeminiService(mgr))
    qtbot.addWidget(win)
    win.show()

    source = "Reading editorials daily builds strong vocabulary."
    doc = build_aligned_document(
        source,
        segment_english_text(source),
        [
            GeminiSentenceTranslationSchema(
                id=1,
                bn_text="প্রতিদিন সম্পাদকীয় পড়া শক্তিশালী শব্দভাণ্ডার গড়ে তোলে।",
                alignments=[
                    GeminiAlignmentPairSchema(en_phrase="editorials", bn_phrase="সম্পাদকীয়"),
                    GeminiAlignmentPairSchema(en_phrase="vocabulary", bn_phrase="শব্দভাণ্ডার"),
                ],
            )
        ],
    )
    win._load_translation_document(doc, save_to_history=True)
    win.read_mode_btn.setChecked(True)

    # Changing theme & font size must NOT mark translation dirty or break Read Mode
    win._on_quick_theme_changed("Dark")
    win.settings.english_panel.font_size = 24
    win._apply_all_styles()
    assert win._translation_dirty is False

    # Real mouseMove over "editorials" on viewport highlights both panels
    cur = win.english_editor.textCursor()
    cur.setPosition(source.index("editorials") + 3)
    rect = win.english_editor.cursorRect(cur)
    QTest.mouseMove(win.english_editor.viewport(), rect.center())
    qtbot.wait(20)

    assert len(win.english_editor._read_selections) == 1
    assert len(win.bangla_viewer._read_selections) == 1
    assert "সম্পাদকীয়" in win.read_hover_status.text()


def test_cloudflare_model_selection_in_main_window_and_settings(qtbot, tmp_path):
    db = DatabaseManager(tmp_path / "cf_ui.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    win = MainWindow(db=db, key_manager=mgr)
    qtbot.addWidget(win)

    assert win.settings.ai_provider == "cloudflare"
    assert win.model_quick_combo.count() >= 5

    target_model = "@cf/google/gemma-3-12b-it"
    idx = win.model_quick_combo.findData(target_model)
    assert idx >= 0
    win.model_quick_combo.setCurrentIndex(idx)

    assert win.settings.cloudflare_model == target_model
    assert win.ai_service.model_name == target_model
    assert db.load_settings().cloudflare_model == target_model

    dlg = SettingsDialog(win.settings, db, mgr, win.ai_service)
    qtbot.addWidget(dlg)
    assert dlg._current_provider_id() == "cloudflare"
    assert dlg._selected_model_id() == target_model
    assert dlg.keys_table.columnCount() == 6

    # Switch to Google Translate in status bar -> no API key needed for translation, Cloudflare kept for Easy Bangla
    gt_idx = win.provider_quick_combo.findData("google_translate")
    assert gt_idx >= 0
    win.provider_quick_combo.setCurrentIndex(gt_idx)
    assert win.settings.ai_provider == "google_translate"
    assert win.model_quick_combo.isEnabled() is False
    assert win._ensure_provider_credentials("Translation", for_easy_bangla=False) is True
    assert db.load_settings().ai_provider == "google_translate"

    # Switch to Local Ollama in status bar -> no API key needed
    ol_idx = win.provider_quick_combo.findData("ollama")
    assert ol_idx >= 0
    win.provider_quick_combo.setCurrentIndex(ol_idx)
    assert win.settings.ai_provider == "ollama"
    assert win.model_quick_combo.isEnabled() is True
    assert win._ensure_provider_credentials("Translation", for_easy_bangla=False) is True

    # Switch to Gemini -> no extra Fetch button needed; all available Gemini models load automatically
    assert not hasattr(win, "refresh_models_btn")
    fetched_gem = [("gemini-3.0-flash", "Gemini 3.0 Flash — Next-gen fast model")]
    win.ai_service.fetch_gemini_models = lambda: fetched_gem
    mgr.add_key("AIzaSyQuickFetchTestKey1234", provider="gemini")
    win._allow_auto_fetch_gemini = True

    gem_idx = win.provider_quick_combo.findData("gemini")
    assert gem_idx >= 0
    win.provider_quick_combo.setCurrentIndex(gem_idx)
    qtbot.waitUntil(lambda: win.model_quick_combo.findData("gemini-3.0-flash") >= 0, timeout=3000)
    assert win.model_quick_combo.findData("gemini-flash-latest") >= 0

    dlg_gem = SettingsDialog(win.settings, db, mgr, win.ai_service)
    qtbot.addWidget(dlg_gem)
    assert dlg_gem.fetch_models_btn.isHidden() is True
    assert dlg_gem.model_combo.findData("gemini-3.0-flash") >= 0
    assert dlg_gem.model_combo.findData("gemini-flash-latest") >= 0


def test_word_details_third_panel_hover_and_customization(qtbot, tmp_path):
    db = DatabaseManager(tmp_path / "details_ui.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    db.save_word_details("newspaper", "সংবাদপত্র", "Compound Noun", ["খবরের কাগজ"])
    lookup_svc = WordLookupService(db=db)

    win = MainWindow(db=db, key_manager=mgr, word_lookup_service=lookup_svc)
    qtbot.addWidget(win)
    win.show()

    source = "The newspaper is informative."
    doc = build_aligned_document(
        source,
        segment_english_text(source),
        [
            GeminiSentenceTranslationSchema(
                id=1,
                bn_text="সংবাদপত্রটি তথ্যবহুল।",
                alignments=[],
            )
        ],
    )
    win._load_translation_document(doc, save_to_history=False)
    win.read_mode_btn.setChecked(True)

    # Hover over "newspaper" -> full Bangla sentence highlighted + 3rd panel shows meaning & grammar
    win._on_english_hovered(source.index("newspaper") + 2)

    assert len(win.english_editor._read_selections) == 1
    assert len(win.bangla_viewer._read_selections) == 1
    bn_sel_text = win.bangla_viewer._read_selections[0].cursor.selectedText()
    assert bn_sel_text == "সংবাদপত্রটি তথ্যবহুল।"

    details_plain = win.word_details_panel.toPlainText()
    assert "newspaper" in details_plain
    assert "সংবাদপত্র" in details_plain
    assert "Compound Noun" in details_plain

    # Toggle visibility of 3rd panel
    win.details_toggle_btn.setChecked(False)
    assert win.details_card.isVisible() is False
    assert db.load_settings().show_details_panel is False
    win.details_toggle_btn.setChecked(True)
    assert win.details_card.isVisible() is True

    # Verify SettingsDialog includes the 3rd panel customization tab and persists changes
    dlg = SettingsDialog(win.settings, db, mgr, win.ai_service)
    qtbot.addWidget(dlg)
    assert dlg.tabs.count() == 5
    dlg.details_panel_tab.size_spin.setValue(19)
    dlg._apply_changes()
    assert db.load_settings().details_panel.font_size == 19


def test_history_box_shows_past_20_and_loads_on_click(qtbot, tmp_path):
    db = DatabaseManager(tmp_path / "hist_box.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)

    # Seed 25 history items to verify the History Box caps at the most recent 20
    for i in range(1, 26):
        db.add_history(
            title=f"Article #{i}",
            source_text=f"English article number {i}.",
            translated_text=f"বাংলা প্রবন্ধ নম্বর {i}।",
            document_json="",
            model_used="google-translate",
        )

    win = MainWindow(db=db, key_manager=mgr)
    qtbot.addWidget(win)
    win.show()

    entries = win.history_box_popup.refresh_entries(limit=20)
    assert len(entries) == 20
    assert win.history_box_popup.list_widget.count() == 20
    assert "Article #25" in win.history_box_popup.list_widget.item(0).text()
    assert "Article #6" in win.history_box_popup.list_widget.item(19).text()

    # Click the 2nd item (Article #24) and verify it loads immediately into both panels
    item = win.history_box_popup.list_widget.item(1)
    win.history_box_popup._on_item_clicked(item)
    assert win.english_editor.toPlainText() == "English article number 24."
    assert win.bangla_viewer.toPlainText() == "বাংলা প্রবন্ধ নম্বর 24।"


def test_rotate_90_bed_reading_mode(qtbot, tmp_path):
    db = DatabaseManager(tmp_path / "rotate_ui.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    win = MainWindow(db=db, key_manager=mgr)
    qtbot.addWidget(win)
    win.resize(1100, 760)
    win.show()

    source = "Reading in bed should feel effortless and clear for both eyes. " * 6
    doc = build_aligned_document(
        source,
        segment_english_text(source),
        [
            GeminiSentenceTranslationSchema(
                id=1,
                bn_text="বিছানায় শুয়ে পড়া সহজ হওয়া উচিত।",
                alignments=[],
            )
        ],
    )
    win._load_translation_document(doc, save_to_history=False)
    win.read_mode_btn.setChecked(True)

    assert win.rotatable_workspace.is_rotated() is False
    assert win.rotatable_workspace.rotation_angle() == 0
    assert win.splitter.orientation() == Qt.Orientation.Horizontal

    def _count_dark_text_halves():
        qtbot.wait(30)
        img = win.rotatable_workspace.grab().toImage()
        left = 0
        right = 0
        mid_x = img.width() // 2
        for y in range(0, img.height(), 3):
            for x in range(0, img.width(), 3):
                if img.pixelColor(x, y).lightness() < 90:
                    if x < mid_x:
                        left += 1
                    else:
                        right += 1
        return left, right

    # 1. Click Rotate Left 90° (-90°)
    win.rotate_left_btn.click()
    assert win.rotatable_workspace.is_rotated() is True
    assert win.rotatable_workspace.rotation_angle() == -90
    assert win.rotate_left_btn.isChecked() is True
    assert win.rotate_right_btn.isChecked() is False
    assert win.splitter.orientation() == Qt.Orientation.Vertical
    assert db.load_settings().rotation_angle == -90

    left_px, right_px = _count_dark_text_halves()
    assert left_px + right_px > 200
    assert left_px > right_px

    # Read Mode hover highlighting still works while rotated -90°
    win._on_english_hovered(source.index("bed") + 1)
    assert len(win.english_editor._read_selections) == 1
    assert len(win.bangla_viewer._read_selections) == 1

    # 2. Switch directly to Rotate Right 90° (+90°)
    win.rotate_right_btn.click()
    assert win.rotatable_workspace.is_rotated() is True
    assert win.rotatable_workspace.rotation_angle() == 90
    assert win.rotate_right_btn.isChecked() is True
    assert win.rotate_left_btn.isChecked() is False
    assert db.load_settings().rotation_angle == 90

    left_px_r, right_px_r = _count_dark_text_halves()
    assert left_px_r + right_px_r > 200
    assert right_px_r > left_px_r

    # 3. Click Rotate Right 90° again -> returns cleanly to 0° horizontal mode
    win.rotate_right_btn.click()
    assert win.rotatable_workspace.is_rotated() is False
    assert win.rotatable_workspace.rotation_angle() == 0
    assert win.rotate_left_btn.isChecked() is False
    assert win.rotate_right_btn.isChecked() is False
    assert win.splitter.orientation() == Qt.Orientation.Horizontal
    assert db.load_settings().rotation_angle == 0
    assert win.english_editor.toPlainText() == source


def test_upload_image_ocr_populates_english_panel(qtbot, tmp_path):
    db = DatabaseManager(tmp_path / "ocr_ui.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    img_path = tmp_path / "article.png"
    img_path.write_bytes(b"png")

    stub_ocr = OCRService(ocr_runner=lambda p: "Extracted article from uploaded photo.")
    win = MainWindow(db=db, key_manager=mgr, ocr_service=stub_ocr)
    qtbot.addWidget(win)
    win.show()

    win.bangla_viewer.setPlainText("পুরোনো বাংলা লেখা।")
    win.ocr_images([str(img_path)])

    qtbot.waitUntil(
        lambda: win.english_editor.toPlainText() == "Extracted article from uploaded photo.",
        timeout=5000,
    )
    assert win.bangla_viewer.toPlainText() == ""
    assert "OCR extracted" in win.alignment_badge.text()


def test_voice_mode_highlights_visible_word_and_bangla_phrase(qtbot, tmp_path):
    db = DatabaseManager(tmp_path / "voice_ui.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    db.save_word_details("newspaper", "সংবাদপত্র", "Compound Noun", ["খবরের কাগজ"])
    lookup_svc = WordLookupService(db=db)

    stopped = {"flag": False}

    def fake_stream(stop_event, contextual_words, on_ready, on_words, on_error):
        on_ready(True)
        on_words(["missingword"])
        qtbot.wait(30)
        on_words(["newspaper"])
        stop_event.wait(timeout=5.0)
        stopped["flag"] = True

    voice_svc = VoiceRecognitionService(stream_runner=fake_stream)
    win = MainWindow(
        db=db,
        key_manager=mgr,
        word_lookup_service=lookup_svc,
        voice_service=voice_svc,
    )
    qtbot.addWidget(win)
    win.show()

    source = "Every morning, readers open the newspaper."
    doc = build_aligned_document(
        source,
        segment_english_text(source),
        [
            GeminiSentenceTranslationSchema(
                id=1,
                bn_text="প্রতিদিন সকালে, পাঠকেরা সংবাদপত্র খোলেন।",
                alignments=[],
            )
        ],
    )
    win._load_translation_document(doc, save_to_history=False)
    assert win.read_mode_btn.isChecked() is False

    # Turn Voice Mode ON (without needing Read Mode ON)
    win.voice_mode_btn.click()

    qtbot.waitUntil(lambda: len(win.english_editor._read_selections) == 1, timeout=4000)
    en_sel_text = win.english_editor._read_selections[0].cursor.selectedText()
    bn_sel_text = win.bangla_viewer._read_selections[0].cursor.selectedText()
    assert en_sel_text == "newspaper"
    assert bn_sel_text == "পাঠকেরা সংবাদপত্র খোলেন"

    details_plain = win.word_details_panel.toPlainText()
    assert "newspaper" in details_plain
    assert "সংবাদপত্র" in details_plain
    assert "Compound Noun" in details_plain

    # Turn Voice Mode OFF -> stops listener cleanly
    win.voice_mode_btn.click()
    qtbot.waitUntil(lambda: stopped["flag"] is True, timeout=3000)
    assert win.voice_mode_btn.text() == "Voice Mode"


def test_responsive_layout_preserves_button_text_at_narrow_and_wide_dimensions(qtbot, tmp_path):
    from PySide6.QtWidgets import QApplication

    db = DatabaseManager(tmp_path / "responsive_ui.db")
    mgr = ApiKeyManager(db, vault_key_path=tmp_path / "vault.key", use_keyring=False)
    win = MainWindow(db=db, key_manager=mgr)
    qtbot.addWidget(win)
    win.show()

    header_heights: dict[int, int] = {}
    for w, h in ((760, 580), (1024, 680), (1280, 720), (1600, 900)):
        win.resize(w, h)
        QApplication.processEvents()
        qtbot.wait(30)
        QApplication.processEvents()

        header_heights[w] = win.header_frame.height()
        for btn in win._header_buttons:
            hint = btn.sizeHint()
            assert btn.width() >= hint.width() - 2, (
                f"Button {btn.text()} clipped horizontally at {w}x{h}: "
                f"width={btn.width()} < sizeHint={hint.width()}"
            )
            assert btn.height() >= hint.height() - 2, (
                f"Button {btn.text()} clipped vertically at {w}x{h}: "
                f"height={btn.height()} < sizeHint={hint.height()}"
            )
            assert btn.x() >= 0 and (btn.x() + btn.width()) <= win.header_frame.width() + 2, (
                f"Button {btn.text()} overflowed header at {w}x{h}"
            )

        assert win.ocr_image_btn.width() >= win.ocr_image_btn.sizeHint().width() - 2

    # Narrow viewports wrap header controls into more rows instead of crushing labels
    assert header_heights[760] > header_heights[1600]

    settings_dlg = SettingsDialog(win.settings, db, mgr, win.ai_service)
    qtbot.addWidget(settings_dlg)
    assert settings_dlg.minimumWidth() <= 600
    assert settings_dlg.minimumHeight() <= 460

    history_dlg = HistoryAndSessionsDialog(db)
    qtbot.addWidget(history_dlg)
    assert history_dlg.minimumWidth() <= 600
    assert history_dlg.minimumHeight() <= 460

