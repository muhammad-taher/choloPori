"""Offline Image OCR service for CholoPori (Apple Vision on macOS + Tesseract CLI fallback)."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable

from cholopori.config import get_app_data_dir

SUPPORTED_IMAGE_EXTENSIONS: set[str] = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".heic",
    ".heif",
    ".bmp",
    ".tif",
    ".tiff",
    ".gif",
}

_VISION_SWIFT_SOURCE = r"""
import AppKit
import Foundation
import Vision

guard CommandLine.arguments.count >= 2 else {
    fputs("Usage: cholopori_vision_ocr <image_path>\n", stderr)
    exit(2)
}

let imagePath = CommandLine.arguments[1]
let imageURL = URL(fileURLWithPath: imagePath)

guard let nsImage = NSImage(contentsOf: imageURL),
      let cgImage = nsImage.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    fputs("Could not decode image file.\n", stderr)
    exit(3)
}

let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["en-US"]
request.usesLanguageCorrection = true

let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
do {
    try handler.perform([request])
} catch {
    fputs("Vision OCR failed: \(error.localizedDescription)\n", stderr)
    exit(4)
}

struct TextBox {
    let text: String
    let midY: CGFloat
    let minX: CGFloat
    let height: CGFloat
}

var boxes: [TextBox] = []
for obs in request.results ?? [] {
    guard let top = obs.topCandidates(1).first else { continue }
    let trimmed = top.string.trimmingCharacters(in: .whitespacesAndNewlines)
    if trimmed.isEmpty { continue }
    let bb = obs.boundingBox
    boxes.append(TextBox(text: trimmed, midY: bb.midY, minX: bb.minX, height: max(bb.height, 0.005)))
}

if boxes.isEmpty {
    exit(0)
}

boxes.sort {
    if abs($0.midY - $1.midY) > 0.0001 {
        return $0.midY > $1.midY
    }
    return $0.minX < $1.minX
}

let avgHeight = boxes.map { $0.height }.reduce(0, +) / CGFloat(boxes.count)
let rowTolerance = max(avgHeight * 0.55, 0.006)
let paraGapThreshold = max(avgHeight * 1.55, 0.015)

var rows: [[TextBox]] = []
var rowMidYs: [CGFloat] = []

for box in boxes {
    if let lastMidY = rowMidYs.last, abs(box.midY - lastMidY) <= rowTolerance {
        rows[rows.count - 1].append(box)
        let count = CGFloat(rows[rows.count - 1].count)
        rowMidYs[rowMidYs.count - 1] = ((lastMidY * (count - 1.0)) + box.midY) / count
    } else {
        rows.append([box])
        rowMidYs.append(box.midY)
    }
}

var outputLines: [String] = []
for idx in 0..<rows.count {
    let sortedRow = rows[idx].sorted { $0.minX < $1.minX }
    let lineText = sortedRow.map { $0.text }.joined(separator: " ")
    if idx > 0 {
        let verticalGap = rowMidYs[idx - 1] - rowMidYs[idx]
        if verticalGap > paraGapThreshold {
            outputLines.append("")
        }
    }
    outputLines.append(lineText)
}

print(outputLines.joined(separator: "\n"))
"""


class OCRError(Exception):
    """User-friendly error raised when image text extraction fails."""


def _clean_ocr_text(raw_text: str) -> str:
    """Normalize line endings, trim trailing spaces, and collapse excess blank lines."""
    lines = [line.rstrip() for line in raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    joined = "\n".join(lines).strip()
    return re.sub(r"\n{3,}", "\n\n", joined)


class OCRService:
    """
    Extracts English text from uploaded or dropped images.

    Uses Apple's native Vision framework (`VNRecognizeTextRequest`) on macOS for
    high-accuracy recognition and falls back to the Tesseract CLI across platforms.
    """

    def __init__(
        self,
        ocr_runner: Callable[[Path], str] | None = None,
        cache_dir: Path | None = None,
    ) -> None:
        self._ocr_runner = ocr_runner
        self._cache_dir = cache_dir or (get_app_data_dir() / "ocr_bin")
        self._compile_lock = threading.Lock()

    def _find_swiftc(self) -> str | None:
        if sys.platform != "darwin":
            return None
        return shutil.which("swiftc") or ("/usr/bin/swiftc" if Path("/usr/bin/swiftc").exists() else None)

    def _find_tesseract(self) -> str | None:
        found = shutil.which("tesseract")
        if found:
            return found
        for candidate in (
            "/opt/homebrew/bin/tesseract",
            "/usr/local/bin/tesseract",
            "/usr/bin/tesseract",
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        ):
            if Path(candidate).exists():
                return candidate
        return None

    def _ensure_vision_binary(self) -> Path:
        """Compile the native macOS Vision OCR helper binary once and reuse it."""
        swiftc = self._find_swiftc()
        if not swiftc:
            raise OCRError("Swift compiler is unavailable for Apple Vision OCR.")

        source_hash = hashlib.sha256(_VISION_SWIFT_SOURCE.encode("utf-8")).hexdigest()[:12]
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        binary_path = self._cache_dir / f"cholopori_vision_ocr_{source_hash}"

        with self._compile_lock:
            if binary_path.exists() and os.access(binary_path, os.X_OK):
                return binary_path

            swift_file = self._cache_dir / f"cholopori_vision_ocr_{source_hash}.swift"
            swift_file.write_text(_VISION_SWIFT_SOURCE, encoding="utf-8")
            tmp_bin = self._cache_dir / f"cholopori_vision_ocr_{source_hash}.tmp"

            try:
                proc = subprocess.run(
                    [
                        swiftc,
                        "-O",
                        "-framework",
                        "Vision",
                        "-framework",
                        "AppKit",
                        "-framework",
                        "Foundation",
                        str(swift_file),
                        "-o",
                        str(tmp_bin),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=90,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise OCRError(f"Failed to prepare macOS Vision OCR: {exc}") from exc

            if proc.returncode != 0 or not tmp_bin.exists():
                detail = (proc.stderr or proc.stdout or "").strip()[:240]
                raise OCRError(f"Could not compile macOS Vision OCR helper: {detail}")

            tmp_bin.replace(binary_path)
            return binary_path

    def _run_vision_ocr(self, image_path: Path) -> str:
        binary = self._ensure_vision_binary()
        try:
            proc = subprocess.run(
                [str(binary), str(image_path)],
                capture_output=True,
                text=True,
                timeout=60,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise OCRError(f"Apple Vision OCR execution error: {exc}") from exc

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[:240]
            raise OCRError(f"Apple Vision OCR failed: {detail or f'exit {proc.returncode}'}")
        return proc.stdout

    def _run_tesseract_ocr(self, image_path: Path) -> str:
        tesseract_bin = self._find_tesseract()
        if not tesseract_bin:
            raise OCRError(
                "No OCR engine found. On Windows/Linux, please install Tesseract OCR "
                "and make sure 'tesseract' is available on PATH."
            )

        resolved = image_path.resolve()
        try:
            proc = subprocess.run(
                [tesseract_bin, str(resolved), "stdout", "-l", "eng", "--psm", "3"],
                capture_output=True,
                text=True,
                timeout=60,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise OCRError(f"Tesseract OCR failed: {exc}") from exc

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[:240]
            raise OCRError(f"Tesseract OCR failed: {detail or f'exit {proc.returncode}'}")
        return proc.stdout

    def extract_text(self, image_path: str | Path) -> str:
        """Validate `image_path` and extract readable English text via OCR."""
        path = Path(image_path)
        if not path.exists() or not path.is_file():
            raise OCRError(f"Image file not found: {path}")

        ext = path.suffix.lower()
        if ext not in SUPPORTED_IMAGE_EXTENSIONS:
            raise OCRError(
                f"Unsupported image format '{ext or '(none)'}'. "
                "Supported formats: PNG, JPG, JPEG, WebP, HEIC, BMP, TIFF, GIF."
            )

        resolved = path.resolve()
        if self._ocr_runner is not None:
            raw_text = self._ocr_runner(resolved)
        elif sys.platform == "darwin" and self._find_swiftc():
            try:
                raw_text = self._run_vision_ocr(resolved)
            except OCRError as vision_err:
                if self._find_tesseract():
                    raw_text = self._run_tesseract_ocr(resolved)
                else:
                    raise vision_err
        else:
            raw_text = self._run_tesseract_ocr(resolved)

        cleaned = _clean_ocr_text(raw_text)
        if not cleaned:
            raise OCRError("No readable English text was found in the selected image.")
        return cleaned

    def extract_text_from_images(self, image_paths: list[str | Path]) -> str:
        """Extract and join English text from one or more image files in order."""
        if not image_paths:
            raise OCRError("No image files were provided.")
        pages: list[str] = []
        for path in image_paths:
            text = self.extract_text(path)
            if text:
                pages.append(text)
        combined = "\n\n".join(pages).strip()
        if not combined:
            raise OCRError("No readable English text was found in the selected images.")
        return combined
