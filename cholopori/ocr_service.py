"""Offline Image OCR service for CholoPori (Apple Vision on macOS + Tesseract CLI fallback)."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable

from cholopori.config import get_app_data_dir, get_bundled_helper_path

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

_WINDOWS_OCR_PS_SCRIPT = r"""
param(
    [Parameter(Mandatory = $true)]
    [string]$ImagePath
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = "Stop"

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await-WinRT($WinRtTask, $ResultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

$file = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
$stream = Await-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
try {
    $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new("en-US"))
    if (-not $engine) {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    }
    if (-not $engine) {
        throw "Windows OCR engine is unavailable on this system."
    }
    $result = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    foreach ($line in $result.Lines) {
        Write-Output $line.Text
    }
} finally {
    if ($stream) { $stream.Dispose() }
}
"""


def _subprocess_window_kwargs() -> dict[str, int]:
    """Hide transient console windows when spawning helper subprocesses on Windows."""
    if sys.platform.startswith("win") and hasattr(subprocess, "CREATE_NO_WINDOW"):
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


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

    Uses Apple's native Vision framework (`VNRecognizeTextRequest`) on macOS,
    RapidOCR / Windows WinRT OCR on Windows, and falls back to Tesseract CLI.
    """

    def __init__(
        self,
        ocr_runner: Callable[[Path], str] | None = None,
        cache_dir: Path | None = None,
    ) -> None:
        self._ocr_runner = ocr_runner
        self._cache_dir = cache_dir or (get_app_data_dir() / "ocr_bin")
        self._compile_lock = threading.Lock()
        self._rapidocr_engine: Any | None = None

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
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        ):
            if Path(candidate).exists():
                return candidate
        return None

    def _ensure_vision_binary(self) -> Path:
        """Return pre-bundled macOS Vision OCR helper or compile it once via `swiftc`."""
        bundled = get_bundled_helper_path("cholopori_vision_ocr")
        if bundled is not None:
            return bundled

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

    def export_vision_helper_binary(self, output_path: Path) -> Path:
        """Compile (if needed) and copy the macOS Vision helper to `output_path` for bundling."""
        binary = self._ensure_vision_binary()
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        if binary.resolve() != out.resolve():
            shutil.copy2(binary, out)
        out.chmod(0o755)
        return out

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

    def _run_rapidocr(self, image_path: Path) -> str:
        if self._rapidocr_engine is None:
            rapid_cls = None
            try:
                from rapidocr import RapidOCR as rapid_cls
            except ImportError:
                try:
                    from rapidocr_onnxruntime import RapidOCR as rapid_cls
                except ImportError as exc:
                    raise OCRError("RapidOCR is not installed.") from exc
            self._rapidocr_engine = rapid_cls()

        raw_out = self._rapidocr_engine(str(image_path))
        if raw_out is None:
            return ""

        items: list[tuple[Any, str]] = []
        if hasattr(raw_out, "boxes") and hasattr(raw_out, "txts"):
            out_boxes = getattr(raw_out, "boxes", None)
            out_txts = getattr(raw_out, "txts", None)
            if out_boxes is not None and out_txts is not None:
                for pts, txt in zip(out_boxes, out_txts):
                    items.append((pts, str(txt)))
        else:
            result = raw_out[0] if isinstance(raw_out, tuple) else raw_out
            if result:
                for item in result:
                    if item and len(item) >= 2:
                        items.append((item[0], str(item[1])))

        if not items:
            return ""

        boxes: list[tuple[float, float, float, str]] = []
        for pts, raw_text in items:
            text = raw_text.strip()
            if not text or pts is None or len(pts) == 0:
                continue
            ys = [float(p[1]) for p in pts]
            xs = [float(p[0]) for p in pts]
            mid_y = (min(ys) + max(ys)) / 2.0
            min_x = min(xs)
            height = max(max(ys) - min(ys), 8.0)
            boxes.append((mid_y, min_x, height, text))

        if not boxes:
            return ""

        boxes.sort(key=lambda b: (b[0], b[1]))
        avg_h = sum(b[2] for b in boxes) / len(boxes)
        row_tol = max(avg_h * 0.55, 6.0)
        para_gap = max(avg_h * 1.55, 16.0)

        rows: list[list[tuple[float, float, float, str]]] = []
        row_ys: list[float] = []
        for b in boxes:
            if row_ys and abs(b[0] - row_ys[-1]) <= row_tol:
                rows[-1].append(b)
                n = len(rows[-1])
                row_ys[-1] = ((row_ys[-1] * (n - 1)) + b[0]) / n
            else:
                rows.append([b])
                row_ys.append(b[0])

        lines: list[str] = []
        for idx, row in enumerate(rows):
            row.sort(key=lambda b: b[1])
            line_text = " ".join(b[3] for b in row)
            if idx > 0 and (row_ys[idx] - row_ys[idx - 1]) > para_gap:
                lines.append("")
            lines.append(line_text)
        return "\n".join(lines)

    def _run_windows_native_ocr(self, image_path: Path) -> str:
        ps = shutil.which("powershell") or shutil.which("pwsh")
        if not ps:
            raise OCRError("PowerShell is unavailable for Windows native OCR.")

        fd, raw_script = tempfile.mkstemp(prefix="cholopori_win_ocr_", suffix=".ps1")
        os.close(fd)
        script_path = Path(raw_script)
        try:
            script_path.write_text(_WINDOWS_OCR_PS_SCRIPT, encoding="utf-8")
            proc = subprocess.run(
                [
                    ps,
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script_path),
                    "-ImagePath",
                    str(image_path.resolve()),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                **_subprocess_window_kwargs(),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise OCRError(f"Windows OCR failed: {exc}") from exc
        finally:
            try:
                script_path.unlink(missing_ok=True)
            except OSError:
                pass

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()[:240]
            raise OCRError(f"Windows OCR failed: {detail or f'exit {proc.returncode}'}")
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
                **_subprocess_window_kwargs(),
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
        elif sys.platform == "darwin":
            if get_bundled_helper_path("cholopori_vision_ocr") is not None or self._find_swiftc():
                try:
                    raw_text = self._run_vision_ocr(resolved)
                except OCRError as vision_err:
                    raw_text = self._run_fallback_ocr(resolved, primary_error=vision_err)
            else:
                raw_text = self._run_fallback_ocr(resolved)
        elif sys.platform.startswith("win"):
            try:
                raw_text = self._run_rapidocr(resolved)
            except OCRError:
                try:
                    raw_text = self._run_windows_native_ocr(resolved)
                except OCRError as win_err:
                    raw_text = self._run_fallback_ocr(resolved, primary_error=win_err)
        else:
            raw_text = self._run_fallback_ocr(resolved)

        cleaned = _clean_ocr_text(raw_text)
        if not cleaned:
            raise OCRError("No readable English text was found in the selected image.")
        return cleaned

    def _run_fallback_ocr(self, resolved: Path, primary_error: OCRError | None = None) -> str:
        try:
            return self._run_rapidocr(resolved)
        except OCRError:
            pass
        if self._find_tesseract():
            return self._run_tesseract_ocr(resolved)
        if primary_error is not None:
            raise primary_error
        return self._run_tesseract_ocr(resolved)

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
