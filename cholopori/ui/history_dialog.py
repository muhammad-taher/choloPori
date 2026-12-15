"""Dialog for browsing, restoring, and deleting translation history and saved reading sessions."""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from cholopori.database import DatabaseManager
from cholopori.models import HistoryEntry, ReadingSession
from cholopori.ui.widgets import clamp_window_to_screen


class HistoryAndSessionsDialog(QDialog):
    """Unified dialog for Translation History and Saved Reading Sessions."""

    loadTranslationDocumentRequested = Signal(str, str, str)  # source_text, translated_text, document_json

    def __init__(self, db: DatabaseManager, initial_tab: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Reading History & Saved Sessions")
        clamp_window_to_screen(self, 840, 560, min_w=540, min_h=400)
        self._db = db
        self._history_entries: list[HistoryEntry] = []
        self._sessions: list[ReadingSession] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(10)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_history_tab(), "Translation History")
        self.tabs.addTab(self._build_sessions_tab(), "Saved Reading Sessions")
        self.tabs.setCurrentIndex(max(0, min(initial_tab, 1)))
        root.addWidget(self.tabs, 1)

        footer = QHBoxLayout()
        footer.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.reject)
        footer.addWidget(close_btn)
        root.addLayout(footer)

        self._reload_history()
        self._reload_sessions()

    def _build_history_tab(self) -> QWidget:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setSpacing(8)

        top = QHBoxLayout()
        self.history_search = QLineEdit()
        self.history_search.setPlaceholderText("Filter history by title or content...")
        self.history_search.textChanged.connect(self._filter_history)
        clear_all_btn = QPushButton("Clear All History")
        clear_all_btn.clicked.connect(self._clear_all_history)
        top.addWidget(self.history_search, 1)
        top.addWidget(clear_all_btn)
        lay.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.history_list = QListWidget()
        self.history_list.currentRowChanged.connect(self._preview_history)
        self.history_list.itemDoubleClicked.connect(lambda _: self._open_selected_history())

        preview_box = QWidget()
        p_lay = QVBoxLayout(preview_box)
        p_lay.setContentsMargins(6, 0, 0, 0)
        self.history_meta = QLabel("Select a history item to preview")
        self.history_meta.setObjectName("BrandSubtitle")
        self.history_preview = QTextEdit()
        self.history_preview.setReadOnly(True)
        p_lay.addWidget(self.history_meta)
        p_lay.addWidget(self.history_preview, 1)

        btn_row = QHBoxLayout()
        delete_btn = QPushButton("Delete Selected")
        delete_btn.clicked.connect(self._delete_selected_history)
        open_btn = QPushButton("Open in Reader")
        open_btn.setObjectName("PrimaryButton")
        open_btn.clicked.connect(self._open_selected_history)
        btn_row.addWidget(delete_btn)
        btn_row.addStretch()
        btn_row.addWidget(open_btn)
        p_lay.addLayout(btn_row)

        splitter.addWidget(self.history_list)
        splitter.addWidget(preview_box)
        splitter.setSizes([300, 480])
        lay.addWidget(splitter, 1)
        return tab

    def _build_sessions_tab(self) -> QWidget:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setSpacing(8)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.session_list = QListWidget()
        self.session_list.currentRowChanged.connect(self._preview_session)
        self.session_list.itemDoubleClicked.connect(lambda _: self._open_selected_session())

        preview_box = QWidget()
        p_lay = QVBoxLayout(preview_box)
        p_lay.setContentsMargins(6, 0, 0, 0)
        self.session_meta = QLabel("Select a saved reading session")
        self.session_meta.setObjectName("BrandSubtitle")
        self.session_preview = QTextEdit()
        self.session_preview.setReadOnly(True)
        p_lay.addWidget(self.session_meta)
        p_lay.addWidget(self.session_preview, 1)

        btn_row = QHBoxLayout()
        del_btn = QPushButton("Delete Session")
        del_btn.clicked.connect(self._delete_selected_session)
        open_btn = QPushButton("Reopen Session")
        open_btn.setObjectName("PrimaryButton")
        open_btn.clicked.connect(self._open_selected_session)
        btn_row.addWidget(del_btn)
        btn_row.addStretch()
        btn_row.addWidget(open_btn)
        p_lay.addLayout(btn_row)

        splitter.addWidget(self.session_list)
        splitter.addWidget(preview_box)
        splitter.setSizes([300, 480])
        lay.addWidget(splitter, 1)
        return tab

    def _reload_history(self) -> None:
        self._history_entries = self._db.list_history(limit=200)
        self._filter_history(self.history_search.text())

    def _filter_history(self, query: str) -> None:
        q = query.strip().lower()
        self.history_list.clear()
        for entry in self._history_entries:
            if q and q not in entry.title.lower() and q not in entry.source_text.lower() and q not in entry.translated_text.lower():
                continue
            item = QListWidgetItem(f"{entry.title}\n{entry.created_at[:19].replace('T', ' ')}")
            item.setData(Qt.ItemDataRole.UserRole, entry.entry_id)
            self.history_list.addItem(item)
        if self.history_list.count() > 0:
            self.history_list.setCurrentRow(0)
        else:
            self.history_preview.clear()
            self.history_meta.setText("No matching translation history found.")

    def _selected_history_entry(self) -> HistoryEntry | None:
        item = self.history_list.currentItem()
        if not item:
            return None
        eid = int(item.data(Qt.ItemDataRole.UserRole))
        return next((e for e in self._history_entries if e.entry_id == eid), None)

    def _preview_history(self, row: int) -> None:
        entry = self._selected_history_entry()
        if not entry:
            return
        model = entry.model_used or "Gemini"
        self.history_meta.setText(f"{entry.title} • {model} • {entry.created_at[:19].replace('T', ' ')}")
        self.history_preview.setPlainText(f"{entry.source_text}\n\n---\n\n{entry.translated_text}")

    def _open_selected_history(self) -> None:
        entry = self._selected_history_entry()
        if not entry:
            return
        self.loadTranslationDocumentRequested.emit(
            entry.source_text, entry.translated_text, entry.document_json
        )
        self.accept()

    def _delete_selected_history(self) -> None:
        entry = self._selected_history_entry()
        if not entry:
            return
        self._db.delete_history(entry.entry_id)
        self._reload_history()

    def _clear_all_history(self) -> None:
        if not self._history_entries:
            return
        ans = QMessageBox.question(
            self, "Clear History", "Delete all saved translation history?"
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._db.clear_history()
            self._reload_history()

    def _reload_sessions(self) -> None:
        self._sessions = self._db.list_sessions()
        self.session_list.clear()
        for sess in self._sessions:
            item = QListWidgetItem(f"{sess.name}\nUpdated {sess.updated_at[:19].replace('T', ' ')}")
            item.setData(Qt.ItemDataRole.UserRole, sess.session_id)
            self.session_list.addItem(item)
        if self.session_list.count() > 0:
            self.session_list.setCurrentRow(0)
        else:
            self.session_preview.clear()
            self.session_meta.setText("No saved reading sessions yet.")

    def _selected_session(self) -> ReadingSession | None:
        item = self.session_list.currentItem()
        if not item:
            return None
        sid = int(item.data(Qt.ItemDataRole.UserRole))
        return next((s for s in self._sessions if s.session_id == sid), None)

    def _preview_session(self, row: int) -> None:
        sess = self._selected_session()
        if not sess:
            return
        self.session_meta.setText(f"{sess.name} • Updated {sess.updated_at[:19].replace('T', ' ')}")
        self.session_preview.setPlainText(f"{sess.source_text}\n\n---\n\n{sess.translated_text}")

    def _open_selected_session(self) -> None:
        sess = self._selected_session()
        if not sess:
            return
        self.loadTranslationDocumentRequested.emit(
            sess.source_text, sess.translated_text, sess.document_json
        )
        self.accept()

    def _delete_selected_session(self) -> None:
        sess = self._selected_session()
        if not sess:
            return
        self._db.delete_session(sess.session_id)
        self._reload_sessions()


class HistoryBoxPopup(QFrame):
    """
    Compact dropdown History Box showing the past 20 translations.
    Clicking any entry immediately loads it into the reader.
    """

    entrySelected = Signal(str, str, str)  # source_text, translated_text, document_json
    manageRequested = Signal()

    def __init__(self, db: DatabaseManager, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("PanelContainer")
        self.setFixedWidth(360)
        self.setMaximumHeight(440)
        self._db = db
        self._entries: list[HistoryEntry] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        header_lbl = QLabel("RECENT HISTORY (LAST 20)")
        header_lbl.setObjectName("PanelHeaderLabel")
        self.count_lbl = QLabel("0 items")
        self.count_lbl.setObjectName("BrandSubtitle")
        header_row.addWidget(header_lbl)
        header_row.addStretch()
        header_row.addWidget(self.count_lbl)
        layout.addLayout(header_row)

        self.list_widget = QListWidget()
        self.list_widget.setAlternatingRowColors(False)
        self.list_widget.setWordWrap(True)
        self.list_widget.setSpacing(2)
        self.list_widget.setMinimumHeight(220)
        self.list_widget.setMaximumHeight(330)
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self.list_widget, 1)

        footer = QHBoxLayout()
        hint_lbl = QLabel("Click any item to load")
        hint_lbl.setObjectName("BrandSubtitle")
        self.manage_btn = QPushButton("Manage All...")
        self.manage_btn.clicked.connect(self._on_manage_clicked)
        footer.addWidget(hint_lbl)
        footer.addStretch()
        footer.addWidget(self.manage_btn)
        layout.addLayout(footer)

    def refresh_entries(self, limit: int = 20) -> list[HistoryEntry]:
        """Reload up to the past `limit` translation entries from SQLite."""
        self._entries = self._db.list_history(limit=limit)
        self.list_widget.clear()
        self.count_lbl.setText(f"{len(self._entries)} / {limit}")

        if not self._entries:
            empty_item = QListWidgetItem("No translation history yet.\nTranslate an article to see it here.")
            empty_item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list_widget.addItem(empty_item)
            return self._entries

        for idx, entry in enumerate(self._entries, start=1):
            ts = entry.created_at[:16].replace("T", " ")
            model = entry.model_used or "AI"
            short_model = model.split("/")[-1]
            item = QListWidgetItem(f"{idx}. {entry.title}\n    {ts} • {short_model}")
            item.setData(Qt.ItemDataRole.UserRole, entry.entry_id)
            self.list_widget.addItem(item)
        return self._entries

    def show_below(self, anchor: QWidget) -> None:
        """Refresh entries and open the History Box anchored below `anchor`."""
        self.refresh_entries(limit=20)
        self.adjustSize()
        global_pos = anchor.mapToGlobal(QPoint(0, anchor.height() + 4))
        # Keep popup inside screen right edge if needed
        screen = anchor.screen()
        if screen is not None:
            avail = screen.availableGeometry()
            if global_pos.x() + self.width() > avail.right() - 8:
                global_pos.setX(max(avail.left() + 8, avail.right() - self.width() - 8))
        self.move(global_pos)
        self.show()
        self.raise_()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        entry_id = item.data(Qt.ItemDataRole.UserRole)
        if entry_id is None:
            return
        entry = next((e for e in self._entries if e.entry_id == int(entry_id)), None)
        if entry is None:
            return
        self.hide()
        self.entrySelected.emit(entry.source_text, entry.translated_text, entry.document_json)

    def _on_manage_clicked(self) -> None:
        self.hide()
        self.manageRequested.emit()
