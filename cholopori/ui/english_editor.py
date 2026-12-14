"""Left reading panel: English text editor with instant Read Mode hover tracking."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QHoverEvent,
    QMouseEvent,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import QTextEdit, QWidget

from cholopori.alignment_engine import (
    extract_english_word_bounds,
    python_index_to_utf16_offset,
    utf16_offset_to_python_index,
)
from cholopori.ocr_service import SUPPORTED_IMAGE_EXTENSIONS
from cholopori.ui.widgets import BaseReadingTextEdit


def _extract_image_paths(mime_data: QMimeData | None) -> list[str]:
    """Return local image file paths from drag-and-drop MIME data."""
    if mime_data is None or not mime_data.hasUrls():
        return []
    paths: list[str] = []
    for url in mime_data.urls():
        if url.isLocalFile():
            local = url.toLocalFile()
            if local and Path(local).suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS:
                paths.append(local)
    return paths


class EnglishReadingEditor(BaseReadingTextEdit):
    """Editable English reading panel supporting live Read Mode word hover highlighting."""

    hoveredCharChanged = Signal(int)  # Python string char index, or -1 when not over a word
    imageDropped = Signal(list)  # list[str] of local image file paths for OCR

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._read_mode_active = False
        self._last_emitted_pos = -1
        self._last_emitted_span: tuple[int, int] | None = None
        self._cursor_is_hand = False

        self.setPlaceholderText(
            "Paste or type an English article, paragraph, or story here...\n"
            "Or upload / drop an image to extract text with OCR.\n\n"
            "Then click Translate to generate a natural Bangla translation with "
            "synchronized Read Mode word highlighting."
        )
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.viewport().installEventFilter(self)

    def set_read_mode(self, enabled: bool) -> None:
        """Enable or disable instant hover tracking for Read Mode."""
        self._read_mode_active = enabled
        if not enabled:
            self._last_emitted_pos = -1
            self._last_emitted_span = None
            self.clear_read_selections()
            if self._cursor_is_hand:
                self._cursor_is_hand = False
                self.viewport().setCursor(Qt.CursorShape.IBeamCursor)

    def is_read_mode(self) -> bool:
        return self._read_mode_active

    def _resolve_hovered_python_index(self, pos) -> int:
        text = self.toPlainText()
        if not text:
            return -1

        cursor = self.cursorForPosition(pos)
        caret_rect = self.cursorRect(cursor)

        # Reject positions vertically outside the line or far into right-hand blank space
        max_dy = max(18, caret_rect.height())
        max_dx = max(24, self._panel_style.font_size * 2)
        if abs(pos.y() - caret_rect.center().y()) > max_dy:
            return -1
        if abs(pos.x() - caret_rect.left()) > max_dx:
            return -1

        utf16_pos = cursor.position()
        py_idx = utf16_offset_to_python_index(text, utf16_pos)

        # If caret landed on the right edge of a word (e.g. just before a space),
        # check the character immediately to the left if mouse x is left of caret.
        if extract_english_word_bounds(text, py_idx) is not None:
            return py_idx

        if py_idx > 0 and extract_english_word_bounds(text, py_idx - 1) is not None:
            prev_cur = self.textCursor()
            prev_cur.setPosition(max(0, utf16_pos - 1))
            prev_rect = self.cursorRect(prev_cur)
            if prev_rect.left() - 4 <= pos.x() <= caret_rect.right() + 4:
                return py_idx - 1

        return -1

    def _handle_hover_point(self, pos) -> None:
        char_idx = self._resolve_hovered_python_index(pos)
        span = extract_english_word_bounds(self.toPlainText(), char_idx) if char_idx >= 0 else None
        if span != self._last_emitted_span:
            self._last_emitted_span = span
            self._last_emitted_pos = char_idx if span is not None else -1
            self.hoveredCharChanged.emit(self._last_emitted_pos)

        want_hand = span is not None
        if want_hand != self._cursor_is_hand:
            self._cursor_is_hand = want_hand
            self.viewport().setCursor(
                Qt.CursorShape.PointingHandCursor if want_hand else Qt.CursorShape.IBeamCursor
            )

    def eventFilter(self, watched, event: QEvent) -> bool:
        if watched is self.viewport() and self._read_mode_active:
            etype = event.type()
            if etype == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
                self._handle_hover_point(event.position().toPoint())
            elif etype in (QEvent.Type.HoverEnter, QEvent.Type.HoverMove) and isinstance(
                event, QHoverEvent
            ):
                self._handle_hover_point(event.position().toPoint())
            elif etype in (QEvent.Type.Leave, QEvent.Type.HoverLeave):
                if self._last_emitted_pos != -1 or self._last_emitted_span is not None:
                    self._last_emitted_pos = -1
                    self._last_emitted_span = None
                    self.hoveredCharChanged.emit(-1)
                if self._cursor_is_hand:
                    self._cursor_is_hand = False
                    self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        return super().eventFilter(watched, event)

    def apply_read_highlight(
        self,
        word_start: int,
        word_end: int,
        phrase_start: int | None = None,
        phrase_end: int | None = None,
    ) -> None:
        """Visually highlight and bold the hovered English word (and optional phrase)."""
        text = self.toPlainText()
        selections: list[QTextEdit.ExtraSelection] = []

        # Optional multi-word phrase background tint
        if (
            phrase_start is not None
            and phrase_end is not None
            and phrase_end > phrase_start
            and (phrase_start < word_start or phrase_end > word_end)
        ):
            phrase_sel = QTextEdit.ExtraSelection()
            p_cur = self.textCursor()
            p_cur.setPosition(python_index_to_utf16_offset(text, phrase_start))
            p_cur.setPosition(
                python_index_to_utf16_offset(text, phrase_end),
                QTextCursor.MoveMode.KeepAnchor,
            )
            phrase_sel.cursor = p_cur
            p_fmt = QTextCharFormat()
            p_fmt.setBackground(QColor(self._panel_style.fallback_highlight_bg_color))
            p_fmt.setFontUnderline(True)
            phrase_sel.format = p_fmt
            selections.append(phrase_sel)

        # Primary hovered word: bold + highlight
        if word_end > word_start:
            word_sel = QTextEdit.ExtraSelection()
            w_cur = self.textCursor()
            w_cur.setPosition(python_index_to_utf16_offset(text, word_start))
            w_cur.setPosition(
                python_index_to_utf16_offset(text, word_end),
                QTextCursor.MoveMode.KeepAnchor,
            )
            word_sel.cursor = w_cur
            w_fmt = QTextCharFormat()
            w_fmt.setFontWeight(QFont.Weight.Bold)
            w_fmt.setBackground(QColor(self._panel_style.highlight_bg_color))
            w_fmt.setForeground(QColor(self._panel_style.highlight_text_color))
            word_sel.format = w_fmt
            selections.append(word_sel)

        self.set_read_selections(selections)

    def visible_char_range(self) -> tuple[int, int]:
        """Return (start, end) Python character offsets currently visible in the viewport."""
        text = self.toPlainText()
        if not text:
            return 0, 0
        vp = self.viewport().rect()
        if vp.height() <= 0 or vp.width() <= 0:
            return 0, len(text)

        top_cur = self.cursorForPosition(QPoint(0, 0))
        bot_cur = self.cursorForPosition(QPoint(max(0, vp.width() - 1), max(0, vp.height() - 1)))
        start = utf16_offset_to_python_index(text, top_cur.position())
        end = utf16_offset_to_python_index(text, bot_cur.position())

        if end <= start:
            return 0, len(text)
        # Expand to include the full word at the end of the last visible line
        while end < len(text) and text[end].isalnum():
            end += 1
        return start, max(start, end)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if _extract_image_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if _extract_image_paths(event.mimeData()):
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        paths = _extract_image_paths(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.imageDropped.emit(paths)
            return
        super().dropEvent(event)
