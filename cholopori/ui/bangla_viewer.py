"""Right reading panel: Bangla translation viewer with synchronized highlighting and Easy Bangla trigger."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QContextMenuEvent, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QPushButton, QTextEdit, QWidget

from cholopori.alignment_engine import (
    python_index_to_utf16_offset,
    utf16_offset_to_python_index,
)
from cholopori.ui.widgets import BaseReadingTextEdit


class BanglaTranslationViewer(BaseReadingTextEdit):
    """Read-only Bangla viewer with synchronized Read Mode highlighting and Easy Bangla popup trigger."""

    explainRequested = Signal(str, int, int)  # selected_text, py_start, py_end

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.setPlaceholderText(
            "বাংলা অনুবাদ এখানে প্রদর্শিত হবে।\n\n"
            "যেকোনো বাংলা শব্দ, বাক্যাংশ বা বাক্য সিলেক্ট করে 'Explain in Easy Bangla' চাপলে "
            "সহজ বাংলায় অর্থ ও ব্যাখ্যা দেখা যাবে।"
        )

        # Floating action button shown when user selects Bangla text
        self._explain_btn = QPushButton("Explain in Easy Bangla", self.viewport())
        self._explain_btn.setObjectName("FloatingExplainBtn")
        self._explain_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._explain_btn.hide()
        self._explain_btn.clicked.connect(self._trigger_explain_from_selection)

        self._repos_timer = QTimer(self)
        self._repos_timer.setSingleShot(True)
        self._repos_timer.setInterval(40)
        self._repos_timer.timeout.connect(self._update_floating_button)

        self.selectionChanged.connect(self._on_selection_changed)
        self.verticalScrollBar().valueChanged.connect(lambda _: self._update_floating_button())

    def _on_selection_changed(self) -> None:
        if self.textCursor().hasSelection() and self.textCursor().selectedText().strip():
            self._repos_timer.start()
        else:
            self._explain_btn.hide()

    def _update_floating_button(self) -> None:
        cursor = self.textCursor()
        selected = cursor.selectedText().strip()
        if not cursor.hasSelection() or not selected:
            self._explain_btn.hide()
            return

        # Position near the end of the selection inside viewport
        end_cur = QTextCursor(cursor)
        end_cur.setPosition(cursor.selectionEnd())
        rect = self.cursorRect(end_cur)

        self._explain_btn.adjustSize()
        btn_w = self._explain_btn.width()
        btn_h = self._explain_btn.height()
        vp_rect = self.viewport().rect()

        x = max(8, min(rect.left() - btn_w // 3, vp_rect.width() - btn_w - 10))
        y = rect.bottom() + 8
        if y + btn_h > vp_rect.height() - 8:
            y = max(8, rect.top() - btn_h - 8)

        self._explain_btn.move(QPoint(x, y))
        self._explain_btn.show()
        self._explain_btn.raise_()

    def _trigger_explain_from_selection(self) -> None:
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return
        raw_selected = cursor.selectedText().replace("\u2029", "\n").strip()
        if not raw_selected:
            return
        full_text = self.toPlainText()
        py_start = utf16_offset_to_python_index(full_text, cursor.selectionStart())
        py_end = utf16_offset_to_python_index(full_text, cursor.selectionEnd())
        self._explain_btn.hide()
        self.explainRequested.emit(raw_selected, py_start, py_end)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = self.createStandardContextMenu()
        cursor = self.textCursor()
        if cursor.hasSelection() and cursor.selectedText().strip():
            menu.addSeparator()
            explain_action = menu.addAction("Explain in Easy Bangla")
            explain_action.triggered.connect(self._trigger_explain_from_selection)
        menu.exec(event.globalPos())

    def apply_read_highlight(
        self,
        bn_start: int,
        bn_end: int,
        *,
        is_sentence_fallback: bool = False,
    ) -> None:
        """Highlight the aligned Bangla word, phrase, or fallback sentence."""
        text = self.toPlainText()
        if bn_end <= bn_start or bn_start >= len(text):
            self.clear_read_selections()
            return

        bn_end = min(bn_end, len(text))
        sel = QTextEdit.ExtraSelection()
        cur = self.textCursor()
        cur.setPosition(python_index_to_utf16_offset(text, bn_start))
        cur.setPosition(
            python_index_to_utf16_offset(text, bn_end),
            QTextCursor.MoveMode.KeepAnchor,
        )
        sel.cursor = cur

        fmt = QTextCharFormat()
        if is_sentence_fallback:
            fmt.setBackground(QColor(self._panel_style.fallback_highlight_bg_color))
            fmt.setFontUnderline(True)
        else:
            fmt.setBackground(QColor(self._panel_style.highlight_bg_color))
            fmt.setForeground(QColor(self._panel_style.highlight_text_color))
            fmt.setFontWeight(QFont.Weight.Bold)
        sel.format = fmt

        self.set_read_selections([sel])

        # Gently scroll Bangla pane only if the highlighted span is completely outside viewport
        start_cur = QTextCursor(self.document())
        start_cur.setPosition(cur.selectionStart())
        rect = self.cursorRect(start_cur)
        vp_h = self.viewport().height()
        if rect.top() < 12 or rect.bottom() > vp_h - 12:
            saved_scroll = self.verticalScrollBar().value()
            target_scroll = saved_scroll + rect.top() - vp_h // 3
            self.verticalScrollBar().setValue(max(0, target_scroll))
