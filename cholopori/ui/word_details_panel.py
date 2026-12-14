"""Third reading panel: customizable Word Details inspector showing Google Translate meaning & grammar."""

from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QWidget

from cholopori.models import PanelStyleSettings, WordLookupResult
from cholopori.ui.widgets import BaseReadingTextEdit


class WordDetailsPanel(BaseReadingTextEdit):
    """
    Customizable 3rd panel displaying the hovered English word's Google Translate
    Bangla meaning and grammatical identity (e.g., Compound Noun, Copulative Verb).

    Inherits BaseReadingTextEdit so all typography, color, spacing, opacity,
    background image/texture, margin, and reading-width settings work identically
    to the English and Bangla panels.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self._last_state: tuple[str, WordLookupResult | None, str] = ("idle", None, "")
        self.setPlaceholderText(
            "Enable Read Mode and hover over any English word to inspect its Google Translate "
            "Bangla meaning and grammatical identity (e.g., Compound Noun, Copulative Verb)."
        )

    def apply_panel_style(self, style: PanelStyleSettings) -> None:
        """Apply panel typography/colors and re-render the current word card cleanly."""
        super().apply_panel_style(style)
        mode, result, loading_word = self._last_state
        if mode == "result" and result is not None:
            self.show_lookup_result(result)
        elif mode == "loading" and loading_word:
            self.show_loading(loading_word)

    def _apply_document_block_formatting(self) -> None:
        """
        Keep rich HTML spans (bold badges / colors) intact while updating block alignment
        and line spacing from PanelStyleSettings.
        """
        self._applying_block_format = True
        doc = self.document()
        was_self_blocked = self.blockSignals(True)
        was_doc_blocked = doc.blockSignals(True)
        try:
            from PySide6.QtGui import QTextBlockFormat, QTextOption
            from cholopori.ui.widgets import _ALIGNMENT_MAP

            style = self._panel_style
            align = _ALIGNMENT_MAP.get(style.text_alignment, Qt.AlignmentFlag.AlignLeft)
            opt = QTextOption()
            opt.setAlignment(align)
            doc.setDefaultTextOption(opt)

            cursor = QTextCursor(doc)
            cursor.select(QTextCursor.SelectionType.Document)

            block_fmt = QTextBlockFormat()
            block_fmt.setAlignment(align)
            block_fmt.setLineHeight(
                max(100.0, style.line_spacing * 100.0),
                QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
            )
            block_fmt.setBottomMargin(4.0)
            cursor.mergeBlockFormat(block_fmt)
        finally:
            doc.blockSignals(was_doc_blocked)
            self.blockSignals(was_self_blocked)
            self._applying_block_format = False

    def show_idle(self) -> None:
        """Reset panel to placeholder state."""
        self._last_state = ("idle", None, "")
        self.clear()

    def show_loading(self, word: str, grammar_hint: str = "") -> None:
        """Display immediate feedback while fetching Google Translate meaning."""
        self._last_state = ("loading", None, word)
        style = self._panel_style
        safe_word = html.escape(word)
        safe_hint = html.escape(grammar_hint)
        badge_bg = style.highlight_bg_color
        badge_fg = style.highlight_text_color
        fg = style.text_color
        sz = style.font_size
        family = html.escape(style.font_family)

        grammar_html = (
            f'&nbsp;&nbsp;<span style="background-color:{badge_bg}; color:{badge_fg}; '
            f'font-weight:600; padding:2px 8px;">&nbsp;{safe_hint}&nbsp;</span>'
            if safe_hint
            else ""
        )

        markup = (
            f'<div style="font-family:\'{family}\'; font-size:{sz}pt; color:{fg};">'
            f'<p style="margin:0 0 6px 0;">'
            f'<span style="font-weight:700; font-size:{sz + 2}pt;">{safe_word}</span>'
            f'{grammar_html}</p>'
            f'<p style="margin:0; opacity:0.8;">Looking up Google Translate meaning...</p>'
            f'</div>'
        )
        self.setHtml(markup)
        self._apply_document_block_formatting()

    def show_lookup_result(self, result: WordLookupResult) -> None:
        """Render the hovered word's Google Translate Bangla meaning and grammatical identity."""
        self._last_state = ("result", result, "")
        style = self._panel_style
        safe_word = html.escape(result.word)
        safe_meaning = html.escape(result.bangla_meaning)
        safe_grammar = html.escape(result.grammatical_identity)
        badge_bg = style.highlight_bg_color
        badge_fg = style.highlight_text_color
        fg = style.text_color
        sz = style.font_size
        family = html.escape(style.font_family)

        extras_html = ""
        if result.extra_meanings:
            joined = html.escape(" • ".join(result.extra_meanings[:5]))
            extras_html = (
                f'<p style="margin:4px 0 0 0; font-size:{max(10, sz - 1)}pt;">'
                f'<b>Other meanings:</b> {joined}</p>'
            )

        markup = (
            f'<div style="font-family:\'{family}\'; font-size:{sz}pt; color:{fg};">'
            f'<p style="margin:0 0 6px 0;">'
            f'<span style="font-weight:700; font-size:{sz + 2}pt;">{safe_word}</span>'
            f'&nbsp;&nbsp;'
            f'<span style="background-color:{badge_bg}; color:{badge_fg}; font-weight:600;">'
            f'&nbsp;{safe_grammar}&nbsp;</span>'
            f'</p>'
            f'<p style="margin:0;">'
            f'<b>Google Translate:</b>&nbsp;&nbsp;'
            f'<span style="font-weight:600; font-size:{sz + 1}pt;">{safe_meaning}</span>'
            f'</p>'
            f'{extras_html}'
            f'</div>'
        )
        self.setHtml(markup)
        self._apply_document_block_formatting()
