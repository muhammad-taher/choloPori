"""Theme presets, QSS stylesheet generation, and cross-platform font management."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette

from cholopori.config import get_custom_fonts_dir
from cholopori.database import DatabaseManager
from cholopori.models import AppSettings, PanelStyleSettings


@dataclass(frozen=True)
class ThemePreset:
    """Complete visual palette for both chrome UI and reading panels."""

    name: str
    is_dark: bool
    chrome_bg: str
    chrome_surface: str
    chrome_surface_alt: str
    chrome_border: str
    chrome_text: str
    chrome_muted_text: str
    accent_color: str
    accent_hover: str
    accent_text: str
    en_bg: str
    en_text: str
    en_highlight_bg: str
    en_highlight_text: str
    en_fallback_bg: str
    bn_bg: str
    bn_text: str
    bn_highlight_bg: str
    bn_highlight_text: str
    bn_fallback_bg: str


THEME_PRESETS: dict[str, ThemePreset] = {
    "Newspaper": ThemePreset(
        name="Newspaper",
        is_dark=False,
        chrome_bg="#F4F1EA",
        chrome_surface="#FAF8F3",
        chrome_surface_alt="#ECE7DC",
        chrome_border="#DDD6C7",
        chrome_text="#1A1916",
        chrome_muted_text="#6B6559",
        accent_color="#1D4ED8",
        accent_hover="#1E40AF",
        accent_text="#FFFFFF",
        en_bg="#FDFBF7",
        en_text="#1A1916",
        en_highlight_bg="#FDE047",
        en_highlight_text="#111827",
        en_fallback_bg="#FEF3C7",
        bn_bg="#FAF7F0",
        bn_text="#1E1C18",
        bn_highlight_bg="#BAE6FD",
        bn_highlight_text="#0C4A6E",
        bn_fallback_bg="#E0F2FE",
    ),
    "Light": ThemePreset(
        name="Light",
        is_dark=False,
        chrome_bg="#F3F4F6",
        chrome_surface="#FFFFFF",
        chrome_surface_alt="#E5E7EB",
        chrome_border="#E2E8F0",
        chrome_text="#111827",
        chrome_muted_text="#64748B",
        accent_color="#2563EB",
        accent_hover="#1D4ED8",
        accent_text="#FFFFFF",
        en_bg="#FFFFFF",
        en_text="#111827",
        en_highlight_bg="#FDE68A",
        en_highlight_text="#111827",
        en_fallback_bg="#FEF3C7",
        bn_bg="#F8FAFC",
        bn_text="#0F172A",
        bn_highlight_bg="#BFDBFE",
        bn_highlight_text="#1E3A8A",
        bn_fallback_bg="#DBEAFE",
    ),
    "Warm Paper": ThemePreset(
        name="Warm Paper",
        is_dark=False,
        chrome_bg="#F3ECE0",
        chrome_surface="#FBF6EC",
        chrome_surface_alt="#E9DFCE",
        chrome_border="#DFD3BE",
        chrome_text="#231F1A",
        chrome_muted_text="#6E6254",
        accent_color="#B45309",
        accent_hover="#92400E",
        accent_text="#FFFFFF",
        en_bg="#FBF6EC",
        en_text="#231F1A",
        en_highlight_bg="#FCD34D",
        en_highlight_text="#1F1912",
        en_fallback_bg="#FEF0C7",
        bn_bg="#F7F0E2",
        bn_text="#241E17",
        bn_highlight_bg="#A7F3D0",
        bn_highlight_text="#064E3B",
        bn_fallback_bg="#D1FAE5",
    ),
    "Sepia": ThemePreset(
        name="Sepia",
        is_dark=False,
        chrome_bg="#EADEC4",
        chrome_surface="#F4ECD8",
        chrome_surface_alt="#E0D1B1",
        chrome_border="#D3C19E",
        chrome_text="#3B2F23",
        chrome_muted_text="#735F4A",
        accent_color="#854D0E",
        accent_hover="#713F12",
        accent_text="#FFFBEB",
        en_bg="#F4ECD8",
        en_text="#3B2F23",
        en_highlight_bg="#FBBF24",
        en_highlight_text="#291E12",
        en_fallback_bg="#FDE68A",
        bn_bg="#EFE4CA",
        bn_text="#362A1F",
        bn_highlight_bg="#99F6E4",
        bn_highlight_text="#134E4A",
        bn_fallback_bg="#CCFBF1",
    ),
    "Dark": ThemePreset(
        name="Dark",
        is_dark=True,
        chrome_bg="#14161A",
        chrome_surface="#1B1E24",
        chrome_surface_alt="#262A33",
        chrome_border="#2E333E",
        chrome_text="#E8E6DF",
        chrome_muted_text="#9CA3AF",
        accent_color="#3B82F6",
        accent_hover="#60A5FA",
        accent_text="#FFFFFF",
        en_bg="#181A1F",
        en_text="#EAE8E1",
        en_highlight_bg="#854D0E",
        en_highlight_text="#FEF9C3",
        en_fallback_bg="#422006",
        bn_bg="#1E2128",
        bn_text="#E6E4DD",
        bn_highlight_bg="#075985",
        bn_highlight_text="#E0F2FE",
        bn_fallback_bg="#0C4A6E",
    ),
    "Midnight": ThemePreset(
        name="Midnight",
        is_dark=True,
        chrome_bg="#090C12",
        chrome_surface="#0F141F",
        chrome_surface_alt="#1A2233",
        chrome_border="#242E42",
        chrome_text="#E2E8F0",
        chrome_muted_text="#94A3B8",
        accent_color="#38BDF8",
        accent_hover="#7DD3FC",
        accent_text="#082F49",
        en_bg="#0C1018",
        en_text="#E5E9F0",
        en_highlight_bg="#92400E",
        en_highlight_text="#FEF3C7",
        en_fallback_bg="#451A03",
        bn_bg="#111622",
        bn_text="#E2E8F0",
        bn_highlight_bg="#0E7490",
        bn_highlight_text="#ECFEFF",
        bn_fallback_bg="#164E63",
    ),
}

RECOMMENDED_ENGLISH_FONTS = [
    "Georgia",
    "Charter",
    "Palatino",
    "Iowan Old Style",
    "Baskerville",
    "Times New Roman",
    "Liberation Serif",
    "DejaVu Serif",
    "Inter",
    "Segoe UI",
    "Helvetica Neue",
    "Open Sans",
]

RECOMMENDED_BANGLA_FONTS = [
    "Kohinoor Bangla",
    "Bangla Sangam MN",
    "Noto Serif Bengali",
    "Noto Sans Bengali",
    "Nirmala UI",
    "Kalpurush",
    "Siyam Rupali",
    "SolaimanLipi",
    "Vrinda",
    "Lohit Bengali",
]

FONT_WEIGHT_MAP: dict[int, QFont.Weight] = {
    300: QFont.Weight.Light,
    400: QFont.Weight.Normal,
    500: QFont.Weight.Medium,
    600: QFont.Weight.DemiBold,
    700: QFont.Weight.Bold,
}


def pick_best_available_font(candidates: list[str], fallback: str) -> str:
    """Return the first installed font family from candidates, else fallback."""
    installed = set(QFontDatabase.families())
    for name in candidates:
        if name in installed:
            return name
    return fallback


def resolve_default_panel_fonts(settings: AppSettings) -> None:
    """Ensure initial panel fonts map to real installed fonts on the user's OS."""
    installed = set(QFontDatabase.families())
    if settings.english_panel.font_family not in installed:
        settings.english_panel.font_family = pick_best_available_font(
            RECOMMENDED_ENGLISH_FONTS,
            QFont().defaultFamily(),
        )
    if settings.bangla_panel.font_family not in installed:
        settings.bangla_panel.font_family = pick_best_available_font(
            RECOMMENDED_BANGLA_FONTS,
            QFont().defaultFamily(),
        )
    if settings.details_panel.font_family not in installed:
        settings.details_panel.font_family = pick_best_available_font(
            RECOMMENDED_BANGLA_FONTS,
            QFont().defaultFamily(),
        )


def load_registered_custom_fonts(db: DatabaseManager) -> list[tuple[str, str]]:
    """Load persisted custom fonts into QFontDatabase at startup."""
    loaded: list[tuple[str, str]] = []
    for file_path, family_name in db.list_custom_fonts():
        p = Path(file_path)
        if p.exists():
            font_id = QFontDatabase.addApplicationFont(str(p))
            if font_id != -1:
                families = QFontDatabase.applicationFontFamilies(font_id)
                resolved_family = families[0] if families else family_name
                loaded.append((str(p), resolved_family))
    return loaded


def import_custom_font(db: DatabaseManager, source_path: str | Path) -> str:
    """Copy a .ttf/.otf font into app data dir, register with Qt, and persist in SQLite."""
    src = Path(source_path)
    if not src.exists():
        raise FileNotFoundError(f"Font file not found: {src}")

    dest = get_custom_fonts_dir() / src.name
    if src.resolve() != dest.resolve():
        shutil.copy2(src, dest)

    font_id = QFontDatabase.addApplicationFont(str(dest))
    if font_id == -1:
        raise ValueError("Selected file could not be loaded as a valid font (.ttf / .otf).")

    families = QFontDatabase.applicationFontFamilies(font_id)
    family_name = families[0] if families else src.stem
    db.add_custom_font(str(dest), family_name)
    return family_name


def apply_theme_preset(settings: AppSettings, theme_name: str) -> ThemePreset:
    """Apply a named ThemePreset to AppSettings (preserving typography choices)."""
    preset = THEME_PRESETS.get(theme_name, THEME_PRESETS["Newspaper"])
    settings.theme_name = preset.name

    settings.english_panel.background_color = preset.en_bg
    settings.english_panel.text_color = preset.en_text
    settings.english_panel.highlight_bg_color = preset.en_highlight_bg
    settings.english_panel.highlight_text_color = preset.en_highlight_text
    settings.english_panel.fallback_highlight_bg_color = preset.en_fallback_bg

    settings.bangla_panel.background_color = preset.bn_bg
    settings.bangla_panel.text_color = preset.bn_text
    settings.bangla_panel.highlight_bg_color = preset.bn_highlight_bg
    settings.bangla_panel.highlight_text_color = preset.bn_highlight_text
    settings.bangla_panel.fallback_highlight_bg_color = preset.bn_fallback_bg

    settings.details_panel.background_color = preset.chrome_surface
    settings.details_panel.text_color = preset.bn_text
    settings.details_panel.highlight_bg_color = preset.bn_highlight_bg
    settings.details_panel.highlight_text_color = preset.bn_highlight_text
    settings.details_panel.fallback_highlight_bg_color = preset.bn_fallback_bg
    return preset


def build_qfont(panel: PanelStyleSettings) -> QFont:
    """Create a configured QFont from PanelStyleSettings."""
    font = QFont(panel.font_family, panel.font_size)
    font.setWeight(FONT_WEIGHT_MAP.get(panel.font_weight, QFont.Weight.Normal))
    if panel.letter_spacing != 0.0:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, panel.letter_spacing)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    return font


def build_app_palette(preset: ThemePreset) -> QPalette:
    """Build an explicit QPalette matching the theme so popups and menus never inherit OS dark mismatches."""
    palette = QPalette()
    bg = QColor(preset.chrome_bg)
    surface = QColor(preset.chrome_surface)
    surface_alt = QColor(preset.chrome_surface_alt)
    text = QColor(preset.chrome_text)
    muted = QColor(preset.chrome_muted_text)
    accent = QColor(preset.accent_color)
    accent_text = QColor(preset.accent_text)

    palette.setColor(QPalette.ColorRole.Window, bg)
    palette.setColor(QPalette.ColorRole.WindowText, text)
    palette.setColor(QPalette.ColorRole.Base, surface)
    palette.setColor(QPalette.ColorRole.AlternateBase, surface_alt)
    palette.setColor(QPalette.ColorRole.ToolTipBase, surface)
    palette.setColor(QPalette.ColorRole.ToolTipText, text)
    palette.setColor(QPalette.ColorRole.Text, text)
    palette.setColor(QPalette.ColorRole.Button, surface_alt)
    palette.setColor(QPalette.ColorRole.ButtonText, text)
    palette.setColor(QPalette.ColorRole.BrightText, accent_text)
    palette.setColor(QPalette.ColorRole.Highlight, accent)
    palette.setColor(QPalette.ColorRole.HighlightedText, accent_text)
    palette.setColor(QPalette.ColorRole.PlaceholderText, muted)
    return palette


def build_app_stylesheet(preset: ThemePreset) -> str:
    """Build cohesive, modern cross-platform QSS for CholoPori chrome UI."""
    return f"""
    QMainWindow, QDialog {{
        background-color: {preset.chrome_bg};
        color: {preset.chrome_text};
    }}

    /* Scope UI font-size away from QTextEdit so reading panels scale freely */
    QLabel, QPushButton, QToolButton, QLineEdit, QComboBox,
    QSpinBox, QDoubleSpinBox, QCheckBox, QMenu, QTableWidget, QListWidget, QGroupBox {{
        color: {preset.chrome_text};
        font-size: 13px;
    }}

    QToolTip {{
        background-color: {preset.chrome_surface};
        color: {preset.chrome_text};
        border: 1px solid {preset.chrome_border};
        padding: 4px 8px;
        border-radius: 5px;
    }}

    QScrollArea {{
        background-color: {preset.chrome_surface};
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background-color: {preset.chrome_surface};
    }}

    QToolBar#MainToolbar {{
        background-color: {preset.chrome_surface};
        border: none;
        border-bottom: 1px solid {preset.chrome_border};
        padding: 6px 12px;
        spacing: 6px;
    }}

    QFrame#HeaderBanner {{
        background-color: {preset.chrome_surface};
        border-bottom: 1px solid {preset.chrome_border};
    }}

    QLabel#BrandTitle {{
        font-size: 17px;
        font-weight: 700;
        color: {preset.chrome_text};
        letter-spacing: 0.3px;
    }}

    QLabel#BrandSubtitle {{
        font-size: 11px;
        color: {preset.chrome_muted_text};
    }}

    QLabel#PanelHeaderLabel {{
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 1.0px;
        color: {preset.chrome_muted_text};
        padding: 4px 2px;
    }}

    QFrame#PanelContainer {{
        background-color: {preset.chrome_surface};
        border: 1px solid {preset.chrome_border};
        border-radius: 10px;
    }}

    QFrame#PanelTopBar {{
        background-color: {preset.chrome_surface};
        border-bottom: 1px solid {preset.chrome_border};
        border-top-left-radius: 10px;
        border-top-right-radius: 10px;
    }}

    QSplitter::handle {{
        background-color: {preset.chrome_bg};
    }}
    QSplitter::handle:horizontal {{
        width: 8px;
    }}
    QSplitter::handle:vertical {{
        height: 8px;
    }}
    QSplitter::handle:hover {{
        background-color: {preset.chrome_border};
    }}

    QPushButton, QToolButton {{
        background-color: {preset.chrome_surface_alt};
        color: {preset.chrome_text};
        border: 1px solid {preset.chrome_border};
        border-radius: 7px;
        padding: 5px 11px;
        min-height: 20px;
        font-weight: 500;
    }}
    QToolButton[popupMode="1"] {{
        padding: 5px 24px 5px 11px;
    }}
    QToolButton::menu-indicator {{
        subcontrol-origin: padding;
        subcontrol-position: right center;
        right: 6px;
    }}
    QPushButton#CompactButton {{
        padding: 4px 10px;
        font-size: 12px;
        min-height: 18px;
    }}
    QPushButton:hover, QToolButton:hover {{
        border-color: {preset.accent_color};
    }}
    QPushButton:pressed, QToolButton:pressed {{
        background-color: {preset.chrome_border};
    }}
    QPushButton:disabled, QToolButton:disabled {{
        opacity: 0.5;
        color: {preset.chrome_muted_text};
    }}

    QPushButton#PrimaryButton {{
        background-color: {preset.accent_color};
        color: {preset.accent_text};
        border: 1px solid {preset.accent_color};
        font-weight: 600;
        padding: 5px 14px;
        min-height: 20px;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {preset.accent_hover};
        border-color: {preset.accent_hover};
    }}

    QPushButton#ReadModeButton:checked {{
        background-color: #0F766E;
        color: #FFFFFF;
        border: 1px solid #0D9488;
    }}

    QPushButton#VoiceModeButton {{
        background-color: {preset.chrome_surface_alt};
        color: {preset.chrome_text};
        border: 1px solid {preset.chrome_border};
        font-weight: 600;
        padding: 5px 12px;
        min-height: 20px;
    }}
    QPushButton#VoiceModeButton:checked {{
        background-color: #DC2626;
        color: #FFFFFF;
        border: 1px solid #B91C1C;
    }}

    QPushButton#FloatingExplainBtn {{
        background-color: {preset.accent_color};
        color: {preset.accent_text};
        border: 1px solid {preset.accent_hover};
        border-radius: 16px;
        padding: 6px 14px;
        font-weight: 600;
        font-size: 12px;
    }}
    QPushButton#FloatingExplainBtn:hover {{
        background-color: {preset.accent_hover};
    }}

    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        background-color: {preset.chrome_surface};
        color: {preset.chrome_text};
        border: 1px solid {preset.chrome_border};
        border-radius: 6px;
        padding: 5px 8px;
        min-height: 22px;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{
        border-color: {preset.accent_color};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 22px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {preset.chrome_surface};
        color: {preset.chrome_text};
        border: 1px solid {preset.chrome_border};
        selection-background-color: {preset.accent_color};
        selection-color: {preset.accent_text};
        outline: none;
        padding: 4px;
    }}

    QMenu {{
        background-color: {preset.chrome_surface};
        color: {preset.chrome_text};
        border: 1px solid {preset.chrome_border};
        border-radius: 8px;
        padding: 6px;
    }}
    QMenu::item {{
        background-color: transparent;
        color: {preset.chrome_text};
        padding: 7px 18px;
        border-radius: 5px;
    }}
    QMenu::item:selected {{
        background-color: {preset.accent_color};
        color: {preset.accent_text};
    }}
    QMenu::separator {{
        height: 1px;
        background: {preset.chrome_border};
        margin: 4px 8px;
    }}

    QTabWidget::pane {{
        border: 1px solid {preset.chrome_border};
        border-radius: 8px;
        background-color: {preset.chrome_surface};
        padding: 8px;
    }}
    QTabBar::tab {{
        background-color: {preset.chrome_surface_alt};
        color: {preset.chrome_muted_text};
        border: 1px solid {preset.chrome_border};
        border-bottom: none;
        border-top-left-radius: 7px;
        border-top-right-radius: 7px;
        padding: 7px 16px;
        margin-right: 4px;
        font-weight: 500;
    }}
    QTabBar::tab:selected {{
        background-color: {preset.chrome_surface};
        color: {preset.chrome_text};
        font-weight: 600;
    }}

    QTableWidget, QListWidget {{
        background-color: {preset.chrome_surface};
        color: {preset.chrome_text};
        border: 1px solid {preset.chrome_border};
        border-radius: 7px;
        gridline-color: {preset.chrome_border};
    }}
    QHeaderView::section {{
        background-color: {preset.chrome_surface_alt};
        color: {preset.chrome_text};
        padding: 6px;
        border: none;
        border-bottom: 1px solid {preset.chrome_border};
        font-weight: 600;
    }}

    QStatusBar {{
        background-color: {preset.chrome_surface};
        color: {preset.chrome_muted_text};
        border-top: 1px solid {preset.chrome_border};
        padding: 3px 10px;
    }}
    QStatusBar::item {{
        border: none;
    }}

    QGroupBox {{
        border: 1px solid {preset.chrome_border};
        border-radius: 8px;
        margin-top: 12px;
        padding-top: 12px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 6px;
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {preset.chrome_border};
        border-radius: 5px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {preset.chrome_muted_text};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    """
