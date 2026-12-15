"""Comprehensive Settings dialog for themes, independent panel typography, backgrounds, and Gemini API keys."""

from __future__ import annotations

from copy import deepcopy
import os

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from cholopori.ai_common import AIServiceError
from cholopori.ai_service import UnifiedAIService
from cholopori.api_key_manager import ApiKeyError, ApiKeyManager
from cholopori.config import (
    AI_PROVIDERS,
    DEFAULT_CLOUDFLARE_MODEL,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_OLLAMA_MODEL,
    SUPPORTED_CLOUDFLARE_MODELS,
    SUPPORTED_GEMINI_MODELS,
    SUPPORTED_OLLAMA_MODELS,
)
from cholopori.database import DatabaseManager
from cholopori.gemini_service import GeminiService
from cholopori.models import ApiKeyStatus, AppSettings, PanelStyleSettings
from cholopori.theme_manager import (
    THEME_PRESETS,
    apply_theme_preset,
    import_custom_font,
)
from cholopori.ui.widgets import ColorPickerButton, clamp_window_to_screen

_WEIGHT_OPTIONS = [
    ("Light (300)", 300),
    ("Regular (400)", 400),
    ("Medium (500)", 500),
    ("SemiBold (600)", 600),
    ("Bold (700)", 700),
]

_ALIGNMENT_OPTIONS = [
    ("Left", "left"),
    ("Justify", "justify"),
    ("Center", "center"),
    ("Right", "right"),
]


class _KeyTestWorker(QThread):
    finishedTest = Signal(str, bool, str)

    def __init__(
        self,
        service: UnifiedAIService,
        key_id: str,
        provider: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._key_id = key_id
        self._provider = provider

    def run(self) -> None:
        ok, message = self._service.test_api_key(self._key_id, provider=self._provider)
        self.finishedTest.emit(self._key_id, ok, message)


class _FetchModelsWorker(QThread):
    completed = Signal(str, list)
    failed = Signal(str)

    def __init__(
        self,
        service: UnifiedAIService,
        provider: str,
        target: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._provider = provider
        self._target = target

    def run(self) -> None:
        try:
            if self._provider == "ollama":
                models = self._service.fetch_ollama_models(base_url=self._target)
            elif self._provider == "gemini":
                models = self._service.fetch_gemini_models()
            else:
                models = self._service.fetch_cloudflare_models(account_id=self._target)
            self.completed.emit(self._provider, models)
        except (AIServiceError, ApiKeyError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"Could not fetch models: {exc}")


class PanelCustomizationWidget(QWidget):
    """Reusable editor for one reading panel's independent font, color, background, and layout."""

    changed = Signal()

    def __init__(
        self,
        title: str,
        style: PanelStyleSettings,
        db: DatabaseManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._db = db
        self._style = deepcopy(style)
        self._syncing = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        # Typography group
        typo_group = QGroupBox(f"{title} — Typography & Spacing")
        typo_form = QFormLayout(typo_group)
        typo_form.setSpacing(8)

        font_row = QHBoxLayout()
        self.font_combo = QComboBox()
        self.font_combo.setEditable(True)
        self.font_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self._populate_fonts()
        self.font_combo.currentTextChanged.connect(self._on_any_change)

        self.import_font_btn = QPushButton("Import Font...")
        self.import_font_btn.clicked.connect(self._on_import_font)
        font_row.addWidget(self.font_combo, 1)
        font_row.addWidget(self.import_font_btn)
        typo_form.addRow("Font Family:", font_row)

        self.size_spin = QSpinBox()
        self.size_spin.setRange(10, 48)
        self.size_spin.setSuffix(" pt")
        self.size_spin.valueChanged.connect(self._on_any_change)
        typo_form.addRow("Font Size:", self.size_spin)

        self.weight_combo = QComboBox()
        for label, val in _WEIGHT_OPTIONS:
            self.weight_combo.addItem(label, val)
        self.weight_combo.currentIndexChanged.connect(self._on_any_change)
        typo_form.addRow("Font Weight:", self.weight_combo)

        self.line_spacing_spin = QDoubleSpinBox()
        self.line_spacing_spin.setRange(1.0, 3.0)
        self.line_spacing_spin.setSingleStep(0.05)
        self.line_spacing_spin.setSuffix("x")
        self.line_spacing_spin.valueChanged.connect(self._on_any_change)
        typo_form.addRow("Line Spacing:", self.line_spacing_spin)

        self.letter_spacing_spin = QDoubleSpinBox()
        self.letter_spacing_spin.setRange(-2.0, 8.0)
        self.letter_spacing_spin.setSingleStep(0.1)
        self.letter_spacing_spin.setSuffix(" px")
        self.letter_spacing_spin.valueChanged.connect(self._on_any_change)
        typo_form.addRow("Letter Spacing:", self.letter_spacing_spin)

        self.align_combo = QComboBox()
        for label, val in _ALIGNMENT_OPTIONS:
            self.align_combo.addItem(label, val)
        self.align_combo.currentIndexChanged.connect(self._on_any_change)
        typo_form.addRow("Text Alignment:", self.align_combo)

        layout.addWidget(typo_group)

        # Colors & Background group
        color_group = QGroupBox(f"{title} — Colors & Background Texture")
        color_form = QFormLayout(color_group)
        color_form.setSpacing(8)

        self.bg_color_btn = ColorPickerButton()
        self.bg_color_btn.colorChanged.connect(lambda _: self._on_any_change())
        color_form.addRow("Background Color:", self.bg_color_btn)

        self.text_color_btn = ColorPickerButton()
        self.text_color_btn.colorChanged.connect(lambda _: self._on_any_change())
        color_form.addRow("Text Color:", self.text_color_btn)

        self.hl_bg_btn = ColorPickerButton()
        self.hl_bg_btn.colorChanged.connect(lambda _: self._on_any_change())
        color_form.addRow("Highlight Background:", self.hl_bg_btn)

        self.hl_text_btn = ColorPickerButton()
        self.hl_text_btn.colorChanged.connect(lambda _: self._on_any_change())
        color_form.addRow("Highlight Text Color:", self.hl_text_btn)

        self.fb_bg_btn = ColorPickerButton()
        self.fb_bg_btn.colorChanged.connect(lambda _: self._on_any_change())
        color_form.addRow("Phrase/Sentence Fallback:", self.fb_bg_btn)

        bg_img_row = QHBoxLayout()
        self.bg_image_edit = QLineEdit()
        self.bg_image_edit.setPlaceholderText("Optional background image or paper texture...")
        self.bg_image_edit.textChanged.connect(self._on_any_change)
        browse_img_btn = QPushButton("Browse...")
        browse_img_btn.clicked.connect(self._browse_bg_image)
        clear_img_btn = QPushButton("Clear")
        clear_img_btn.clicked.connect(lambda: self.bg_image_edit.setText(""))
        bg_img_row.addWidget(self.bg_image_edit, 1)
        bg_img_row.addWidget(browse_img_btn)
        bg_img_row.addWidget(clear_img_btn)
        color_form.addRow("Background Image:", bg_img_row)

        self.bg_img_opacity_spin = QSpinBox()
        self.bg_img_opacity_spin.setRange(0, 100)
        self.bg_img_opacity_spin.setSuffix(" %")
        self.bg_img_opacity_spin.valueChanged.connect(self._on_any_change)
        color_form.addRow("Image Opacity:", self.bg_img_opacity_spin)

        self.panel_opacity_spin = QSpinBox()
        self.panel_opacity_spin.setRange(20, 100)
        self.panel_opacity_spin.setSuffix(" %")
        self.panel_opacity_spin.valueChanged.connect(self._on_any_change)
        color_form.addRow("Panel Opacity:", self.panel_opacity_spin)

        layout.addWidget(color_group)

        # Margins & Reading Width group
        layout_group = QGroupBox(f"{title} — Layout & Reading Comfort")
        layout_form = QFormLayout(layout_group)
        layout_form.setSpacing(8)

        self.reading_width_spin = QSpinBox()
        self.reading_width_spin.setRange(380, 1400)
        self.reading_width_spin.setSingleStep(20)
        self.reading_width_spin.setSuffix(" px")
        self.reading_width_spin.valueChanged.connect(self._on_any_change)
        layout_form.addRow("Max Reading Width:", self.reading_width_spin)

        self.margin_h_spin = QSpinBox()
        self.margin_h_spin.setRange(0, 120)
        self.margin_h_spin.setSuffix(" px")
        self.margin_h_spin.valueChanged.connect(self._on_any_change)
        layout_form.addRow("Horizontal Margin:", self.margin_h_spin)

        self.margin_v_spin = QSpinBox()
        self.margin_v_spin.setRange(0, 120)
        self.margin_v_spin.setSuffix(" px")
        self.margin_v_spin.valueChanged.connect(self._on_any_change)
        layout_form.addRow("Vertical Margin:", self.margin_v_spin)

        self.padding_spin = QSpinBox()
        self.padding_spin.setRange(0, 80)
        self.padding_spin.setSuffix(" px")
        self.padding_spin.valueChanged.connect(self._on_any_change)
        layout_form.addRow("Inner Padding:", self.padding_spin)

        layout.addWidget(layout_group)
        layout.addStretch()

        scroll.setWidget(container)
        outer.addWidget(scroll)
        self.load_style(style)

    def _populate_fonts(self) -> None:
        current = self.font_combo.currentText()
        self.font_combo.blockSignals(True)
        self.font_combo.clear()
        self.font_combo.addItems(sorted(QFontDatabase.families()))
        if current:
            self.font_combo.setCurrentText(current)
        self.font_combo.blockSignals(False)

    def _on_import_font(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Custom Font",
            "",
            "Font Files (*.ttf *.otf *.ttc);;All Files (*)",
        )
        if not path:
            return
        try:
            family = import_custom_font(self._db, path)
            self._populate_fonts()
            self.font_combo.setCurrentText(family)
            self._on_any_change()
            QMessageBox.information(self, "Font Imported", f"Loaded custom font '{family}'.")
        except Exception as exc:
            QMessageBox.warning(self, "Font Import Error", str(exc))

    def _browse_bg_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Background Image or Texture",
            "",
            "Images (*.png *.jpg *.jpeg *.webp *.bmp);;All Files (*)",
        )
        if path:
            self.bg_image_edit.setText(path)

    def load_style(self, style: PanelStyleSettings) -> None:
        self._syncing = True
        self._style = deepcopy(style)
        try:
            self.font_combo.setCurrentText(style.font_family)
            self.size_spin.setValue(style.font_size)

            w_idx = self.weight_combo.findData(style.font_weight)
            self.weight_combo.setCurrentIndex(max(0, w_idx))

            self.line_spacing_spin.setValue(style.line_spacing)
            self.letter_spacing_spin.setValue(style.letter_spacing)

            a_idx = self.align_combo.findData(style.text_alignment)
            self.align_combo.setCurrentIndex(max(0, a_idx))

            self.bg_color_btn.set_color(style.background_color)
            self.text_color_btn.set_color(style.text_color)
            self.hl_bg_btn.set_color(style.highlight_bg_color)
            self.hl_text_btn.set_color(style.highlight_text_color)
            self.fb_bg_btn.set_color(style.fallback_highlight_bg_color)

            self.bg_image_edit.setText(style.background_image_path)
            self.bg_img_opacity_spin.setValue(int(round(style.background_image_opacity * 100)))
            self.panel_opacity_spin.setValue(int(round(style.panel_opacity * 100)))
            self.reading_width_spin.setValue(style.max_reading_width)
            self.margin_h_spin.setValue(style.margin_horizontal)
            self.margin_v_spin.setValue(style.margin_vertical)
            self.padding_spin.setValue(style.padding)
        finally:
            self._syncing = False

    def collect_style(self) -> PanelStyleSettings:
        return PanelStyleSettings(
            font_family=self.font_combo.currentText().strip() or self._style.font_family,
            font_size=self.size_spin.value(),
            font_weight=int(self.weight_combo.currentData() or 400),
            line_spacing=float(self.line_spacing_spin.value()),
            letter_spacing=float(self.letter_spacing_spin.value()),
            text_alignment=str(self.align_combo.currentData() or "left"),
            background_color=self.bg_color_btn.color(),
            text_color=self.text_color_btn.color(),
            highlight_bg_color=self.hl_bg_btn.color(),
            highlight_text_color=self.hl_text_btn.color(),
            fallback_highlight_bg_color=self.fb_bg_btn.color(),
            background_image_path=self.bg_image_edit.text().strip(),
            background_image_opacity=self.bg_img_opacity_spin.value() / 100.0,
            panel_opacity=self.panel_opacity_spin.value() / 100.0,
            margin_horizontal=self.margin_h_spin.value(),
            margin_vertical=self.margin_v_spin.value(),
            padding=self.padding_spin.value(),
            max_reading_width=self.reading_width_spin.value(),
        )

    def _on_any_change(self, *args) -> None:
        if not self._syncing:
            self.changed.emit()


class SettingsDialog(QDialog):
    """Unified settings dialog for appearance, fonts, AI provider/models, and API tokens."""

    settingsApplied = Signal(AppSettings)

    def __init__(
        self,
        settings: AppSettings,
        db: DatabaseManager,
        key_manager: ApiKeyManager,
        ai_service: UnifiedAIService | GeminiService,
        initial_tab: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("CholoPori Settings")
        clamp_window_to_screen(self, 860, 680, min_w=560, min_h=440)

        self._settings = deepcopy(settings)
        self._db = db
        self._key_manager = key_manager
        if isinstance(ai_service, UnifiedAIService):
            self._ai_service = ai_service
        else:
            self._ai_service = UnifiedAIService(
                key_manager,
                provider=self._settings.ai_provider,
                gemini_service=ai_service,
            )
        self._test_workers: list[_KeyTestWorker] = []
        self._fetch_models_worker: _FetchModelsWorker | None = None
        self._live_cf_models: list[tuple[str, str]] = []
        self._live_ollama_models: list[tuple[str, str]] = []
        self._live_gemini_models: list[tuple[str, str]] = list(
            self._ai_service.gemini.cached_live_models
        )
        self._gemini_auto_fetch_started = False
        self._allow_auto_fetch_gemini = os.environ.get("PYTEST_CURRENT_TEST") is None
        self._last_provider_id = self._settings.ai_provider

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)

        self.tabs = QTabWidget()
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.addTab(self._build_general_tab(), "Themes & Reading")
        self.en_panel_tab = PanelCustomizationWidget("English Panel", self._settings.english_panel, db)
        self.bn_panel_tab = PanelCustomizationWidget("Bangla Panel", self._settings.bangla_panel, db)
        self.details_panel_tab = PanelCustomizationWidget("Word Details Panel", self._settings.details_panel, db)
        self.en_panel_tab.changed.connect(self._live_preview_panels)
        self.bn_panel_tab.changed.connect(self._live_preview_panels)
        self.details_panel_tab.changed.connect(self._live_preview_panels)
        self.tabs.addTab(self.en_panel_tab, "English Typography & Style")
        self.tabs.addTab(self.bn_panel_tab, "Bangla Typography & Style")
        self.tabs.addTab(self.details_panel_tab, "Word Details Style")
        self.tabs.addTab(self._build_api_tab(), "AI Provider & Models")
        self.tabs.setCurrentIndex(max(0, min(initial_tab, self.tabs.count() - 1)))

        root.addWidget(self.tabs, 1)

        footer = QHBoxLayout()
        reset_btn = QPushButton("Reset Theme Defaults")
        reset_btn.clicked.connect(self._reset_current_theme_defaults)
        footer.addWidget(reset_btn)
        footer.addStretch()

        cancel_btn = QPushButton("Close")
        cancel_btn.clicked.connect(self.reject)
        apply_btn = QPushButton("Apply")
        apply_btn.clicked.connect(self._apply_changes)
        save_btn = QPushButton("Save & Close")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._save_and_close)

        footer.addWidget(cancel_btn)
        footer.addWidget(apply_btn)
        footer.addWidget(save_btn)
        root.addLayout(footer)

        self._refresh_keys_table()

    def _build_general_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(14)

        theme_group = QGroupBox("Reading Theme Presets")
        theme_form = QFormLayout(theme_group)

        self.theme_combo = QComboBox()
        for name in THEME_PRESETS:
            self.theme_combo.addItem(name)
        self.theme_combo.setCurrentText(self._settings.theme_name)
        self.theme_combo.currentTextChanged.connect(self._on_theme_preset_selected)
        theme_form.addRow("Active Theme:", self.theme_combo)

        hint = QLabel(
            "Selecting a preset updates panel colors and highlights while keeping your chosen "
            "English and Bangla fonts. You can fine-tune each panel independently in the next tabs."
        )
        hint.setWordWrap(True)
        hint.setObjectName("BrandSubtitle")
        theme_form.addRow(hint)
        layout.addWidget(theme_group)

        behavior_group = QGroupBox("Translation Behavior")
        behavior_form = QFormLayout(behavior_group)

        self.auto_translate_cb = QCheckBox("Automatically translate after I stop typing/pasting")
        self.auto_translate_cb.setChecked(self._settings.auto_translate)
        behavior_form.addRow(self.auto_translate_cb)

        self.auto_delay_spin = QSpinBox()
        self.auto_delay_spin.setRange(500, 6000)
        self.auto_delay_spin.setSingleStep(100)
        self.auto_delay_spin.setSuffix(" ms")
        self.auto_delay_spin.setValue(self._settings.auto_translate_delay_ms)
        behavior_form.addRow("Auto-Translate Delay:", self.auto_delay_spin)
        layout.addWidget(behavior_group)

        shortcuts_group = QGroupBox("Keyboard Shortcuts")
        sc_form = QFormLayout(shortcuts_group)
        shortcuts = [
            ("Translate Article", "Ctrl+Enter (Cmd+Enter on macOS)"),
            ("Toggle Read Mode", "Ctrl+R (Cmd+R)"),
            ("Explain in Easy Bangla", "Ctrl+E (Cmd+E) with Bangla text selected"),
            ("Find in Article", "Ctrl+F (Cmd+F)"),
            ("Open txt File", "Ctrl+O (Cmd+O)"),
            ("Save Session", "Ctrl+S (Cmd+S)"),
            ("Reading History", "Ctrl+H (Cmd+H)"),
            ("Full-Screen Reading", "F11"),
            ("Settings", "Ctrl+, (Cmd+,)"),
        ]
        for action, key in shortcuts:
            lbl = QLabel(key)
            lbl.setObjectName("BrandSubtitle")
            sc_form.addRow(f"{action}:", lbl)
        layout.addWidget(shortcuts_group)
        layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(tab)
        return scroll

    def _build_api_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        model_group = QGroupBox("AI Provider & Free Hosted Model Selection")
        model_form = QFormLayout(model_group)
        model_form.setSpacing(8)

        self.provider_combo = QComboBox()
        for pid, pdesc in AI_PROVIDERS:
            self.provider_combo.addItem(pdesc, pid)
        p_idx = self.provider_combo.findData(self._settings.ai_provider)
        self.provider_combo.setCurrentIndex(max(0, p_idx))
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        model_form.addRow("AI Provider:", self.provider_combo)

        self.cf_account_label = QLabel("Cloudflare Account ID:")
        self.cf_account_input = QLineEdit(self._settings.cloudflare_account_id)
        self.cf_account_input.setPlaceholderText(
            "32-char Account ID (Cloudflare Dashboard → Workers & Pages / AI)"
        )
        model_form.addRow(self.cf_account_label, self.cf_account_input)

        self.ollama_url_label = QLabel("Ollama Server URL:")
        self.ollama_url_input = QLineEdit(self._settings.ollama_base_url)
        self.ollama_url_input.setPlaceholderText("http://localhost:11434")
        model_form.addRow(self.ollama_url_label, self.ollama_url_input)

        model_row = QHBoxLayout()
        self.model_label = QLabel("Model:")
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.model_combo.setMinimumContentsLength(16)
        self.fetch_models_btn = QPushButton("Fetch Live Models")
        self.fetch_models_btn.setToolTip(
            "Fetch hosted Cloudflare models or locally installed Ollama models"
        )
        self.fetch_models_btn.clicked.connect(self._on_fetch_models)
        model_row.addWidget(self.model_combo, 1)
        model_row.addWidget(self.fetch_models_btn)
        model_form.addRow(self.model_label, model_row)

        self.provider_hint_label = QLabel("")
        self.provider_hint_label.setWordWrap(True)
        self.provider_hint_label.setObjectName("BrandSubtitle")
        model_form.addRow(self.provider_hint_label)

        self.round_robin_cb = QCheckBox(
            "Use round-robin selection across configured healthy tokens/keys "
            "(strictly respects provider rate limits & cooldowns)"
        )
        self.round_robin_cb.setChecked(self._settings.round_robin_keys)
        model_form.addRow(self.round_robin_cb)
        layout.addWidget(model_group)

        self.add_key_group = QGroupBox("Add API Token / Key (Stored Securely in OS Keyring / Encrypted Vault)")
        add_layout = QHBoxLayout(self.add_key_group)

        self.new_label_input = QLineEdit()
        self.new_label_input.setPlaceholderText("Label (e.g. Free CF Token)")
        self.new_label_input.setMaximumWidth(180)

        self.new_key_input = QLineEdit()
        self.new_key_input.setPlaceholderText("Paste your Cloudflare API Token...")
        self.new_key_input.setEchoMode(QLineEdit.EchoMode.Password)

        self.show_key_cb = QCheckBox("Show")
        self.show_key_cb.toggled.connect(
            lambda checked: self.new_key_input.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )

        self.add_key_btn = QPushButton("Add Token")
        self.add_key_btn.setObjectName("PrimaryButton")
        self.add_key_btn.clicked.connect(self._on_add_key)

        add_layout.addWidget(self.new_label_input)
        add_layout.addWidget(self.new_key_input, 1)
        add_layout.addWidget(self.show_key_cb)
        add_layout.addWidget(self.add_key_btn)
        layout.addWidget(self.add_key_group)

        keys_group = QGroupBox("Configured API Tokens & Keys")
        keys_lay = QVBoxLayout(keys_group)

        self.keys_table = QTableWidget(0, 6)
        self.keys_table.setHorizontalHeaderLabels(
            ["Provider", "Label", "Token / Key", "Status", "Requests", "Notes"]
        )
        header = self.keys_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.keys_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.keys_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.keys_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.keys_table.setMinimumHeight(140)
        keys_lay.addWidget(self.keys_table)

        btn_row = QHBoxLayout()
        self.test_key_btn = QPushButton("Test Selected")
        self.test_key_btn.clicked.connect(self._on_test_selected_key)
        self.toggle_key_btn = QPushButton("Enable / Disable")
        self.toggle_key_btn.clicked.connect(self._on_toggle_selected_key)
        self.remove_key_btn = QPushButton("Remove Selected")
        self.remove_key_btn.clicked.connect(self._on_remove_selected_key)
        btn_row.addWidget(self.test_key_btn)
        btn_row.addWidget(self.toggle_key_btn)
        btn_row.addWidget(self.remove_key_btn)
        btn_row.addStretch()
        keys_lay.addLayout(btn_row)

        security_note = QLabel(
            "Security: Tokens and keys are never logged, hardcoded, or shown in full after saving. "
            "Basic reading, editing, themes, and fonts work offline without any API credentials."
        )
        security_note.setWordWrap(True)
        security_note.setObjectName("BrandSubtitle")
        keys_lay.addWidget(security_note)

        layout.addWidget(keys_group, 1)
        self._sync_provider_ui()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(tab)
        return scroll

    def _current_provider_id(self) -> str:
        return str(self.provider_combo.currentData() or "cloudflare")

    def _populate_models_combo(self, provider: str) -> None:
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        if provider in ("cloudflare", "google_translate"):
            models = list(SUPPORTED_CLOUDFLARE_MODELS)
            known_ids = {m[0] for m in models}
            for mid, desc in self._live_cf_models:
                if mid not in known_ids:
                    models.append((mid, desc))
                    known_ids.add(mid)
            for model_id, desc in models:
                self.model_combo.addItem(f"{model_id} — {desc}", model_id)
            target_model = self._settings.cloudflare_model
        elif provider == "ollama":
            models = list(SUPPORTED_OLLAMA_MODELS)
            known_ids = {m[0] for m in models}
            for mid, desc in self._live_ollama_models:
                if mid not in known_ids:
                    models.append((mid, desc))
                    known_ids.add(mid)
            for model_id, desc in models:
                self.model_combo.addItem(f"{model_id} — {desc}", model_id)
            target_model = self._settings.ollama_model
        else:
            models = list(self._live_gemini_models)
            known_ids = {m[0] for m in models}
            for mid, desc in SUPPORTED_GEMINI_MODELS:
                if mid not in known_ids:
                    models.append((mid, desc))
                    known_ids.add(mid)
            for model_id, desc in models:
                self.model_combo.addItem(f"{model_id} — {desc}", model_id)
            target_model = self._settings.gemini_model

        matched_idx = self.model_combo.findData(target_model)
        if matched_idx >= 0:
            self.model_combo.setCurrentIndex(matched_idx)
        else:
            self.model_combo.setCurrentText(target_model)
        self.model_combo.blockSignals(False)

    def _sync_provider_ui(self) -> None:
        provider = self._current_provider_id()
        uses_cf = provider in ("cloudflare", "google_translate")
        is_ollama = provider == "ollama"
        self.cf_account_label.setVisible(uses_cf)
        self.cf_account_input.setVisible(uses_cf)
        self.ollama_url_label.setVisible(is_ollama)
        self.ollama_url_input.setVisible(is_ollama)
        self.fetch_models_btn.setVisible(uses_cf or is_ollama)

        if provider == "google_translate":
            self.cf_account_label.setText("Cloudflare Account ID (Easy Bangla):")
            self.model_label.setText("Easy Bangla Model (Cloudflare):")
            self.fetch_models_btn.setText("Fetch Live Models")
            self.provider_hint_label.setText(
                "Google Translate gives instant free English → Bangla translation + word-to-word links "
                "with no API key. Easy Bangla explanations use your Cloudflare Workers AI token below."
            )
            self.new_label_input.setPlaceholderText("Label (e.g. Cloudflare Free)")
            self.new_key_input.setPlaceholderText("Paste Cloudflare API Token (for Easy Bangla)...")
            self.add_key_btn.setText("Add Token")
        elif provider == "cloudflare":
            self.cf_account_label.setText("Cloudflare Account ID:")
            self.model_label.setText("Model:")
            self.fetch_models_btn.setText("Fetch Live Models")
            self.provider_hint_label.setText(
                "Cloudflare Workers AI Free Tier gives 10,000 free Neurons/day. Dedicated M2M100 "
                "uses ~0.7 Neurons/sentence and automatically gets word-to-word links too."
            )
            self.new_label_input.setPlaceholderText("Label (e.g. Cloudflare Free)")
            self.new_key_input.setPlaceholderText("Paste your Cloudflare API Token...")
            self.add_key_btn.setText("Add Token")
        elif provider == "ollama":
            self.model_label.setText("Local Ollama Model:")
            self.fetch_models_btn.setText("Fetch Local Models")
            self.provider_hint_label.setText(
                "100% free & offline local translation via Ollama (no API keys or cloud limits). "
                "Word-to-word Read Mode links are automatically matched after local translation."
            )
            self.new_label_input.setPlaceholderText("Label (optional)")
            self.new_key_input.setPlaceholderText("Optional Cloudflare Token (if needed)")
            self.add_key_btn.setText("Add Token")
        else:
            self.model_label.setText("Model:")
            self.provider_hint_label.setText(
                "Google Gemini API mode. Available Gemini models load automatically into the dropdown once a Gemini API key is added."
            )
            self.new_label_input.setPlaceholderText("Label (e.g. Personal Gemini)")
            self.new_key_input.setPlaceholderText("Paste your Gemini API key (AIza...)")
            self.add_key_btn.setText("Add Key")

        self._populate_models_combo(provider)
        if provider == "gemini":
            self._auto_fetch_gemini_models_if_needed()

    def _auto_fetch_gemini_models_if_needed(self, *, force: bool = False) -> None:
        if not force and (
            not self._allow_auto_fetch_gemini
            or self._gemini_auto_fetch_started
            or self._live_gemini_models
        ):
            return
        if not self._key_manager.list_keys(provider="gemini"):
            return
        if self._fetch_models_worker and self._fetch_models_worker.isRunning():
            return
        self._gemini_auto_fetch_started = True
        worker = _FetchModelsWorker(self._ai_service, "gemini", "", self)
        worker.completed.connect(self._on_gemini_auto_fetch_done)
        worker.failed.connect(lambda _err: None)
        self._fetch_models_worker = worker
        worker.start()

    def _on_gemini_auto_fetch_done(self, _provider: str, models: list) -> None:
        self._live_gemini_models = list(models)
        self._ai_service.gemini.cached_live_models = list(models)
        if self._current_provider_id() == "gemini":
            current_sel = self._selected_model_id(provider_override="gemini")
            self._settings.gemini_model = current_sel
            self._populate_models_combo("gemini")

    def _on_provider_changed(self, _index: int) -> None:
        prev_model = self._selected_model_id(provider_override=self._last_provider_id)
        if self._last_provider_id == "gemini":
            self._settings.gemini_model = prev_model
        elif self._last_provider_id == "ollama":
            self._settings.ollama_model = prev_model
        elif self._last_provider_id in ("cloudflare", "google_translate"):
            self._settings.cloudflare_model = prev_model
        self._last_provider_id = self._current_provider_id()
        self._sync_provider_ui()

    def _on_fetch_models(self) -> None:
        provider = self._current_provider_id()
        if provider == "ollama":
            target = self.ollama_url_input.text().strip() or "http://localhost:11434"
            fetch_prov = "ollama"
        elif provider == "gemini":
            if not self._key_manager.list_keys(provider="gemini"):
                QMessageBox.information(
                    self,
                    "Gemini Key Needed",
                    "Please add a Gemini API key first so CholoPori can fetch all available Gemini models.",
                )
                return
            target = ""
            fetch_prov = "gemini"
        else:
            target = self.cf_account_input.text().strip()
            fetch_prov = "cloudflare"
            if not target:
                QMessageBox.information(
                    self,
                    "Account ID Needed",
                    "Please enter your Cloudflare Account ID first, then click Fetch Live Models.",
                )
                return
            if not self._key_manager.list_keys(provider="cloudflare"):
                QMessageBox.information(
                    self,
                    "Cloudflare Token Needed",
                    "Please add a Cloudflare API Token first so CholoPori can fetch your account's models.",
                )
                return

        self.fetch_models_btn.setEnabled(False)
        self.fetch_models_btn.setText("Fetching...")
        worker = _FetchModelsWorker(self._ai_service, fetch_prov, target, self)
        worker.completed.connect(self._on_fetch_models_done)
        worker.failed.connect(self._on_fetch_models_failed)
        self._fetch_models_worker = worker
        worker.start()

    def _on_fetch_models_done(self, provider: str, models: list) -> None:
        self.fetch_models_btn.setEnabled(True)
        current_sel = self._selected_model_id()
        if provider == "ollama":
            self.fetch_models_btn.setText("Fetch Local Models")
            self._live_ollama_models = models
            self._settings.ollama_model = current_sel
            self._populate_models_combo("ollama")
            QMessageBox.information(
                self,
                "Local Models Loaded",
                f"Found {len(models)} installed Ollama models.",
            )
        elif provider == "gemini":
            self.fetch_models_btn.setText("Fetch Live Models")
            self._live_gemini_models = models
            self._ai_service.gemini.cached_live_models = list(models)
            self._settings.gemini_model = current_sel
            self._populate_models_combo("gemini")
            QMessageBox.information(
                self,
                "Gemini Models Loaded",
                f"Loaded {len(models)} available Gemini models.",
            )
        else:
            self.fetch_models_btn.setText("Fetch Live Models")
            self._live_cf_models = models
            self._settings.cloudflare_model = current_sel
            self._populate_models_combo(self._current_provider_id())
            QMessageBox.information(
                self,
                "Models Refreshed",
                f"Loaded {len(models)} live models from Cloudflare Workers AI.",
            )

    def _on_fetch_models_failed(self, error_message: str) -> None:
        self.fetch_models_btn.setEnabled(True)
        self.fetch_models_btn.setText(
            "Fetch Local Models" if self._current_provider_id() == "ollama" else "Fetch Live Models"
        )
        QMessageBox.warning(self, "Could Not Fetch Models", error_message)

    def _on_theme_preset_selected(self, theme_name: str) -> None:
        apply_theme_preset(self._settings, theme_name)
        self.en_panel_tab.load_style(self._settings.english_panel)
        self.bn_panel_tab.load_style(self._settings.bangla_panel)
        self.details_panel_tab.load_style(self._settings.details_panel)
        self._apply_changes()

    def _reset_current_theme_defaults(self) -> None:
        self._on_theme_preset_selected(self.theme_combo.currentText())

    def _live_preview_panels(self) -> None:
        self._apply_changes()

    def _selected_model_id(self, provider_override: str | None = None) -> str:
        prov = provider_override or self._current_provider_id()
        idx = self.model_combo.currentIndex()
        data = self.model_combo.itemData(idx)
        text = self.model_combo.currentText().strip()
        if data and text == self.model_combo.itemText(idx):
            return str(data)
        if prov == "gemini":
            fallback = DEFAULT_GEMINI_MODEL
        elif prov == "ollama":
            fallback = DEFAULT_OLLAMA_MODEL
        else:
            fallback = DEFAULT_CLOUDFLARE_MODEL
        return text.split("—")[0].strip() or fallback

    def _collect_settings(self) -> AppSettings:
        self._settings.theme_name = self.theme_combo.currentText()
        self._settings.auto_translate = self.auto_translate_cb.isChecked()
        self._settings.auto_translate_delay_ms = self.auto_delay_spin.value()
        provider = self._current_provider_id()
        self._settings.ai_provider = provider
        self._settings.cloudflare_account_id = self.cf_account_input.text().strip()
        self._settings.ollama_base_url = self.ollama_url_input.text().strip() or "http://localhost:11434"
        selected_model = self._selected_model_id()
        if provider == "gemini":
            self._settings.gemini_model = selected_model
        elif provider == "ollama":
            self._settings.ollama_model = selected_model
        else:
            self._settings.cloudflare_model = selected_model
        self._settings.round_robin_keys = self.round_robin_cb.isChecked()
        self._settings.english_panel = self.en_panel_tab.collect_style()
        self._settings.bangla_panel = self.bn_panel_tab.collect_style()
        self._settings.details_panel = self.details_panel_tab.collect_style()
        return deepcopy(self._settings)

    def _apply_changes(self) -> None:
        updated = self._collect_settings()
        self._db.save_settings(updated)
        self._ai_service.configure(updated)
        self.settingsApplied.emit(updated)

    def _save_and_close(self) -> None:
        self._apply_changes()
        self.accept()

    def done(self, result: int) -> None:
        if self._fetch_models_worker and self._fetch_models_worker.isRunning():
            if not self._fetch_models_worker.wait(500):
                self._fetch_models_worker.setParent(None)
        super().done(result)

    def _refresh_keys_table(self) -> None:
        records = self._key_manager.list_keys()
        self.keys_table.setRowCount(len(records))
        for row_idx, rec in enumerate(records):
            provider_label = "Cloudflare" if rec.provider == "cloudflare" else "Gemini"
            prov_item = QTableWidgetItem(provider_label)
            prov_item.setData(Qt.ItemDataRole.UserRole, rec.key_id)
            prov_item.setData(Qt.ItemDataRole.UserRole + 1, rec.provider)

            label_item = QTableWidgetItem(rec.label)
            key_item = QTableWidgetItem(rec.masked_key)

            status_text = rec.status.value.replace("_", " ").title()
            if not rec.enabled:
                status_text = "Disabled"
            status_item = QTableWidgetItem(status_text)

            req_item = QTableWidgetItem(str(rec.request_count))
            default_note = "Ready" if rec.enabled else "Disabled by user"
            if rec.provider == "cloudflare" and rec.account_id:
                default_note = f"Account {rec.account_id[:8]}… • {default_note}"
            note_item = QTableWidgetItem(rec.last_error or default_note)

            self.keys_table.setItem(row_idx, 0, prov_item)
            self.keys_table.setItem(row_idx, 1, label_item)
            self.keys_table.setItem(row_idx, 2, key_item)
            self.keys_table.setItem(row_idx, 3, status_item)
            self.keys_table.setItem(row_idx, 4, req_item)
            self.keys_table.setItem(row_idx, 5, note_item)

    def _selected_key_id(self) -> str | None:
        row = self.keys_table.currentRow()
        if row < 0:
            return None
        item = self.keys_table.item(row, 0)
        return str(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _on_add_key(self) -> None:
        raw_key = self.new_key_input.text().strip()
        label = self.new_label_input.text().strip()
        selected_provider = self._current_provider_id()
        key_provider = "gemini" if selected_provider == "gemini" else "cloudflare"
        account_id = self.cf_account_input.text().strip() if key_provider == "cloudflare" else ""
        try:
            self._key_manager.add_key(
                raw_key,
                label=label,
                provider=key_provider,
                account_id=account_id,
            )
            self.new_key_input.clear()
            self.new_label_input.clear()
            self._refresh_keys_table()
            if key_provider == "gemini":
                self._auto_fetch_gemini_models_if_needed(force=self._allow_auto_fetch_gemini)
        except ApiKeyError as exc:
            QMessageBox.warning(self, "Invalid API Token / Key", str(exc))

    def _on_test_selected_key(self) -> None:
        key_id = self._selected_key_id()
        if not key_id:
            QMessageBox.information(self, "Select a Token/Key", "Please select a row first.")
            return
        row = self.keys_table.currentRow()
        prov_item = self.keys_table.item(row, 0)
        key_provider = str(prov_item.data(Qt.ItemDataRole.UserRole + 1) or "cloudflare")

        self._ai_service.set_model(self._selected_model_id(), provider=key_provider)
        self._ai_service.cloudflare.set_account_id(self.cf_account_input.text().strip())
        self.test_key_btn.setEnabled(False)
        self.test_key_btn.setText("Testing...")

        worker = _KeyTestWorker(self._ai_service, key_id, key_provider, self)
        worker.finishedTest.connect(self._on_key_test_done)
        self._test_workers.append(worker)
        worker.start()

    def _on_key_test_done(self, key_id: str, ok: bool, message: str) -> None:
        self.test_key_btn.setEnabled(True)
        self.test_key_btn.setText("Test Selected")
        self._refresh_keys_table()
        if ok:
            QMessageBox.information(self, "Credentials Verified", message)
        else:
            QMessageBox.warning(self, "Verification Failed", message)

    def _on_toggle_selected_key(self) -> None:
        key_id = self._selected_key_id()
        if not key_id:
            return
        records = self._key_manager.list_keys()
        target = next((r for r in records if r.key_id == key_id), None)
        if target:
            self._key_manager.set_key_enabled(key_id, not target.enabled)
            self._refresh_keys_table()

    def _on_remove_selected_key(self) -> None:
        key_id = self._selected_key_id()
        if not key_id:
            return
        reply = QMessageBox.question(
            self,
            "Remove API Key",
            "Remove this Gemini API key from CholoPori's credential store?",
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._key_manager.remove_key(key_id)
            self._refresh_keys_table()
