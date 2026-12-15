"""Popup dialog displaying Easy Bangla explanations for selected Bangla text."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from cholopori.models import EasyBanglaExplanation
from cholopori.ui.widgets import clamp_window_to_screen


class EasyBanglaDialog(QDialog):
    """Clean editorial popup window presenting simple Bangla explanations."""

    def __init__(
        self,
        selected_text: str,
        bangla_font_family: str = "Kohinoor Bangla",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Easy Bangla Explanation — সহজ বাংলা ব্যাখ্যা")
        clamp_window_to_screen(self, 580, 500, min_w=400, min_h=320)
        self._bangla_font = QFont(bangla_font_family, 14)
        self._explanation: EasyBanglaExplanation | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 16)
        root.setSpacing(12)

        # Selected text header card
        header_card = QFrame()
        header_card.setObjectName("PanelContainer")
        header_layout = QVBoxLayout(header_card)
        header_layout.setContentsMargins(14, 12, 14, 12)
        header_layout.setSpacing(4)

        caption = QLabel("নির্বাচিত অংশ (Selected Text)")
        caption.setObjectName("PanelHeaderLabel")
        self.selected_label = QLabel(selected_text)
        self.selected_label.setWordWrap(True)
        selected_font = QFont(bangla_font_family, 15)
        selected_font.setWeight(QFont.Weight.DemiBold)
        self.selected_label.setFont(selected_font)
        self.selected_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        header_layout.addWidget(caption)
        header_layout.addWidget(self.selected_label)
        root.addWidget(header_card)

        # Loading indicator
        self.loading_box = QFrame()
        loading_layout = QVBoxLayout(self.loading_box)
        loading_layout.setContentsMargins(4, 16, 4, 16)
        loading_layout.setSpacing(8)
        self.loading_label = QLabel("সহজ বাংলায় ব্যাখ্যা তৈরি করা হচ্ছে...")
        self.loading_label.setFont(self._bangla_font)
        self.loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.loading_bar = QProgressBar()
        self.loading_bar.setRange(0, 0)
        self.loading_bar.setFixedHeight(6)
        loading_layout.addWidget(self.loading_label)
        loading_layout.addWidget(self.loading_bar)
        root.addWidget(self.loading_box)

        # Error box
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet(
            "background-color: #FEF2F2; color: #991B1B; border: 1px solid #FECACA; "
            "border-radius: 8px; padding: 12px; font-weight: 500;"
        )
        self.error_label.hide()
        root.addWidget(self.error_label)

        # Scrollable explanation content
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(0, 0, 4, 0)
        self.content_layout.setSpacing(10)
        self.scroll_area.setWidget(self.content_widget)
        self.scroll_area.hide()
        root.addWidget(self.scroll_area, 1)

        # Footer buttons
        footer = QHBoxLayout()
        self.model_label = QLabel("")
        self.model_label.setObjectName("BrandSubtitle")
        footer.addWidget(self.model_label)
        footer.addStretch()

        self.copy_btn = QPushButton("Copy Explanation")
        self.copy_btn.setEnabled(False)
        self.copy_btn.clicked.connect(self._copy_explanation)
        footer.addWidget(self.copy_btn)

        close_btn = QPushButton("Close")
        close_btn.setObjectName("PrimaryButton")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)

    def _add_section_card(self, title: str, body: str) -> None:
        card = QFrame()
        card.setObjectName("PanelContainer")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(5)

        title_lbl = QLabel(title)
        title_font = QFont(self._bangla_font.family(), 12)
        title_font.setWeight(QFont.Weight.Bold)
        title_lbl.setFont(title_font)

        body_lbl = QLabel(body)
        body_lbl.setFont(self._bangla_font)
        body_lbl.setWordWrap(True)
        body_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        lay.addWidget(title_lbl)
        lay.addWidget(body_lbl)
        self.content_layout.addWidget(card)

    def set_explanation(self, explanation: EasyBanglaExplanation) -> None:
        """Populate popup with structured Easy Bangla explanation."""
        self._explanation = explanation
        self.loading_box.hide()
        self.error_label.hide()

        # Clear any prior items
        while self.content_layout.count():
            item = self.content_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self._add_section_card("সহজ বাংলা অর্থ", explanation.simple_meaning)
        self._add_section_card("সহজ ভাষায় বিস্তারিত ব্যাখ্যা", explanation.detailed_explanation)

        if explanation.example:
            self._add_section_card("ছোট উদাহরণ", explanation.example)

        if explanation.difficult_words:
            lines = [f"• {item.word} — {item.meaning}" for item in explanation.difficult_words]
            self._add_section_card("কঠিন শব্দের সহজ অর্থ", "\n".join(lines))

        self.content_layout.addStretch()
        if explanation.model_used:
            self.model_label.setText(f"Generated with {explanation.model_used}")
        self.copy_btn.setEnabled(True)
        self.scroll_area.show()

    def set_error(self, message: str) -> None:
        """Display an understandable error message."""
        self.loading_box.hide()
        self.scroll_area.hide()
        self.error_label.setText(message)
        self.error_label.show()

    def _copy_explanation(self) -> None:
        if not self._explanation:
            return
        exp = self._explanation
        parts = [
            f"নির্বাচিত অংশ: {exp.selected_text}",
            f"\nসহজ বাংলা অর্থ:\n{exp.simple_meaning}",
            f"\nসহজ ভাষায় বিস্তারিত ব্যাখ্যা:\n{exp.detailed_explanation}",
        ]
        if exp.example:
            parts.append(f"\nছোট উদাহরণ:\n{exp.example}")
        if exp.difficult_words:
            words_txt = "\n".join(f"- {w.word}: {w.meaning}" for w in exp.difficult_words)
            parts.append(f"\nকঠিন শব্দের সহজ অর্থ:\n{words_txt}")
        QApplication.clipboard().setText("\n".join(parts))
        self.copy_btn.setText("Copied!")
