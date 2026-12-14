"""Entry point for CholoPori — Cross-Platform English Reading & Bangla Companion."""

from __future__ import annotations

import ctypes
import logging
import multiprocessing
import sys
from pathlib import Path

from dotenv import load_dotenv
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from cholopori.config import APP_NAME, ORG_NAME, get_resource_path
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


def _set_windows_app_id() -> None:
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "CholoPori.ReadingCompanion"
            )
        except Exception:
            pass


def main() -> int:
    multiprocessing.freeze_support()
    _set_windows_app_id()

    env_candidates = [get_resource_path(".env")]
    if getattr(sys, "frozen", False):
        env_candidates.append(Path(sys.executable).resolve().parent / ".env")
    for env_path in env_candidates:
        if env_path.is_file():
            load_dotenv(env_path)
            break

    configure_logging()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(ORG_NAME)
    app.setStyle("Fusion")

    for icon_name in ("cholopori.png", "cholopori.ico"):
        icon_path = get_resource_path("assets", icon_name)
        if icon_path.is_file():
            app.setWindowIcon(QIcon(str(icon_path)))
            break

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
