"""Reusable editorial widgets and base reading canvas for CholoPori."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QPainter,
    QPixmap,
    QResizeEvent,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextOption,
)
from PySide6.QtWidgets import (
    QColorDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from cholopori.alignment_engine import python_index_to_utf16_offset
from cholopori.models import PanelStyleSettings
from cholopori.theme_manager import FONT_WEIGHT_MAP, build_qfont

_ALIGNMENT_MAP = {
    "left": Qt.AlignmentFlag.AlignLeft,
    "justify": Qt.AlignmentFlag.AlignJustify,
    "center": Qt.AlignmentFlag.AlignHCenter,
    "right": Qt.AlignmentFlag.AlignRight,
}


class BaseReadingTextEdit(QTextEdit):
    """
    Editorial reading canvas supporting independent typography, line/letter spacing,
    centered reading width, custom background images/textures, and layered ExtraSelections.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._panel_style = PanelStyleSettings(font_family="Georgia", font_size=17)
        self._bg_pixmap: QPixmap | None = None
        self._bg_image_path_loaded = ""
        self._read_selections: list[QTextEdit.ExtraSelection] = []
        self._search_selections: list[QTextEdit.ExtraSelection] = []
        self._applying_block_format = False

        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAcceptRichText(False)
        self.setTabChangesFocus(False)
        self.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.viewport().setAutoFillBackground(False)
        self.setAutoFillBackground(False)

        self.textChanged.connect(self._on_text_changed_apply_spacing)

    def apply_panel_style(self, style: PanelStyleSettings) -> None:
        """Apply font, color, spacing, background image, opacity, and width settings."""
        self._panel_style = style
        font = build_qfont(style)
        self.setFont(font)
        self.document().setDefaultFont(font)

        if style.background_image_path != self._bg_image_path_loaded:
            self._bg_image_path_loaded = style.background_image_path
            if style.background_image_path and Path(style.background_image_path).exists():
                pix = QPixmap(style.background_image_path)
                self._bg_pixmap = pix if not pix.isNull() else None
            else:
                self._bg_pixmap = None

        text_color = QColor(style.text_color)
        palette = self.palette()
        palette.setColor(palette.ColorRole.Text, text_color)
        palette.setColor(palette.ColorRole.WindowText, text_color)
        palette.setColor(palette.ColorRole.Base, QColor(0, 0, 0, 0))
        self.setPalette(palette)

        escaped_family = style.font_family.replace('"', '\\"')
        self.setStyleSheet(
            f'QTextEdit {{ background: transparent; color: {style.text_color}; '
            f'font-family: "{escaped_family}"; font-size: {style.font_size}pt; '
            f'font-weight: {style.font_weight}; '
            f'selection-background-color: {style.highlight_bg_color}; '
            f'selection-color: {style.highlight_text_color}; border: none; }}'
        )

        self._update_viewport_margins()
        self._apply_document_block_formatting()
        self.viewport().update()

    def _update_viewport_margins(self) -> None:
        style = self._panel_style
        sb_w = self.verticalScrollBar().width() if self.verticalScrollBar().isVisible() else 0
        avail_w = max(240, self.width() - sb_w)
        base_side = style.margin_horizontal + style.padding
        # Center reading column only when panel exceeds max_reading_width
        extra_side = max(0, (avail_w - style.max_reading_width) // 2)
        side_margin = max(base_side, extra_side)
        top_bottom = style.margin_vertical + style.padding
        self.setViewportMargins(side_margin, top_bottom, side_margin, top_bottom)

    def _on_text_changed_apply_spacing(self) -> None:
        if not self._applying_block_format:
            self._apply_document_block_formatting()

    def _apply_document_block_formatting(self) -> None:
        """Apply font metrics, line height, and alignment uniformly without polluting undo history."""
        self._applying_block_format = True
        doc = self.document()
        was_undo = doc.isUndoRedoEnabled()
        was_self_blocked = self.blockSignals(True)
        was_doc_blocked = doc.blockSignals(True)
        doc.setUndoRedoEnabled(False)
        try:
            style = self._panel_style
            align = _ALIGNMENT_MAP.get(style.text_alignment, Qt.AlignmentFlag.AlignLeft)
            opt = QTextOption()
            opt.setAlignment(align)
            doc.setDefaultTextOption(opt)

            cursor = QTextCursor(doc)
            cursor.select(QTextCursor.SelectionType.Document)

            char_fmt = QTextCharFormat()
            char_fmt.setFontFamilies([style.font_family])
            char_fmt.setFontPointSize(float(style.font_size))
            char_fmt.setFontWeight(FONT_WEIGHT_MAP.get(style.font_weight, QFont.Weight.Normal))
            char_fmt.setFontLetterSpacingType(QFont.SpacingType.AbsoluteSpacing)
            char_fmt.setFontLetterSpacing(float(style.letter_spacing))
            cursor.mergeCharFormat(char_fmt)

            block_fmt = QTextBlockFormat()
            block_fmt.setAlignment(align)
            block_fmt.setLineHeight(
                max(100.0, style.line_spacing * 100.0),
                QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
            )
            block_fmt.setBottomMargin(max(4.0, style.font_size * 0.35))
            cursor.mergeBlockFormat(block_fmt)
        finally:
            doc.setUndoRedoEnabled(was_undo)
            doc.blockSignals(was_doc_blocked)
            self.blockSignals(was_self_blocked)
            self._applying_block_format = False

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_viewport_margins()

    def paintEvent(self, event) -> None:
        """Paint custom background color, opacity, and optional texture/image before text."""
        dirty_rect = event.rect()
        painter = QPainter(self.viewport())
        painter.save()
        painter.setClipRect(dirty_rect)

        bg_color = QColor(self._panel_style.background_color)
        alpha = max(0.15, min(1.0, self._panel_style.panel_opacity))
        bg_color.setAlphaF(alpha)
        painter.fillRect(dirty_rect, bg_color)

        if self._bg_pixmap is not None and not self._bg_pixmap.isNull():
            img_opacity = max(0.0, min(1.0, self._panel_style.background_image_opacity))
            if img_opacity > 0.0:
                painter.setOpacity(img_opacity)
                vp_rect = self.viewport().rect()
                # Tile subtle small textures (<= 256px) or cover-scale photos/backgrounds
                if self._bg_pixmap.width() <= 256 and self._bg_pixmap.height() <= 256:
                    painter.drawTiledPixmap(vp_rect, self._bg_pixmap)
                else:
                    scaled = self._bg_pixmap.scaled(
                        vp_rect.size(),
                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                    x = (vp_rect.width() - scaled.width()) // 2
                    y = (vp_rect.height() - scaled.height()) // 2
                    painter.drawPixmap(x, y, scaled)

        painter.restore()
        painter.end()
        super().paintEvent(event)

    def _refresh_extra_selections(self) -> None:
        self.setExtraSelections(self._search_selections + self._read_selections)

    def set_read_selections(self, selections: list[QTextEdit.ExtraSelection]) -> None:
        """Update Read Mode highlight selections."""
        self._read_selections = selections
        self._refresh_extra_selections()

    def clear_read_selections(self) -> None:
        """Clear Read Mode highlight selections."""
        if self._read_selections:
            self._read_selections = []
            self._refresh_extra_selections()

    def highlight_search_matches(self, query: str, current_index: int = 0) -> tuple[int, int]:
        """Highlight all search occurrences and scroll to `current_index`. Returns (total, active_idx)."""
        self._search_selections = []
        cleaned = query.strip()
        if not cleaned:
            self._refresh_extra_selections()
            return 0, 0

        text = self.toPlainText()
        lower_text = text.lower()
        lower_query = cleaned.lower()

        matches: list[tuple[int, int]] = []
        pos = 0
        while True:
            idx = lower_text.find(lower_query, pos)
            if idx == -1:
                break
            matches.append((idx, idx + len(cleaned)))
            pos = idx + max(1, len(cleaned))

        if not matches:
            self._refresh_extra_selections()
            return 0, 0

        active = current_index % len(matches)
        for i, (s, e) in enumerate(matches):
            sel = QTextEdit.ExtraSelection()
            cur = self.textCursor()
            cur.setPosition(python_index_to_utf16_offset(text, s))
            cur.setPosition(
                python_index_to_utf16_offset(text, e),
                QTextCursor.MoveMode.KeepAnchor,
            )
            sel.cursor = cur
            fmt = QTextCharFormat()
            if i == active:
                fmt.setBackground(QColor("#F97316"))
                fmt.setForeground(QColor("#FFFFFF"))
            else:
                fmt.setBackground(QColor("#FDBA74"))
                fmt.setForeground(QColor("#111827"))
            sel.format = fmt
            self._search_selections.append(sel)

        self._refresh_extra_selections()

        # Scroll active match into view
        active_sel = self._search_selections[active]
        self.setTextCursor(active_sel.cursor)
        self.ensureCursorVisible()
        return len(matches), active + 1


class ColorPickerButton(QPushButton):
    """Button displaying a live color swatch and opening QColorDialog on click."""

    colorChanged = Signal(str)

    def __init__(self, initial_color: str = "#FFFFFF", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._color = initial_color
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(110)
        self.clicked.connect(self._pick_color)
        self._refresh_appearance()

    def color(self) -> str:
        return self._color

    def set_color(self, hex_color: str) -> None:
        self._color = hex_color
        self._refresh_appearance()

    def _refresh_appearance(self) -> None:
        qcol = QColor(self._color)
        luminance = 0.299 * qcol.red() + 0.587 * qcol.green() + 0.114 * qcol.blue()
        fg = "#111827" if luminance > 150 else "#FFFFFF"
        self.setText(self._color.upper())
        self.setStyleSheet(
            f"QPushButton {{ background-color: {self._color}; color: {fg}; "
            "border: 1px solid #94A3B8; border-radius: 6px; padding: 5px 10px; font-weight: 600; }"
        )

    def _pick_color(self) -> None:
        chosen = QColorDialog.getColor(QColor(self._color), self, "Choose Color")
        if chosen.isValid():
            self._color = chosen.name()
            self._refresh_appearance()
            self.colorChanged.emit(self._color)


class SearchBarWidget(QFrame):
    """Compact inline search bar for searching English or Bangla panels."""

    searchChanged = Signal(str, str)  # query, target ('english' | 'bangla')
    nextRequested = Signal()
    prevRequested = Signal()
    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PanelContainer")
        self._target = "english"

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search text in article...")
        self.search_input.textChanged.connect(self._emit_search)
        self.search_input.returnPressed.connect(self.nextRequested.emit)

        self.target_en_btn = QPushButton("English")
        self.target_en_btn.setCheckable(True)
        self.target_en_btn.setChecked(True)
        self.target_en_btn.clicked.connect(lambda: self._set_target("english"))

        self.target_bn_btn = QPushButton("Bangla")
        self.target_bn_btn.setCheckable(True)
        self.target_bn_btn.clicked.connect(lambda: self._set_target("bangla"))

        self.count_label = QLabel("0/0")
        self.count_label.setMinimumWidth(46)
        self.count_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.prev_btn = QPushButton("Prev")
        self.prev_btn.clicked.connect(self.prevRequested.emit)
        self.next_btn = QPushButton("Next")
        self.next_btn.clicked.connect(self.nextRequested.emit)
        self.close_btn = QPushButton("Close")
        self.close_btn.clicked.connect(self._on_close)

        layout.addWidget(QLabel("Find:"))
        layout.addWidget(self.search_input, 1)
        layout.addWidget(self.target_en_btn)
        layout.addWidget(self.target_bn_btn)
        layout.addWidget(self.count_label)
        layout.addWidget(self.prev_btn)
        layout.addWidget(self.next_btn)
        layout.addWidget(self.close_btn)

    def target(self) -> str:
        return self._target

    def _set_target(self, target: str) -> None:
        self._target = target
        self.target_en_btn.setChecked(target == "english")
        self.target_bn_btn.setChecked(target == "bangla")
        self._emit_search()

    def _emit_search(self) -> None:
        self.searchChanged.emit(self.search_input.text(), self._target)

    def update_count(self, active: int, total: int) -> None:
        self.count_label.setText(f"{active}/{total}")

    def focus_input(self) -> None:
        self.show()
        self.search_input.setFocus()
        self.search_input.selectAll()

    def _on_close(self) -> None:
        self.search_input.clear()
        self.hide()
        self.closed.emit()


class LoadingBanner(QFrame):
    """Non-intrusive progress banner displayed during Gemini translation/explanation."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PanelContainer")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(5)

        top_row = QHBoxLayout()
        self.status_label = QLabel("Translating with Gemini...")
        self.status_label.setStyleSheet("font-weight: 600;")
        top_row.addWidget(self.status_label)
        top_row.addStretch()

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 0)  # Indeterminate by default

        layout.addLayout(top_row)
        layout.addWidget(self.progress_bar)
        self.hide()

    def start(self, message: str) -> None:
        self.status_label.setText(message)
        self.progress_bar.setRange(0, 0)
        self.show()

    def update_progress(self, message: str, done: int, total: int) -> None:
        self.status_label.setText(message)
        if total > 0:
            self.progress_bar.setRange(0, total)
            self.progress_bar.setValue(done)

    def stop(self) -> None:
        self.hide()


class FlowLayout(QLayout):
    """Responsive wrapping layout that reflows toolbar controls onto new rows as width shrinks."""

    def __init__(
        self,
        parent: QWidget | None = None,
        margin: int = -1,
        h_spacing: int = 8,
        v_spacing: int = 6,
    ) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self._h_space = h_spacing
        self._v_space = v_spacing
        if margin >= 0:
            self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int) -> QLayoutItem | None:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, max(1, width), 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize(0, 0)
        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            size = size.expandedTo(item.minimumSize())
        left, top, right, bottom = self.getContentsMargins()
        size += QSize(max(0, left) + max(0, right), max(0, top) + max(0, bottom))
        return size

    def _do_layout(self, rect: QRect, *, test_only: bool) -> int:
        left, top, right, bottom = self.getContentsMargins()
        effective = rect.adjusted(left, top, -right, -bottom)
        max_right = effective.right()

        rows: list[list[tuple[QLayoutItem, QSize]]] = []
        current_row: list[tuple[QLayoutItem, QSize]] = []
        x = effective.x()

        for item in self._items:
            widget = item.widget()
            if widget is not None and widget.isHidden():
                continue
            hint = item.sizeHint()
            next_x = x + hint.width()
            if current_row and (next_x - 1) > max_right:
                rows.append(current_row)
                current_row = [(item, hint)]
                x = effective.x() + hint.width() + self._h_space
            else:
                current_row.append((item, hint))
                x = next_x + self._h_space

        if current_row:
            rows.append(current_row)

        y = effective.y()
        for idx, row in enumerate(rows):
            row_height = max(hint.height() for _, hint in row)
            if not test_only:
                rx = effective.x()
                for item, hint in row:
                    iy = y + max(0, (row_height - hint.height()) // 2)
                    item.setGeometry(QRect(QPoint(rx, iy), hint))
                    rx += hint.width() + self._h_space
            y += row_height
            if idx + 1 < len(rows):
                y += self._v_space

        return y - rect.y() + bottom


def clamp_window_to_screen(
    widget: QWidget,
    target_w: int,
    target_h: int,
    *,
    min_w: int,
    min_h: int,
) -> None:
    """Size `widget` comfortably within the primary screen's available geometry."""
    screen = widget.screen() or QGuiApplication.primaryScreen()
    if screen is None:
        widget.setMinimumSize(min_w, min_h)
        widget.resize(max(min_w, target_w), max(min_h, target_h))
        return

    avail = screen.availableGeometry()
    avail_w = max(400, avail.width())
    avail_h = max(300, avail.height())

    eff_min_w = min(min_w, max(360, avail_w - 24))
    eff_min_h = min(min_h, max(280, avail_h - 24))
    widget.setMinimumSize(eff_min_w, eff_min_h)

    init_w = max(eff_min_w, min(target_w, int(avail_w * 0.94)))
    init_h = max(eff_min_h, min(target_h, int(avail_h * 0.92)))
    widget.resize(init_w, init_h)
