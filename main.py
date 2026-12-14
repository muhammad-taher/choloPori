"""Entry point for CholoPori — Cross-Platform English Reading & Bangla Companion."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from dotenv import load_dotenv
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from cholopori.config import APP_NAME, ORG_NAME
from cholopori.ui.main_window import MainWindow


def configure_logging() -> None:
    """Configure minimal safe application logging (never logs API keys)."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    # Silence noisy third-party HTTP/SDK debug logs that could expose headers
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def main() -> int:
    load_dotenv(Path(__file__).resolve().parent / ".env")
    configure_logging()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setStyle("Fusion")

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
