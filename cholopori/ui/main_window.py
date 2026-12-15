"""Main application window for CholoPori — Cross-Platform English Reading Companion."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence, QResizeEvent, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from cholopori.ai_common import AIServiceError
from cholopori.ai_service import UnifiedAIService
from cholopori.alignment_engine import AlignmentLookupIndex, extract_english_word_bounds
from cholopori.api_key_manager import ApiKeyError, ApiKeyManager
from cholopori.cloudflare_service import CloudflareAIService
from cholopori.config import (
    SUPPORTED_CLOUDFLARE_MODELS,
    SUPPORTED_GEMINI_MODELS,
    SUPPORTED_OLLAMA_MODELS,
    get_resource_path,
)
from cholopori.database import DatabaseManager
from cholopori.gemini_service import GeminiService
from cholopori.models import (
    AppSettings,
    EasyBanglaExplanation,
    TranslationDocument,
    WordLookupResult,
)
from cholopori.ocr_service import OCRError, OCRService
from cholopori.theme_manager import (
    THEME_PRESETS,
    apply_theme_preset,
    build_app_palette,
    build_app_stylesheet,
    load_registered_custom_fonts,
    resolve_default_panel_fonts,
)
from cholopori.ui.bangla_viewer import BanglaTranslationViewer
from cholopori.ui.english_editor import EnglishReadingEditor
from cholopori.ui.explanation_dialog import EasyBanglaDialog
from cholopori.ui.history_dialog import HistoryAndSessionsDialog, HistoryBoxPopup
from cholopori.ui.rotatable_workspace import RotatableWorkspace
from cholopori.ui.settings_dialog import SettingsDialog
from cholopori.ui.widgets import (
    FlowLayout,
    LoadingBanner,
    SearchBarWidget,
    clamp_window_to_screen,
)
from cholopori.ui.word_details_panel import WordDetailsPanel
from cholopori.voice_service import (
    VoiceRecognitionService,
    extract_visible_hints,
    find_spoken_word_match,
)
from cholopori.word_lookup_service import WordLookupService, classify_grammatical_identity


class _TranslationWorker(QThread):
    progress = Signal(int, int)
    completed = Signal(TranslationDocument)
    failed = Signal(str)

    def __init__(
        self,
        service: UnifiedAIService,
        english_text: str,
        round_robin: bool,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._english_text = english_text
        self._round_robin = round_robin

    def run(self) -> None:
        try:
            doc = self._service.translate_and_align(
                self._english_text,
                round_robin=self._round_robin,
                progress_callback=lambda done, total: self.progress.emit(done, total),
            )
            self.completed.emit(doc)
        except (AIServiceError, ApiKeyError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Unexpected translation error: {exc}")


class _ExplanationWorker(QThread):
    completed = Signal(EasyBanglaExplanation)
    failed = Signal(str)

    def __init__(
        self,
        service: UnifiedAIService,
        selected_bangla: str,
        bangla_context: str,
        english_context: str,
        round_robin: bool,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._selected = selected_bangla
        self._bn_ctx = bangla_context
        self._en_ctx = english_context
        self._round_robin = round_robin

    def run(self) -> None:
        try:
            res = self._service.explain_in_easy_bangla(
                self._selected,
                bangla_context=self._bn_ctx,
                english_context=self._en_ctx,
                round_robin=self._round_robin,
            )
            self.completed.emit(res)
        except (AIServiceError, ApiKeyError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Could not generate explanation: {exc}")


class _WordLookupWorker(QThread):
    completed = Signal(int, WordLookupResult)

    def __init__(
        self,
        service: WordLookupService,
        request_id: int,
        word: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._request_id = request_id
        self._word = word

    def run(self) -> None:
        result = self._service.lookup_word(self._word)
        self.completed.emit(self._request_id, result)


class _WordPrefetchWorker(QThread):
    def __init__(self, service: WordLookupService, text: str, parent=None) -> None:
        super().__init__(parent)
        self._service = service
        self._text = text

    def run(self) -> None:
        try:
            self._service.prefetch_words_for_text(self._text)
        except Exception:
            pass


class _VoiceListenerWorker(QThread):
    ready = Signal(bool)
    wordsHeard = Signal(list)
    errorOccurred = Signal(str)
    statusUpdated = Signal(str)

    def __init__(
        self,
        service: VoiceRecognitionService,
        contextual_words: list[str],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._hints = list(contextual_words)
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        self._service.run_session(
            stop_event=self._stop_event,
            contextual_words=self._hints,
            on_ready=lambda on_dev: self.ready.emit(on_dev),
            on_words=lambda words: self.wordsHeard.emit(words),
            on_error=lambda msg: self.errorOccurred.emit(msg),
            on_status=lambda msg: self.statusUpdated.emit(msg),
        )


class _OCRWorker(QThread):
    completed = Signal(str, int)
    failed = Signal(str)

    def __init__(self, service: OCRService, image_paths: list[str], parent=None) -> None:
        super().__init__(parent)
        self._service = service
        self._paths = list(image_paths)

    def run(self) -> None:
        try:
            text = self._service.extract_text_from_images(self._paths)
            self.completed.emit(text, len(self._paths))
        except OCRError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Unexpected OCR error: {exc}")


class _QuickFetchModelsWorker(QThread):
    completed = Signal(str, list)
    failed = Signal(str)

    def __init__(
        self,
        service: UnifiedAIService,
        provider: str,
        target: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._provider = provider
        self._target = target

    def run(self) -> None:
        try:
            if self._provider == "gemini":
                models = self._service.fetch_gemini_models()
            elif self._provider == "ollama":
                models = self._service.fetch_ollama_models(base_url=self._target)
            else:
                models = self._service.fetch_cloudflare_models(account_id=self._target)
            self.completed.emit(self._provider, models)
        except (AIServiceError, ApiKeyError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Could not fetch models: {exc}")


class MainWindow(QMainWindow):
    """Main reading workspace combining English editor, Bangla viewer, Read Mode, and AI services."""

    def __init__(
        self,
        db: DatabaseManager | None = None,
        key_manager: ApiKeyManager | None = None,
        gemini_service: GeminiService | None = None,
        cloudflare_service: CloudflareAIService | None = None,
        ai_service: UnifiedAIService | None = None,
        word_lookup_service: WordLookupService | None = None,
        ocr_service: OCRService | None = None,
        voice_service: VoiceRecognitionService | None = None,
        enable_word_prefetch: bool | None = None,
    ) -> None:
        super().__init__()
        self.db = db or DatabaseManager()
        load_registered_custom_fonts(self.db)

        self.settings: AppSettings = self.db.load_settings()
        resolve_default_panel_fonts(self.settings)

        self.key_manager = key_manager or ApiKeyManager(self.db)
        self.key_manager.import_env_keys_if_empty()

        self.gemini_service = gemini_service or GeminiService(
            self.key_manager, model_name=self.settings.gemini_model
        )
        self.cloudflare_service = cloudflare_service or CloudflareAIService(
            self.key_manager,
            model_name=self.settings.cloudflare_model,
            account_id=self.settings.cloudflare_account_id,
        )
        self.ai_service = ai_service or UnifiedAIService(
            self.key_manager,
            provider=self.settings.ai_provider,
            cloudflare_service=self.cloudflare_service,
            gemini_service=self.gemini_service,
            db=self.db,
        )
        self.ai_service.configure(self.settings)
        self.word_lookup_service = word_lookup_service or WordLookupService(
            db=self.db,
            ollama_base_url=self.settings.ollama_base_url,
            ollama_model=self.settings.ollama_model,
        )
        self.word_lookup_service.configure_ollama(
            self.settings.ollama_base_url, self.settings.ollama_model
        )
        self.ocr_service = ocr_service or OCRService()
        self.voice_service = voice_service or VoiceRecognitionService()
        if enable_word_prefetch is None:
            self._enable_word_prefetch = os.environ.get("PYTEST_CURRENT_TEST") is None
        else:
            self._enable_word_prefetch = bool(enable_word_prefetch)

        self._current_doc: TranslationDocument | None = None
        self._alignment_index = AlignmentLookupIndex(None)
        self._translation_dirty = False
        self._setting_text_programmatically = False
        self._search_index = 0
        self._translation_worker: _TranslationWorker | None = None
        self._ocr_worker: _OCRWorker | None = None
        self._prefetch_worker: _WordPrefetchWorker | None = None
        self._voice_worker: _VoiceListenerWorker | None = None
        self._quick_fetch_worker: _QuickFetchModelsWorker | None = None
        self._gemini_auto_fetch_started = False
        self._allow_auto_fetch_gemini = os.environ.get("PYTEST_CURRENT_TEST") is None
        self._live_cf_models: list[tuple[str, str]] = []
        self._live_ollama_models: list[tuple[str, str]] = []
        self._voice_mode_active = False
        self._last_voice_match: tuple[str, int, float] = ("", -1, 0.0)
        self._explain_workers: list[_ExplanationWorker] = []
        self._word_lookup_workers: list[_WordLookupWorker] = []
        self._word_lookup_seq = 0
        self._pending_lookup_word = ""
        self._last_hovered_word = ""
        self._last_hovered_pos = -1
        self._last_prefetched_hash = ""
        self._last_en_hl_span: tuple[int, int] | None = None
        self._last_bn_hl_span: tuple[int, int] | None = None
        self._saved_horizontal_splitter_sizes: list[int] = list(
            self.settings.splitter_sizes or [640, 640]
        )

        self._word_lookup_timer = QTimer(self)
        self._word_lookup_timer.setSingleShot(True)
        self._word_lookup_timer.setInterval(180)
        self._word_lookup_timer.timeout.connect(self._dispatch_word_lookup)

        self._auto_translate_timer = QTimer(self)
        self._auto_translate_timer.setSingleShot(True)
        self._auto_translate_timer.timeout.connect(self._on_auto_translate_timeout)

        self.setWindowTitle("CholoPori — English Reading & Bangla Companion")
        clamp_window_to_screen(
            self,
            self.settings.window_width,
            self.settings.window_height,
            min_w=640,
            min_h=480,
        )

        self._build_ui()
        self._setup_shortcuts()
        self._apply_all_styles()
        self._update_responsive_layout()
        if self.settings.rotation_angle in (-90, 90):
            self.set_rotation_angle(self.settings.rotation_angle)
        self._restore_last_workspace()
        self._update_status_counts()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Responsive wrapping editorial header / toolbar
        header = QFrame()
        header.setObjectName("HeaderBanner")
        header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        header_layout = FlowLayout(header, margin=10, h_spacing=7, v_spacing=6)
        self.header_frame = header
        self.header_layout = header_layout

        self.brand_widget = QWidget()
        self.brand_widget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        brand_box = QVBoxLayout(self.brand_widget)
        brand_box.setContentsMargins(2, 0, 8, 0)
        brand_box.setSpacing(0)
        title_lbl = QLabel("CholoPori")
        title_lbl.setObjectName("BrandTitle")
        self.brand_subtitle_lbl = QLabel("English Reading & Bangla Companion")
        self.brand_subtitle_lbl.setObjectName("BrandSubtitle")
        brand_box.addWidget(title_lbl)
        brand_box.addWidget(self.brand_subtitle_lbl)
        header_layout.addWidget(self.brand_widget)

        fixed_btn_policy = QSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

        # Primary Reading & Translation Controls
        self.translate_btn = QPushButton("Translate")
        self.translate_btn.setObjectName("PrimaryButton")
        self.translate_btn.setToolTip("Translate English text to Bangla with word alignment (Ctrl/Cmd+Enter)")
        self.translate_btn.clicked.connect(self.translate_current_text)

        self.read_mode_btn = QPushButton("Read Mode")
        self.read_mode_btn.setObjectName("ReadModeButton")
        self.read_mode_btn.setCheckable(True)
        self.read_mode_btn.setChecked(self.settings.read_mode_enabled)
        self.read_mode_btn.setToolTip(
            "Toggle instant sentence highlighting & word details on hover (Ctrl/Cmd+R)"
        )
        self.read_mode_btn.toggled.connect(self._on_read_mode_toggled)

        self.voice_mode_btn = QPushButton("Voice Mode")
        self.voice_mode_btn.setObjectName("VoiceModeButton")
        self.voice_mode_btn.setCheckable(True)
        self.voice_mode_btn.setToolTip(
            "Continuously listen and highlight spoken English words visible on screen (Ctrl/Cmd+Shift+V)"
        )
        self.voice_mode_btn.toggled.connect(self._on_voice_mode_toggled)

        self.details_toggle_btn = QPushButton("Word Details")
        self.details_toggle_btn.setCheckable(True)
        self.details_toggle_btn.setChecked(self.settings.show_details_panel)
        self.details_toggle_btn.setToolTip(
            "Show or hide the compact Word Details panel (Google Translate meaning & grammatical identity)"
        )
        self.details_toggle_btn.toggled.connect(self._on_details_panel_toggled)

        self.history_btn = QPushButton("History")
        self.history_btn.setToolTip("View and load the past 20 translation results (Ctrl/Cmd+H)")
        self.history_btn.clicked.connect(self.toggle_history_box)

        self.history_box_popup = HistoryBoxPopup(self.db, parent=self)
        self.history_box_popup.entrySelected.connect(self._restore_from_saved_json)
        self.history_box_popup.manageRequested.connect(lambda: self.open_history_dialog(0))

        self.clear_btn = QPushButton("Clear")
        self.clear_btn.setToolTip("Clear both English and Bangla reading panels")
        self.clear_btn.clicked.connect(self.clear_both_sections)

        # Quick Theme Switcher (kept together in one container so label never separates)
        theme_group = QWidget()
        theme_group.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        theme_group_lay = QHBoxLayout(theme_group)
        theme_group_lay.setContentsMargins(2, 0, 2, 0)
        theme_group_lay.setSpacing(5)
        theme_lbl = QLabel("Theme:")
        theme_lbl.setObjectName("BrandSubtitle")
        self.theme_quick_combo = QComboBox()
        self.theme_quick_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for tname in THEME_PRESETS:
            self.theme_quick_combo.addItem(tname)
        self.theme_quick_combo.setCurrentText(self.settings.theme_name)
        self.theme_quick_combo.currentTextChanged.connect(self._on_quick_theme_changed)
        theme_group_lay.addWidget(theme_lbl)
        theme_group_lay.addWidget(self.theme_quick_combo)

        # File & Sessions dropdown button
        self.file_menu_btn = QToolButton()
        self.file_menu_btn.setText("Article & Sessions")
        self.file_menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        file_menu = QMenu(self)
        act_open = file_menu.addAction("Import .txt File...")
        act_open.triggered.connect(self.import_txt_file)
        act_ocr = file_menu.addAction("Import Image (OCR)...")
        act_ocr.triggered.connect(self.upload_image_for_ocr)
        act_sample = file_menu.addAction("Load Sample Article")
        act_sample.triggered.connect(self.load_sample_article)
        act_export = file_menu.addAction("Export Translation...")
        act_export.triggered.connect(self.export_translation)
        file_menu.addSeparator()
        act_save_sess = file_menu.addAction("Save Reading Session...")
        act_save_sess.triggered.connect(self.save_current_session)
        act_history = file_menu.addAction("History & Saved Sessions...")
        act_history.triggered.connect(lambda: self.open_history_dialog(0))
        file_menu.addSeparator()
        act_clear = file_menu.addAction("Clear Both Sections")
        act_clear.triggered.connect(self.clear_both_sections)
        self.file_menu_btn.setMenu(file_menu)

        self.find_btn = QPushButton("Find")
        self.find_btn.setToolTip("Search in English or Bangla text (Ctrl/Cmd+F)")
        self.find_btn.clicked.connect(self._toggle_search_bar)

        self.fullscreen_btn = QPushButton("Full Screen")
        self.fullscreen_btn.setCheckable(True)
        self.fullscreen_btn.setToolTip("Toggle distraction-free full-screen reading (F11)")
        self.fullscreen_btn.clicked.connect(self.toggle_fullscreen)

        self.rotate_left_btn = QPushButton("Rotate Left 90°")
        self.rotate_left_btn.setCheckable(True)
        self.rotate_left_btn.setToolTip(
            "Rotate reading area 90° left (counter-clockwise) for lying on your left side (Ctrl/Cmd+Shift+L)"
        )
        self.rotate_left_btn.clicked.connect(self._on_rotate_left_clicked)

        self.rotate_right_btn = QPushButton("Rotate Right 90°")
        self.rotate_right_btn.setCheckable(True)
        self.rotate_right_btn.setToolTip(
            "Rotate reading area 90° right (clockwise) for lying on your right side (Ctrl/Cmd+Shift+R)"
        )
        self.rotate_right_btn.clicked.connect(self._on_rotate_right_clicked)

        self.settings_btn = QPushButton("Settings")
        self.settings_btn.setToolTip("Customize fonts, themes, backgrounds, and AI models / tokens")
        self.settings_btn.clicked.connect(lambda: self.open_settings_dialog(0))

        self._header_buttons = [
            self.translate_btn,
            self.read_mode_btn,
            self.voice_mode_btn,
            self.details_toggle_btn,
            self.history_btn,
            self.clear_btn,
            self.file_menu_btn,
            self.find_btn,
            self.fullscreen_btn,
            self.rotate_left_btn,
            self.rotate_right_btn,
            self.settings_btn,
        ]
        for btn in self._header_buttons:
            btn.setSizePolicy(fixed_btn_policy)

        for widget in (
            self.translate_btn,
            self.read_mode_btn,
            self.voice_mode_btn,
            self.details_toggle_btn,
            self.history_btn,
            self.clear_btn,
            theme_group,
            self.file_menu_btn,
            self.find_btn,
            self.fullscreen_btn,
            self.rotate_left_btn,
            self.rotate_right_btn,
            self.settings_btn,
        ):
            header_layout.addWidget(widget)

        main_layout.addWidget(header)

        # Workspace body
        body_widget = QWidget()
        body_layout = QVBoxLayout(body_widget)
        body_layout.setContentsMargins(10, 10, 10, 8)
        body_layout.setSpacing(8)

        self.loading_banner = LoadingBanner()
        body_layout.addWidget(self.loading_banner)

        self.search_bar = SearchBarWidget()
        self.search_bar.hide()
        self.search_bar.searchChanged.connect(self._on_search_changed)
        self.search_bar.nextRequested.connect(lambda: self._step_search(1))
        self.search_bar.prevRequested.connect(lambda: self._step_search(-1))
        self.search_bar.closed.connect(self._clear_search_highlights)
        body_layout.addWidget(self.search_bar)

        # Dual side-by-side panels
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)

        # Left Panel: English
        en_card = QFrame()
        en_card.setObjectName("PanelContainer")
        en_card.setMinimumWidth(200)
        en_card_lay = QVBoxLayout(en_card)
        en_card_lay.setContentsMargins(0, 0, 0, 0)
        en_card_lay.setSpacing(0)

        en_top = QFrame()
        en_top.setObjectName("PanelTopBar")
        en_top_lay = QHBoxLayout(en_top)
        en_top_lay.setContentsMargins(12, 6, 10, 6)
        en_top_lay.setSpacing(6)
        en_lbl = QLabel("ENGLISH TEXT")
        en_lbl.setObjectName("PanelHeaderLabel")
        self.en_stats_lbl = QLabel("0 words")
        self.en_stats_lbl.setObjectName("BrandSubtitle")
        self.en_stats_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.en_stats_lbl.setMinimumWidth(0)
        self.en_stats_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.ocr_image_btn = QPushButton("Upload Image")
        self.ocr_image_btn.setObjectName("CompactButton")
        self.ocr_image_btn.setSizePolicy(fixed_btn_policy)
        self.ocr_image_btn.setToolTip("Upload image(s) to extract English text via OCR (Ctrl/Cmd+I)")
        self.ocr_image_btn.clicked.connect(self.upload_image_for_ocr)
        copy_en_btn = QPushButton("Copy")
        copy_en_btn.setObjectName("CompactButton")
        copy_en_btn.setSizePolicy(fixed_btn_policy)
        copy_en_btn.setToolTip("Copy English text")
        copy_en_btn.clicked.connect(self._copy_english)
        en_top_lay.addWidget(en_lbl)
        en_top_lay.addWidget(self.en_stats_lbl, 1)
        en_top_lay.addWidget(self.ocr_image_btn)
        en_top_lay.addWidget(copy_en_btn)

        self.english_editor = EnglishReadingEditor()
        self.english_editor.set_read_mode(self.settings.read_mode_enabled)
        self.english_editor.textChanged.connect(self._on_english_text_changed)
        self.english_editor.hoveredCharChanged.connect(self._on_english_hovered)
        self.english_editor.imageDropped.connect(self.ocr_images)

        en_card_lay.addWidget(en_top)
        en_card_lay.addWidget(self.english_editor, 1)

        # Right Panel: Bangla
        bn_card = QFrame()
        bn_card.setObjectName("PanelContainer")
        bn_card.setMinimumWidth(200)
        bn_card_lay = QVBoxLayout(bn_card)
        bn_card_lay.setContentsMargins(0, 0, 0, 0)
        bn_card_lay.setSpacing(0)

        bn_top = QFrame()
        bn_top.setObjectName("PanelTopBar")
        bn_top_lay = QHBoxLayout(bn_top)
        bn_top_lay.setContentsMargins(12, 6, 10, 6)
        bn_top_lay.setSpacing(6)
        bn_lbl = QLabel("BANGLA TRANSLATION")
        bn_lbl.setObjectName("PanelHeaderLabel")
        self.alignment_badge = QLabel("Not translated")
        self.alignment_badge.setObjectName("BrandSubtitle")
        self.alignment_badge.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.alignment_badge.setMinimumWidth(0)
        self.alignment_badge.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        copy_bn_btn = QPushButton("Copy")
        copy_bn_btn.setObjectName("CompactButton")
        copy_bn_btn.setSizePolicy(fixed_btn_policy)
        copy_bn_btn.setToolTip("Copy Bangla translation")
        copy_bn_btn.clicked.connect(self._copy_bangla)
        bn_top_lay.addWidget(bn_lbl)
        bn_top_lay.addWidget(self.alignment_badge, 1)
        bn_top_lay.addWidget(copy_bn_btn)

        self.bangla_viewer = BanglaTranslationViewer()
        self.bangla_viewer.explainRequested.connect(self._on_explain_requested)

        bn_card_lay.addWidget(bn_top)
        bn_card_lay.addWidget(self.bangla_viewer, 1)

        # 3rd Customizable Panel: Compact Word Details card tucked below the Bangla panel
        self.details_card = QFrame()
        self.details_card.setObjectName("PanelContainer")
        self.details_card.setMinimumHeight(70)
        details_card_lay = QVBoxLayout(self.details_card)
        details_card_lay.setContentsMargins(0, 0, 0, 0)
        details_card_lay.setSpacing(0)

        details_top = QFrame()
        details_top.setObjectName("PanelTopBar")
        details_top_lay = QHBoxLayout(details_top)
        details_top_lay.setContentsMargins(12, 4, 8, 4)
        details_top_lay.setSpacing(6)
        details_lbl = QLabel("WORD DETAILS")
        details_lbl.setObjectName("PanelHeaderLabel")
        self.details_status_lbl = QLabel("Hover a word in Read Mode")
        self.details_status_lbl.setObjectName("BrandSubtitle")
        self.details_status_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.details_status_lbl.setMinimumWidth(0)
        self.details_status_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        customize_details_btn = QPushButton("Style")
        customize_details_btn.setObjectName("CompactButton")
        customize_details_btn.setSizePolicy(fixed_btn_policy)
        customize_details_btn.setToolTip("Customize fonts, colors, background, and layout of Word Details")
        customize_details_btn.clicked.connect(lambda: self.open_settings_dialog(3))
        details_top_lay.addWidget(details_lbl)
        details_top_lay.addWidget(self.details_status_lbl, 1)
        details_top_lay.addWidget(customize_details_btn)

        self.word_details_panel = WordDetailsPanel()
        self.word_details_panel.setMinimumHeight(76)
        details_card_lay.addWidget(details_top)
        details_card_lay.addWidget(self.word_details_panel, 1)

        # Right column: Bangla translation on top + compact Word Details neatly below
        self.vertical_splitter = QSplitter(Qt.Orientation.Vertical)
        self.vertical_splitter.setChildrenCollapsible(False)
        self.vertical_splitter.addWidget(bn_card)
        self.vertical_splitter.addWidget(self.details_card)
        if (
            len(self.settings.vertical_splitter_sizes) == 2
            and sum(self.settings.vertical_splitter_sizes) > 0
        ):
            self.vertical_splitter.setSizes(self.settings.vertical_splitter_sizes)
        else:
            self.vertical_splitter.setSizes([660, 125])

        self.details_card.setVisible(self.settings.show_details_panel)

        self.splitter.addWidget(en_card)
        self.splitter.addWidget(self.vertical_splitter)
        if len(self.settings.splitter_sizes) == 2 and sum(self.settings.splitter_sizes) > 0:
            self.splitter.setSizes(self.settings.splitter_sizes)
        else:
            self.splitter.setSizes([640, 640])

        self.rotatable_workspace = RotatableWorkspace(self.splitter)
        body_layout.addWidget(self.rotatable_workspace, 1)

        main_layout.addWidget(body_widget, 1)

        # Status Bar with quick AI provider & model switchers
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.read_hover_status = QLabel("")
        self.read_hover_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.read_hover_status.setMinimumWidth(60)

        self.provider_quick_combo = QComboBox()
        self.provider_quick_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.provider_quick_combo.setMinimumContentsLength(10)
        self.provider_quick_combo.setMinimumWidth(120)
        self.provider_quick_combo.setMaximumWidth(190)
        self.provider_quick_combo.addItem("Cloudflare AI", "cloudflare")
        self.provider_quick_combo.addItem("Google Translate (Instant)", "google_translate")
        self.provider_quick_combo.addItem("Local Ollama (Offline)", "ollama")
        self.provider_quick_combo.addItem("Gemini", "gemini")
        self.provider_quick_combo.setToolTip(
            "Switch translation engine (Google Translate = instant free; Easy Bangla uses Cloudflare)"
        )
        self.provider_quick_combo.currentIndexChanged.connect(self._on_quick_provider_changed)

        self.model_quick_combo = QComboBox()
        self.model_quick_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.model_quick_combo.setMinimumContentsLength(12)
        self.model_quick_combo.setMinimumWidth(140)
        self.model_quick_combo.setMaximumWidth(280)
        self.model_quick_combo.setToolTip("Switch active AI model (configure provider/tokens in Settings)")
        self.model_quick_combo.currentIndexChanged.connect(self._on_quick_model_changed)

        self.status_bar.addWidget(self.read_hover_status, 1)
        self.status_bar.addPermanentWidget(self.provider_quick_combo)
        self.status_bar.addPermanentWidget(self.model_quick_combo)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.translate_current_text)
        QShortcut(QKeySequence("Ctrl+Enter"), self, activated=self.translate_current_text)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.read_mode_btn.toggle)
        QShortcut(QKeySequence("Ctrl+Shift+V"), self, activated=self.voice_mode_btn.toggle)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._toggle_search_bar)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.import_txt_file)
        QShortcut(QKeySequence("Ctrl+I"), self, activated=self.upload_image_for_ocr)
        QShortcut(QKeySequence("Ctrl+S"), self, activated=self.save_current_session)
        QShortcut(QKeySequence("Ctrl+H"), self, activated=self.toggle_history_box)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=lambda: self.open_settings_dialog(0))
        QShortcut(
            QKeySequence("Ctrl+E"),
            self,
            activated=self.bangla_viewer._trigger_explain_from_selection,
        )
        QShortcut(QKeySequence("F11"), self, activated=self.toggle_fullscreen)
        QShortcut(QKeySequence("Ctrl+Shift+L"), self, activated=self._on_rotate_left_clicked)
        QShortcut(QKeySequence("Ctrl+Shift+R"), self, activated=self._on_rotate_right_clicked)
        QShortcut(QKeySequence("Escape"), self, activated=self._on_escape_pressed)

    # ------------------------------------------------------------------
    # Styling & Settings
    # ------------------------------------------------------------------

    def _apply_all_styles(self) -> None:
        preset = THEME_PRESETS.get(self.settings.theme_name, THEME_PRESETS["Newspaper"])
        palette = build_app_palette(preset)
        qss = build_app_stylesheet(preset)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setPalette(palette)
            app.setStyleSheet(qss)
        self.setPalette(palette)
        self.setStyleSheet(qss)
        self.english_editor.apply_panel_style(self.settings.english_panel)
        self.bangla_viewer.apply_panel_style(self.settings.bangla_panel)
        self.word_details_panel.apply_panel_style(self.settings.details_panel)
        self.rotatable_workspace.set_background_color(preset.chrome_bg)
        self._sync_quick_model_combo()

        self.theme_quick_combo.blockSignals(True)
        self.theme_quick_combo.setCurrentText(preset.name)
        self.theme_quick_combo.blockSignals(False)
        self.header_frame.updateGeometry()

    def _sync_quick_model_combo(self) -> None:
        provider = self.settings.ai_provider
        self.provider_quick_combo.blockSignals(True)
        p_idx = self.provider_quick_combo.findData(provider)
        if p_idx >= 0:
            self.provider_quick_combo.setCurrentIndex(p_idx)
        self.provider_quick_combo.blockSignals(False)

        self.model_quick_combo.blockSignals(True)
        self.model_quick_combo.clear()
        if provider == "google_translate":
            self.model_quick_combo.addItem(
                "Instant + Word Links • Easy Bangla via Cloudflare", "google-translate"
            )
            self.model_quick_combo.setEnabled(False)
            self.model_quick_combo.blockSignals(False)
            return

        self.model_quick_combo.setEnabled(True)
        if provider == "cloudflare":
            catalog = self._merge_model_catalogs(
                SUPPORTED_CLOUDFLARE_MODELS, self._live_cf_models
            )
            active = self.settings.cloudflare_model
        elif provider == "ollama":
            catalog = self._merge_model_catalogs(
                SUPPORTED_OLLAMA_MODELS, self._live_ollama_models
            )
            active = self.settings.ollama_model
        else:
            catalog = self._merge_model_catalogs(
                self.ai_service.gemini.cached_live_models, SUPPORTED_GEMINI_MODELS
            )
            active = self.settings.gemini_model

        for model_id, desc in catalog:
            short_desc = desc.split("—")[0].strip()
            self.model_quick_combo.addItem(f"{short_desc} ({model_id})", model_id)

        idx = self.model_quick_combo.findData(active)
        if idx < 0 and active:
            self.model_quick_combo.addItem(active, active)
            idx = self.model_quick_combo.count() - 1
        if idx >= 0:
            self.model_quick_combo.setCurrentIndex(idx)
        self.model_quick_combo.blockSignals(False)

        if provider == "gemini":
            self._auto_fetch_gemini_models_if_needed()

    @staticmethod
    def _merge_model_catalogs(
        primary: list[tuple[str, str]],
        secondary: list[tuple[str, str]],
    ) -> list[tuple[str, str]]:
        merged: list[tuple[str, str]] = []
        seen: set[str] = set()
        for model_id, desc in [*primary, *secondary]:
            if model_id and model_id not in seen:
                seen.add(model_id)
                merged.append((model_id, desc))
        return merged

    def _auto_fetch_gemini_models_if_needed(self, *, force: bool = False) -> None:
        if not force and (
            not self._allow_auto_fetch_gemini
            or self._gemini_auto_fetch_started
            or self.ai_service.gemini.cached_live_models
        ):
            return
        if not self.key_manager.list_keys(provider="gemini"):
            return
        if self._quick_fetch_worker and self._quick_fetch_worker.isRunning():
            return
        self._gemini_auto_fetch_started = True
        worker = _QuickFetchModelsWorker(self.ai_service, "gemini", "", self)
        worker.completed.connect(self._on_quick_fetch_models_done)
        worker.failed.connect(lambda _err: None)
        self._quick_fetch_worker = worker
        worker.start()

    def _on_quick_fetch_models_done(self, provider: str, models: list) -> None:
        if provider == "gemini":
            self.ai_service.gemini.cached_live_models = list(models)
        elif provider == "ollama":
            self._live_ollama_models = list(models)
        elif provider == "cloudflare":
            self._live_cf_models = list(models)
        if self.settings.ai_provider == provider:
            self._sync_quick_model_combo()

    def _on_quick_provider_changed(self, _index: int) -> None:
        provider = str(self.provider_quick_combo.currentData() or "cloudflare")
        if provider == self.settings.ai_provider:
            return
        self.settings.ai_provider = provider
        self.db.save_settings(self.settings)
        self.ai_service.configure(self.settings)
        self.word_lookup_service.configure_ollama(
            self.settings.ollama_base_url, self.settings.ollama_model
        )
        self._sync_quick_model_combo()
        if provider == "google_translate":
            self.read_hover_status.setText(
                "Switched to Google Translate (instant + word links; Easy Bangla via Cloudflare)."
            )
        elif provider == "ollama":
            self.read_hover_status.setText(
                f"Switched to Local Ollama ({self.settings.ollama_model})."
            )
        elif provider == "cloudflare":
            self.read_hover_status.setText(
                f"Switched to Cloudflare AI ({self.settings.cloudflare_model})."
            )
        else:
            self.read_hover_status.setText(
                f"Switched to Gemini ({self.settings.gemini_model})."
            )

    def _on_quick_model_changed(self, _index: int) -> None:
        if self.settings.ai_provider == "google_translate":
            return
        model_id = str(self.model_quick_combo.currentData() or "").strip()
        if not model_id:
            return
        if self.settings.ai_provider == "cloudflare":
            self.settings.cloudflare_model = model_id
        elif self.settings.ai_provider == "ollama":
            self.settings.ollama_model = model_id
        else:
            self.settings.gemini_model = model_id
        self.db.save_settings(self.settings)
        self.ai_service.configure(self.settings)
        self.word_lookup_service.configure_ollama(
            self.settings.ollama_base_url, self.settings.ollama_model
        )
        self.read_hover_status.setText(f"Switched model to {model_id}")

    def _on_quick_theme_changed(self, theme_name: str) -> None:
        apply_theme_preset(self.settings, theme_name)
        self.db.save_settings(self.settings)
        self._apply_all_styles()

    def open_settings_dialog(self, initial_tab: int = 0) -> None:
        dlg = SettingsDialog(
            settings=self.settings,
            db=self.db,
            key_manager=self.key_manager,
            ai_service=self.ai_service,
            initial_tab=initial_tab,
            parent=self,
        )
        dlg.settingsApplied.connect(self._on_settings_applied)
        dlg.exec()

    def _on_settings_applied(self, updated: AppSettings) -> None:
        self.settings = updated
        self.ai_service.configure(updated)
        self.word_lookup_service.configure_ollama(
            updated.ollama_base_url, updated.ollama_model
        )
        self._apply_all_styles()

    # ------------------------------------------------------------------
    # Translation & Auto-Translation
    # ------------------------------------------------------------------

    def _on_english_text_changed(self) -> None:
        self._update_status_counts()
        if self._setting_text_programmatically:
            return

        current_text = self.english_editor.toPlainText()
        if self._current_doc is not None:
            if current_text == self._current_doc.source_text:
                self._translation_dirty = False
                self.alignment_badge.setText(
                    f"{len(self._current_doc.segments)} sentences • synchronized Read Mode"
                )
            else:
                self._translation_dirty = True
                self.alignment_badge.setText("Edited — re-translate to update alignment")
                self._last_en_hl_span = None
                self._last_bn_hl_span = None
                self.english_editor.clear_read_selections()
                self.bangla_viewer.clear_read_selections()

        if self.settings.auto_translate and current_text.strip():
            self._auto_translate_timer.start(self.settings.auto_translate_delay_ms)

    def _on_auto_translate_timeout(self) -> None:
        if self._translation_worker and self._translation_worker.isRunning():
            return
        if self.english_editor.toPlainText().strip():
            self.translate_current_text()

    def _ensure_provider_credentials(
        self, feature_name: str, *, for_easy_bangla: bool = False
    ) -> bool:
        """Verify the target provider has configured credentials (Google Translate needs none)."""
        provider = self.settings.ai_provider
        if provider == "ollama":
            return True
        if provider == "google_translate":
            if not for_easy_bangla:
                return True
            # Easy Bangla explanations stay on Cloudflare when Google Translate is selected
            provider = "cloudflare"

        keys = self.key_manager.list_keys(provider=provider)
        if not keys:
            if provider == "cloudflare":
                msg = (
                    f"{feature_name} uses Cloudflare Workers AI (Free Tier).\n\n"
                    "No Cloudflare API Token is configured yet. Open Settings → AI Provider & Models "
                    "to enter your Cloudflare Account ID and API Token?"
                )
            else:
                msg = (
                    f"{feature_name} is currently set to Gemini.\n\n"
                    "No Gemini API key is configured yet. Open Settings → AI Provider & Models to add one?"
                )
            ans = QMessageBox.question(self, "AI Credentials Needed", msg)
            if ans == QMessageBox.StandardButton.Yes:
                self.open_settings_dialog(4)
            return False

        if provider == "cloudflare":
            has_account = bool(
                self.settings.cloudflare_account_id.strip()
                or os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
                or any(k.account_id.strip() for k in keys)
            )
            if not has_account:
                ans = QMessageBox.question(
                    self,
                    "Cloudflare Account ID Needed",
                    "Please enter your Cloudflare Account ID in Settings → AI Provider & Models.\n\nOpen Settings now?",
                )
                if ans == QMessageBox.StandardButton.Yes:
                    self.open_settings_dialog(4)
                return False
        return True

    def translate_current_text(self) -> None:
        text = self.english_editor.toPlainText()
        if not text.strip():
            QMessageBox.information(
                self,
                "Nothing to Translate",
                "Please type or paste some English text in the left panel first.",
            )
            return

        if self._translation_worker and self._translation_worker.isRunning():
            return

        if not self._ensure_provider_credentials("Translation", for_easy_bangla=False):
            return

        if self.settings.ai_provider == "google_translate":
            banner_msg = "Translating instantly with Google Translate & building word links..."
        elif self.settings.ai_provider == "ollama":
            banner_msg = f"Translating locally with Ollama ({self.settings.active_model()})..."
        elif self.settings.ai_provider == "cloudflare":
            banner_msg = f"Translating and aligning with Cloudflare AI ({self.settings.active_model()})..."
        else:
            banner_msg = f"Translating and aligning with Gemini ({self.settings.active_model()})..."

        self.translate_btn.setEnabled(False)
        self.loading_banner.start(banner_msg)
        self.read_hover_status.setText("Translating...")

        worker = _TranslationWorker(
            service=self.ai_service,
            english_text=text,
            round_robin=self.settings.round_robin_keys,
            parent=self,
        )
        worker.progress.connect(self._on_translation_progress)
        worker.completed.connect(self._on_translation_completed)
        worker.failed.connect(self._on_translation_failed)
        self._translation_worker = worker
        worker.start()

    def _on_translation_progress(self, done: int, total: int) -> None:
        if total > 1:
            self.loading_banner.update_progress(
                f"Translating sections ({done}/{total} completed)...",
                done,
                total,
            )

    def _on_translation_completed(self, doc: TranslationDocument) -> None:
        self.loading_banner.stop()
        self.translate_btn.setEnabled(True)
        self._load_translation_document(doc, save_to_history=True)
        if "Ollama fallback" in doc.model_used:
            self.read_hover_status.setText(
                "Google Translate unavailable — translated locally with Ollama."
            )
        else:
            self.read_hover_status.setText("Translation complete.")

    def _on_translation_failed(self, error_message: str) -> None:
        self.loading_banner.stop()
        self.translate_btn.setEnabled(True)
        self.read_hover_status.setText("Translation failed.")
        QMessageBox.warning(self, "Translation Error", error_message)

    def _load_translation_document(
        self, doc: TranslationDocument, *, save_to_history: bool = False
    ) -> None:
        self._current_doc = doc
        self._translation_dirty = False
        self._alignment_index = AlignmentLookupIndex(doc)
        self._last_en_hl_span = None
        self._last_bn_hl_span = None

        self._setting_text_programmatically = True
        try:
            if self.english_editor.toPlainText() != doc.source_text:
                self.english_editor.setPlainText(doc.source_text)
            self.bangla_viewer.setPlainText(doc.translated_text)
        finally:
            self._setting_text_programmatically = False

        self.alignment_badge.setText(
            f"{len(doc.segments)} sentences • synchronized Read Mode"
        )
        self._update_status_counts()
        self._start_word_prefetch(doc.source_text)

        if save_to_history and doc.translated_text.strip():
            first_line = next(
                (line.strip() for line in doc.source_text.splitlines() if line.strip()),
                "Untitled Article",
            )
            title = first_line[:60] + ("..." if len(first_line) > 60 else "")
            self.db.add_history(
                title=title,
                source_text=doc.source_text,
                translated_text=doc.translated_text,
                document_json=json.dumps(doc.to_dict(), ensure_ascii=False),
                model_used=doc.model_used,
            )

    # ------------------------------------------------------------------
    # Synchronized Read Mode Highlighting
    # ------------------------------------------------------------------

    def _on_details_panel_toggled(self, visible: bool) -> None:
        self.settings.show_details_panel = visible
        self.details_card.setVisible(visible)
        self.db.save_settings(self.settings)

    def _on_read_mode_toggled(self, enabled: bool) -> None:
        self.settings.read_mode_enabled = enabled
        self.db.save_settings(self.settings)
        self.english_editor.set_read_mode(enabled)
        if not enabled:
            self._word_lookup_timer.stop()
            self._last_hovered_word = ""
            self._last_hovered_pos = -1
            self._last_en_hl_span = None
            self._last_bn_hl_span = None
            self.english_editor.clear_read_selections()
            self.bangla_viewer.clear_read_selections()
            self.read_hover_status.setText("Read Mode disabled.")
        else:
            en_text = self.english_editor.toPlainText()
            if en_text.strip():
                self._start_word_prefetch(en_text)
            if self._alignment_index.is_ready() and not self._translation_dirty:
                self.read_hover_status.setText(
                    "Read Mode active — hover over any English word to see its sentence & details."
                )
            else:
                self.read_hover_status.setText(
                    "Read Mode active — hover over English words for details, or click Translate for Bangla sentences."
                )

    def _start_word_prefetch(self, english_text: str) -> None:
        if not self._enable_word_prefetch:
            return
        cleaned = english_text.strip()
        if not cleaned:
            return
        text_hash = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:16]
        if text_hash == self._last_prefetched_hash:
            return
        if self._prefetch_worker and self._prefetch_worker.isRunning():
            return
        self._last_prefetched_hash = text_hash
        worker = _WordPrefetchWorker(self.word_lookup_service, cleaned, parent=self)
        self._prefetch_worker = worker
        worker.start()

    def _on_english_hovered(self, char_pos: int) -> None:
        if not self.settings.read_mode_enabled:
            return
        if char_pos < 0:
            self._word_lookup_timer.stop()
            self._last_hovered_word = ""
            self._last_hovered_pos = -1
            self._last_en_hl_span = None
            self._last_bn_hl_span = None
            self.english_editor.clear_read_selections()
            self.bangla_viewer.clear_read_selections()
            return
        self._highlight_and_inspect_english_pos(char_pos)

    def _highlight_and_inspect_english_pos(
        self,
        char_pos: int,
        *,
        status_prefix: str = "",
    ) -> None:
        source_text = self.english_editor.toPlainText()
        word_bounds = extract_english_word_bounds(source_text, char_pos)
        if word_bounds is None:
            self._word_lookup_timer.stop()
            self._last_hovered_word = ""
            self._last_hovered_pos = -1
            self._last_en_hl_span = None
            self._last_bn_hl_span = None
            self.english_editor.clear_read_selections()
            self.bangla_viewer.clear_read_selections()
            return

        self._last_hovered_pos = char_pos
        word_start, word_end = word_bounds
        hovered_word = source_text[word_start:word_end]

        cached = self.word_lookup_service.get_cached(hovered_word)
        cached_meanings = (
            [cached.bangla_meaning, *cached.extra_meanings]
            if cached is not None and cached.bangla_meaning
            else None
        )

        if self._alignment_index.is_ready() and not self._translation_dirty:
            match = self._alignment_index.lookup_at_english_pos(
                source_text, char_pos, word_meanings=cached_meanings
            )
            if match is not None:
                en_span = (match.en_word_start, match.en_word_end)
                if en_span != self._last_en_hl_span:
                    self._last_en_hl_span = en_span
                    self.english_editor.apply_read_highlight(
                        match.en_word_start,
                        match.en_word_end,
                    )
                bn_span = (match.bn_start, match.bn_end)
                if bn_span != self._last_bn_hl_span:
                    self._last_bn_hl_span = bn_span
                    self.bangla_viewer.apply_read_highlight(
                        match.bn_start,
                        match.bn_end,
                        is_sentence_fallback=False,
                    )
                preview = match.bn_matched_text
                if len(preview) > 90:
                    preview = preview[:87].rstrip() + "..."
                self.read_hover_status.setText(f'{status_prefix}"{hovered_word}" → {preview}')
            else:
                en_span = (word_start, word_end)
                if en_span != self._last_en_hl_span:
                    self._last_en_hl_span = en_span
                    self.english_editor.apply_read_highlight(word_start, word_end)
                if self._last_bn_hl_span is not None:
                    self._last_bn_hl_span = None
                    self.bangla_viewer.clear_read_selections()
        else:
            en_span = (word_start, word_end)
            if en_span != self._last_en_hl_span:
                self._last_en_hl_span = en_span
                self.english_editor.apply_read_highlight(word_start, word_end)
            if self._last_bn_hl_span is not None:
                self._last_bn_hl_span = None
                self.bangla_viewer.clear_read_selections()
            self.read_hover_status.setText(f'{status_prefix}Inspecting "{hovered_word}"')

        # Update 3rd Word Details panel (Google Translate / Ollama meaning + grammatical identity)
        if hovered_word.lower() != self._last_hovered_word:
            self._last_hovered_word = hovered_word.lower()
            self._request_word_details(hovered_word, cached=cached)

    # ------------------------------------------------------------------
    # Continuous Voice Mode
    # ------------------------------------------------------------------

    def _on_voice_mode_toggled(self, enabled: bool) -> None:
        if enabled:
            self._stop_voice_listener()
            self._voice_mode_active = True
            self._last_voice_match = ("", -1, 0.0)
            self.voice_mode_btn.setText("Voice: Starting...")
            self.read_hover_status.setText("Starting Voice Mode (preparing microphone)...")

            en_text = self.english_editor.toPlainText()
            if en_text.strip():
                self._start_word_prefetch(en_text)
            hints = extract_visible_hints(en_text, self.english_editor.visible_char_range())

            worker = _VoiceListenerWorker(self.voice_service, hints, parent=self)
            worker.ready.connect(self._on_voice_ready)
            worker.wordsHeard.connect(self._on_voice_words_heard)
            worker.errorOccurred.connect(self._on_voice_error)
            worker.statusUpdated.connect(self._on_voice_status)
            self._voice_worker = worker
            worker.start()
        else:
            self._stop_voice_listener()
            self.voice_mode_btn.setText("Voice Mode")
            self.read_hover_status.setText("Voice Mode disabled.")

    def _stop_voice_listener(self) -> None:
        self._voice_mode_active = False
        worker = self._voice_worker
        self._voice_worker = None
        if worker is not None:
            worker.stop()
            if worker.isRunning():
                if not worker.wait(2500):
                    worker.setParent(None)

    def _on_voice_status(self, message: str) -> None:
        if not self._voice_mode_active:
            return
        self.read_hover_status.setText(message)

    def _on_voice_ready(self, on_device: bool) -> None:
        if not self._voice_mode_active:
            return
        self.voice_mode_btn.setText("Voice: Listening")
        mode_hint = "on-device" if on_device else "speech"
        self.read_hover_status.setText(
            f"Voice Mode listening ({mode_hint}) — speak any English word visible on the left."
        )

    def _on_voice_words_heard(self, words: list[str]) -> None:
        if not self._voice_mode_active or not words:
            return
        source_text = self.english_editor.toPlainText()
        vis_range = self.english_editor.visible_char_range()
        anchor = self._last_hovered_pos if self._last_hovered_pos >= 0 else None
        matched = find_spoken_word_match(source_text, vis_range, words, anchor_pos=anchor)
        if matched is None:
            heard_preview = " ".join(words[-4:]).strip()
            if heard_preview:
                self.read_hover_status.setText(
                    f'Voice heard: "{heard_preview}" (not visible on left)'
                )
            return

        w_start, _w_end, matched_word = matched
        now = time.monotonic()
        prev_word, prev_start, prev_ts = self._last_voice_match
        if matched_word.lower() == prev_word and w_start == prev_start and (now - prev_ts) < 1.5:
            return
        self._last_voice_match = (matched_word.lower(), w_start, now)
        self._highlight_and_inspect_english_pos(w_start, status_prefix="Voice: ")

    def _on_voice_error(self, message: str) -> None:
        self._stop_voice_listener()
        self.voice_mode_btn.blockSignals(True)
        self.voice_mode_btn.setChecked(False)
        self.voice_mode_btn.blockSignals(False)
        self.voice_mode_btn.setText("Voice Mode")
        self.read_hover_status.setText("Voice Mode stopped.")
        QMessageBox.warning(self, "Voice Mode", message)

    def _request_word_details(
        self, word: str, *, cached: WordLookupResult | None = None
    ) -> None:
        if cached is None:
            cached = self.word_lookup_service.get_cached(word)
        if cached is not None:
            self._word_lookup_timer.stop()
            self.word_details_panel.show_lookup_result(cached)
            self.details_status_lbl.setText(f"{cached.word} • {cached.grammatical_identity}")
            return

        grammar_hint = classify_grammatical_identity(word)
        self.word_details_panel.show_loading(word, grammar_hint=grammar_hint)
        self.details_status_lbl.setText(f"Looking up '{word}'...")
        self._pending_lookup_word = word
        self._word_lookup_timer.start()

    def _dispatch_word_lookup(self) -> None:
        word = self._pending_lookup_word.strip()
        if not word:
            return
        self._word_lookup_seq += 1
        req_id = self._word_lookup_seq
        worker = _WordLookupWorker(self.word_lookup_service, req_id, word, parent=self)
        worker.completed.connect(self._on_word_lookup_completed)
        worker.finished.connect(
            lambda w=worker: self._word_lookup_workers.remove(w)
            if w in self._word_lookup_workers
            else None
        )
        self._word_lookup_workers.append(worker)
        worker.start()

    def _on_word_lookup_completed(self, request_id: int, result: WordLookupResult) -> None:
        if request_id != self._word_lookup_seq:
            return
        self.word_details_panel.show_lookup_result(result)
        self.details_status_lbl.setText(f"{result.word} • {result.grammatical_identity}")

        # Refine the Bangla phrase highlight using the fetched Google Translate meanings
        if (
            (self.settings.read_mode_enabled or self._voice_mode_active)
            and self._last_hovered_pos >= 0
            and self._alignment_index.is_ready()
            and not self._translation_dirty
            and result.bangla_meaning
        ):
            source_text = self.english_editor.toPlainText()
            meanings = [result.bangla_meaning, *result.extra_meanings]
            match = self._alignment_index.lookup_at_english_pos(
                source_text, self._last_hovered_pos, word_meanings=meanings
            )
            if match is not None:
                bn_span = (match.bn_start, match.bn_end)
                if bn_span != self._last_bn_hl_span:
                    self._last_bn_hl_span = bn_span
                    self.bangla_viewer.apply_read_highlight(
                        match.bn_start,
                        match.bn_end,
                        is_sentence_fallback=False,
                    )
                preview = match.bn_matched_text
                if len(preview) > 90:
                    preview = preview[:87].rstrip() + "..."
                self.read_hover_status.setText(f'"{result.word}" → {preview}')

    # ------------------------------------------------------------------
    # Easy Bangla Explanation
    # ------------------------------------------------------------------

    def _on_explain_requested(self, selected_text: str, py_start: int, py_end: int) -> None:
        if not self._ensure_provider_credentials("Easy Bangla Explanation", for_easy_bangla=True):
            return

        bn_full = self.bangla_viewer.toPlainText()
        seg = self._alignment_index.find_sentence_at_bangla_pos(py_start)
        if seg is not None:
            bn_ctx = seg.bn_text
            en_ctx = seg.en_text
        else:
            ctx_start = max(0, py_start - 180)
            ctx_end = min(len(bn_full), py_end + 180)
            bn_ctx = bn_full[ctx_start:ctx_end]
            en_ctx = self.english_editor.toPlainText()[:600]

        dlg = EasyBanglaDialog(
            selected_text=selected_text,
            bangla_font_family=self.settings.bangla_panel.font_family,
            parent=self,
        )

        worker = _ExplanationWorker(
            service=self.ai_service,
            selected_bangla=selected_text,
            bangla_context=bn_ctx,
            english_context=en_ctx,
            round_robin=self.settings.round_robin_keys,
            parent=self,
        )
        worker.completed.connect(dlg.set_explanation)
        worker.failed.connect(dlg.set_error)
        self._explain_workers.append(worker)
        worker.start()
        dlg.exec()

    # ------------------------------------------------------------------
    # Additional Features (Import, Export, Sessions, Search, Fullscreen)
    # ------------------------------------------------------------------

    def import_txt_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import English Text File", "", "Text Files (*.txt);;All Files (*)"
        )
        if not path:
            return
        try:
            content = Path(path).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            content = Path(path).read_text(encoding="latin-1")
        except OSError as exc:
            QMessageBox.warning(self, "Import Error", f"Could not read file: {exc}")
            return

        self._current_doc = None
        self._alignment_index = AlignmentLookupIndex(None)
        self._setting_text_programmatically = True
        try:
            self.english_editor.setPlainText(content)
            self.bangla_viewer.clear()
        finally:
            self._setting_text_programmatically = False
        self.alignment_badge.setText("Imported — ready to translate")
        self._update_status_counts()

    def upload_image_for_ocr(self) -> None:
        """Open a file picker for one or more images and extract English text via OCR."""
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Upload Image(s) for OCR",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.heic *.heif *.bmp *.tif *.tiff);;All Files (*)",
        )
        if paths:
            self.ocr_images(paths)

    def ocr_images(self, paths: list[str]) -> None:
        """Run offline OCR on `paths` in a background thread and load text into English panel."""
        cleaned_paths = [str(p) for p in paths if str(p).strip()]
        if not cleaned_paths:
            return
        if self._ocr_worker and self._ocr_worker.isRunning():
            return

        self.ocr_image_btn.setEnabled(False)
        label = (
            f"Extracting text from {len(cleaned_paths)} images..."
            if len(cleaned_paths) > 1
            else f"Extracting text from {Path(cleaned_paths[0]).name}..."
        )
        self.loading_banner.start(label)
        self.read_hover_status.setText("Running image OCR...")

        worker = _OCRWorker(self.ocr_service, cleaned_paths, parent=self)
        worker.completed.connect(self._on_ocr_completed)
        worker.failed.connect(self._on_ocr_failed)
        self._ocr_worker = worker
        worker.start()

    def _on_ocr_completed(self, extracted_text: str, count: int) -> None:
        self.loading_banner.stop()
        self.ocr_image_btn.setEnabled(True)

        self._current_doc = None
        self._alignment_index = AlignmentLookupIndex(None)
        self._translation_dirty = False
        self._setting_text_programmatically = True
        try:
            self.english_editor.setPlainText(extracted_text)
            self.bangla_viewer.clear()
        finally:
            self._setting_text_programmatically = False

        self._last_en_hl_span = None
        self._last_bn_hl_span = None
        self.english_editor.clear_read_selections()
        self.bangla_viewer.clear_read_selections()
        self.alignment_badge.setText("OCR extracted — ready to translate")
        self._update_status_counts()
        self.read_hover_status.setText(f"Extracted text from {count} image(s).")

        if self.settings.auto_translate and extracted_text.strip():
            self._auto_translate_timer.start(self.settings.auto_translate_delay_ms)

    def _on_ocr_failed(self, error_message: str) -> None:
        self.loading_banner.stop()
        self.ocr_image_btn.setEnabled(True)
        self.read_hover_status.setText("Image OCR failed.")
        QMessageBox.warning(self, "Image OCR Error", error_message)

    def export_translation(self) -> None:
        en_text = self.english_editor.toPlainText().strip()
        bn_text = self.bangla_viewer.toPlainText().strip()
        if not en_text and not bn_text:
            QMessageBox.information(self, "Nothing to Export", "Both reading panels are empty.")
            return

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export Translated Content",
            "cholopori_translation.txt",
            "Text Files (*.txt);;Markdown Files (*.md);;All Files (*)",
        )
        if not path:
            return

        content = (
            "=== ENGLISH ORIGINAL ===\n\n"
            f"{en_text}\n\n"
            "=== BANGLA TRANSLATION ===\n\n"
            f"{bn_text}\n"
        )
        try:
            Path(path).write_text(content, encoding="utf-8")
            self.read_hover_status.setText(f"Exported to {Path(path).name}")
        except OSError as exc:
            QMessageBox.warning(self, "Export Error", f"Could not save file: {exc}")

    def save_current_session(self) -> None:
        en_text = self.english_editor.toPlainText()
        bn_text = self.bangla_viewer.toPlainText()
        if not en_text.strip() and not bn_text.strip():
            QMessageBox.information(self, "Empty Workspace", "Add text before saving a session.")
            return

        default_name = next(
            (line.strip()[:45] for line in en_text.splitlines() if line.strip()),
            "Reading Session",
        )
        name, ok = QInputDialog.getText(
            self, "Save Reading Session", "Session Name:", text=default_name
        )
        if not ok or not name.strip():
            return

        doc_json = (
            json.dumps(self._current_doc.to_dict(), ensure_ascii=False)
            if self._current_doc
            else ""
        )
        self.db.save_session(name.strip(), en_text, bn_text, doc_json)
        self.read_hover_status.setText(f"Saved session '{name.strip()}'.")

    def toggle_history_box(self) -> None:
        """Open or close the quick History Box showing the past 20 translations."""
        if self.history_box_popup.isVisible():
            self.history_box_popup.hide()
        else:
            self.history_box_popup.show_below(self.history_btn)

    def open_history_dialog(self, initial_tab: int = 0) -> None:
        dlg = HistoryAndSessionsDialog(self.db, initial_tab=initial_tab, parent=self)
        dlg.loadTranslationDocumentRequested.connect(self._restore_from_saved_json)
        dlg.exec()

    def _restore_from_saved_json(
        self, source_text: str, translated_text: str, document_json: str
    ) -> None:
        if document_json:
            try:
                data = json.loads(document_json)
                doc = TranslationDocument.from_dict(data)
                self._load_translation_document(doc, save_to_history=False)
                return
            except (json.JSONDecodeError, ValueError, TypeError):
                pass

        self._current_doc = None
        self._alignment_index = AlignmentLookupIndex(None)
        self._setting_text_programmatically = True
        try:
            self.english_editor.setPlainText(source_text)
            self.bangla_viewer.setPlainText(translated_text)
        finally:
            self._setting_text_programmatically = False
        self.alignment_badge.setText("Restored (no word alignment metadata)")
        self._update_status_counts()

    def clear_both_sections(self) -> None:
        self._current_doc = None
        self._alignment_index = AlignmentLookupIndex(None)
        self._translation_dirty = False
        self._setting_text_programmatically = True
        try:
            self.english_editor.clear()
            self.bangla_viewer.clear()
        finally:
            self._setting_text_programmatically = False
        self._last_en_hl_span = None
        self._last_bn_hl_span = None
        self.english_editor.clear_read_selections()
        self.bangla_viewer.clear_read_selections()
        self.word_details_panel.show_idle()
        self.details_status_lbl.setText("Hover an English word in Read Mode")
        self.alignment_badge.setText("Cleared")
        self._update_status_counts()

    def load_sample_article(self) -> None:
        sample_path = get_resource_path("assets", "sample_article.txt")
        if sample_path.exists():
            text = sample_path.read_text(encoding="utf-8")
        else:
            text = (
                "Reading well-crafted journalism every morning is one of the most rewarding ways to expand your vocabulary.\n\n"
                "When you encounter unfamiliar idioms in context, try to understand the whole sentence before checking individual meanings."
            )
        self._current_doc = None
        self._alignment_index = AlignmentLookupIndex(None)
        self._setting_text_programmatically = True
        try:
            self.english_editor.setPlainText(text)
            self.bangla_viewer.clear()
        finally:
            self._setting_text_programmatically = False
        self.alignment_badge.setText("Sample loaded — click Translate")
        self._update_status_counts()

    def _copy_english(self) -> None:
        QApplication.clipboard().setText(self.english_editor.toPlainText())
        self.read_hover_status.setText("English text copied to clipboard.")

    def _copy_bangla(self) -> None:
        QApplication.clipboard().setText(self.bangla_viewer.toPlainText())
        self.read_hover_status.setText("Bangla translation copied to clipboard.")

    def _toggle_search_bar(self) -> None:
        if self.search_bar.isVisible():
            self.search_bar._on_close()
        else:
            self.search_bar.focus_input()

    def _on_search_changed(self, query: str, target: str) -> None:
        self._search_index = 0
        self._run_search(query, target)

    def _step_search(self, delta: int) -> None:
        self._search_index += delta
        self._run_search(self.search_bar.search_input.text(), self.search_bar.target())

    def _run_search(self, query: str, target: str) -> None:
        if target == "english":
            self.bangla_viewer.highlight_search_matches("", 0)
            total, active = self.english_editor.highlight_search_matches(query, self._search_index)
        else:
            self.english_editor.highlight_search_matches("", 0)
            total, active = self.bangla_viewer.highlight_search_matches(query, self._search_index)
        self.search_bar.update_count(active, total)

    def _clear_search_highlights(self) -> None:
        self.english_editor.highlight_search_matches("", 0)
        self.bangla_viewer.highlight_search_matches("", 0)

    def toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.fullscreen_btn.setChecked(False)
        else:
            self.showFullScreen()
            self.fullscreen_btn.setChecked(True)

    def _on_rotate_left_clicked(self) -> None:
        self.set_rotation_angle(0 if self.rotatable_workspace.rotation_angle() == -90 else -90)

    def _on_rotate_right_clicked(self) -> None:
        self.set_rotation_angle(0 if self.rotatable_workspace.rotation_angle() == 90 else 90)

    def set_rotation_angle(self, angle: int) -> None:
        """Rotate reading workspace -90° (left), +90° (right), or 0° (normal)."""
        target = angle if angle in (-90, 0, 90) else 0

        self.rotate_left_btn.blockSignals(True)
        self.rotate_right_btn.blockSignals(True)
        self.rotate_left_btn.setChecked(target == -90)
        self.rotate_right_btn.setChecked(target == 90)
        self.rotate_left_btn.blockSignals(False)
        self.rotate_right_btn.blockSignals(False)

        self.settings.rotation_angle = target
        self.db.save_settings(self.settings)

        if target != 0:
            if not self.rotatable_workspace.is_rotated():
                current_sizes = self.splitter.sizes()
                if (
                    self.splitter.orientation() == Qt.Orientation.Horizontal
                    and len(current_sizes) == 2
                    and sum(current_sizes) > 0
                ):
                    self._saved_horizontal_splitter_sizes = current_sizes
            self.splitter.setOrientation(Qt.Orientation.Vertical)
            self.rotatable_workspace.set_rotation_angle(target)
            QTimer.singleShot(0, self._apply_rotated_splitter_sizes)
            side = "left" if target == -90 else "right"
            self.read_hover_status.setText(f"Rotated 90° {side} for bed reading.")
        else:
            self.rotatable_workspace.set_rotation_angle(0)
            self.splitter.setOrientation(Qt.Orientation.Horizontal)
            self.splitter.setSizes(self._saved_horizontal_splitter_sizes or [640, 640])
            self.read_hover_status.setText("Restored normal orientation.")

    def _apply_rotated_splitter_sizes(self) -> None:
        if not self.rotatable_workspace.is_rotated():
            return
        total = max(200, sum(self.splitter.sizes()) or self.splitter.height())
        half = total // 2
        self.splitter.setSizes([half, max(100, total - half)])

    def _on_escape_pressed(self) -> None:
        if self.search_bar.isVisible():
            self.search_bar._on_close()
        elif self.isFullScreen():
            self.toggle_fullscreen()

    def _update_status_counts(self) -> None:
        en_words = len(self.english_editor.toPlainText().split())
        self.en_stats_lbl.setText(f"{en_words} words")

    # ------------------------------------------------------------------
    # Session Persistence across App Restarts
    # ------------------------------------------------------------------

    def _restore_last_workspace(self) -> None:
        raw = self.db.get_meta_value("last_workspace")
        if not raw:
            return
        try:
            payload = json.loads(raw)
            src = str(payload.get("source_text", ""))
            bn = str(payload.get("translated_text", ""))
            doc_json = str(payload.get("document_json", ""))
            if src or bn:
                self._restore_from_saved_json(src, bn, doc_json)
        except (json.JSONDecodeError, TypeError):
            pass

    def _update_responsive_layout(self) -> None:
        w = max(self.width(), self.minimumWidth())
        self.brand_subtitle_lbl.setVisible(w >= 1100)
        self.model_quick_combo.setMaximumWidth(max(140, min(280, w // 3)))
        self.header_frame.updateGeometry()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_responsive_layout()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.settings.window_width = self.width()
        self.settings.window_height = self.height()
        if not self.rotatable_workspace.is_rotated():
            self.settings.splitter_sizes = self.splitter.sizes()
        else:
            self.settings.splitter_sizes = list(self._saved_horizontal_splitter_sizes or [640, 640])
        if self.details_card.isVisible():
            self.settings.vertical_splitter_sizes = self.vertical_splitter.sizes()
        self.db.save_settings(self.settings)

        workspace_payload = {
            "source_text": self.english_editor.toPlainText(),
            "translated_text": self.bangla_viewer.toPlainText(),
            "document_json": (
                json.dumps(self._current_doc.to_dict(), ensure_ascii=False)
                if self._current_doc and not self._translation_dirty
                else ""
            ),
        }
        self.db.set_meta_value("last_workspace", json.dumps(workspace_payload, ensure_ascii=False))

        self._word_lookup_timer.stop()
        self._stop_voice_listener()
        if self._translation_worker and self._translation_worker.isRunning():
            self._translation_worker.wait(2000)
        if self._ocr_worker and self._ocr_worker.isRunning():
            self._ocr_worker.wait(2000)
        if self._quick_fetch_worker and self._quick_fetch_worker.isRunning():
            if not self._quick_fetch_worker.wait(1000):
                self._quick_fetch_worker.setParent(None)
        if self._prefetch_worker and self._prefetch_worker.isRunning():
            if not self._prefetch_worker.wait(1000):
                self._prefetch_worker.setParent(None)
        for worker in self._explain_workers:
            if worker.isRunning():
                worker.wait(1000)
        for worker in list(self._word_lookup_workers):
            if worker.isRunning():
                worker.wait(1000)

        super().closeEvent(event)
