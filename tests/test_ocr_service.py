"""Tests for offline Image OCR service (Apple Vision / Tesseract / multi-page & validation)."""

from pathlib import Path

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter

from cholopori.ocr_service import OCRError, OCRService


def _render_text_image(path: Path, text: str) -> None:
    img = QImage(900, 200, QImage.Format.Format_RGB32)
    img.fill(QColor("white"))
    painter = QPainter(img)
    painter.setPen(QColor("black"))
    painter.setFont(QFont("Georgia", 28))
    painter.drawText(
        QRect(24, 24, 852, 152),
        Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
        text,
    )
    painter.end()
    assert img.save(str(path))


def test_real_ocr_extracts_english_text_from_image(qtbot, tmp_path):
    img_path = tmp_path / "sample_ocr.png"
    _render_text_image(img_path, "Every morning readers open the newspaper.")

    svc = OCRService(cache_dir=tmp_path / "ocr_bin")
    extracted = svc.extract_text(img_path)
    normalized = " ".join(extracted.lower().split())
    assert "morning" in normalized
    assert "newspaper" in normalized


def test_multi_image_ocr_and_error_validation(tmp_path):
    img1 = tmp_path / "page1.png"
    img2 = tmp_path / "page2.jpg"
    img1.write_bytes(b"fake")
    img2.write_bytes(b"fake")

    seen: list[str] = []

    def fake_runner(p: Path) -> str:
        seen.append(p.name)
        return "First page text." if p.name == "page1.png" else "Second page text."

    svc = OCRService(ocr_runner=fake_runner)
    combined = svc.extract_text_from_images([img1, img2])
    assert seen == ["page1.png", "page2.jpg"]
    assert combined == "First page text.\n\nSecond page text."

    with pytest.raises(OCRError, match="not found"):
        svc.extract_text(tmp_path / "missing.png")

    bad_ext = tmp_path / "notes.pdf"
    bad_ext.write_bytes(b"%PDF")
    with pytest.raises(OCRError, match="Unsupported image format"):
        svc.extract_text(bad_ext)


def test_rapidocr_supports_modern_and_legacy_outputs(tmp_path):
    img = tmp_path / "doc.png"
    img.write_bytes(b"fake")

    class _ModernOut:
        boxes = [
            [[10, 10], [80, 10], [80, 30], [10, 30]],
            [[90, 12], [170, 12], [170, 32], [90, 32]],
        ]
        txts = ["Morning", "readers"]

    svc = OCRService()
    svc._rapidocr_engine = lambda _p: _ModernOut()
    assert svc._run_rapidocr(img) == "Morning readers"

    svc._rapidocr_engine = lambda _p: (
        [
            [[[10, 10], [80, 10], [80, 30], [10, 30]], "Hello", 0.99],
            [[[10, 60], [80, 60], [80, 80], [10, 80]], "world", 0.98],
        ],
        [0.1],
    )
    assert svc._run_rapidocr(img) == "Hello\n\nworld"
