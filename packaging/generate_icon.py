"""Generate cross-platform CholoPori app icons (.png, .ico, and .icns on macOS)."""

from __future__ import annotations

import argparse
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)


def _render_icon_image(size: int) -> QImage:
    """Render a crisp editorial badge icon at `size` x `size` pixels."""
    img = QImage(size, size, QImage.Format.Format_RGBA8888)
    img.fill(Qt.GlobalColor.transparent)

    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    margin = size * 0.06
    rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    radius = size * 0.22

    # Deep editorial navy-slate gradient background
    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0.0, QColor("#18283E"))
    grad.setColorAt(1.0, QColor("#0E1726"))

    bg_path = QPainterPath()
    bg_path.addRoundedRect(rect, radius, radius)
    painter.fillPath(bg_path, grad)

    # Subtle warm gold inner border
    border_pen = QPen(QColor(218, 178, 102, 170))
    border_pen.setWidthF(max(1.0, size * 0.025))
    painter.setPen(border_pen)
    painter.drawRoundedRect(
        rect.adjusted(size * 0.02, size * 0.02, -size * 0.02, -size * 0.02),
        radius * 0.92,
        radius * 0.92,
    )

    # Open book spine / bookmark gold accent bar near top
    accent_w = size * 0.42
    accent_h = max(2.0, size * 0.045)
    accent_rect = QRectF(
        (size - accent_w) / 2.0,
        size * 0.21,
        accent_w,
        accent_h,
    )
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#D9B263"))
    painter.drawRoundedRect(accent_rect, accent_h / 2.0, accent_h / 2.0)

    # Bold editorial "CP" serif monogram
    font = QFont("Georgia")
    font.setBold(True)
    font.setPixelSize(max(8, int(size * 0.37)))
    painter.setFont(font)
    painter.setPen(QColor("#F7F3EA"))
    text_rect = QRectF(0, size * 0.26, size, size * 0.56)
    painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, "CP")

    painter.end()
    return img


def _build_png_ico(png_entries: list[tuple[int, bytes]]) -> bytes:
    """Pack multiple PNG images into a standard Windows multi-resolution .ico file."""
    count = len(png_entries)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    dir_entries: list[bytes] = []
    blobs: list[bytes] = []

    for size, png_bytes in png_entries:
        dim = 0 if size >= 256 else size
        entry = struct.pack(
            "<BBBBHHII",
            dim,
            dim,
            0,
            0,
            1,
            32,
            len(png_bytes),
            offset,
        )
        dir_entries.append(entry)
        blobs.append(png_bytes)
        offset += len(png_bytes)

    return header + b"".join(dir_entries) + b"".join(blobs)


def generate_icons(out_dir: Path) -> dict[str, Path]:
    """Generate `cholopori.png`, `cholopori.ico`, and (on macOS) `cholopori.icns`."""
    app = QGuiApplication.instance()
    if app is None:
        app = QGuiApplication([])

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    outputs: dict[str, Path] = {}

    png_512 = out_dir / "cholopori.png"
    _render_icon_image(512).save(str(png_512), "PNG")
    outputs["png"] = png_512

    ico_sizes = [16, 32, 48, 64, 128, 256]
    ico_entries: list[tuple[int, bytes]] = []
    tmp_dir = out_dir / "_tmp_icon_frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        for sz in ico_sizes:
            frame = tmp_dir / f"icon_{sz}.png"
            _render_icon_image(sz).save(str(frame), "PNG")
            ico_entries.append((sz, frame.read_bytes()))

        ico_path = out_dir / "cholopori.ico"
        ico_path.write_bytes(_build_png_ico(ico_entries))
        outputs["ico"] = ico_path
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    iconutil = shutil.which("iconutil")
    if sys.platform == "darwin" and iconutil:
        iconset_dir = out_dir / "cholopori.iconset"
        shutil.rmtree(iconset_dir, ignore_errors=True)
        iconset_dir.mkdir(parents=True, exist_ok=True)
        try:
            for base_sz in (16, 32, 128, 256, 512):
                _render_icon_image(base_sz).save(
                    str(iconset_dir / f"icon_{base_sz}x{base_sz}.png"), "PNG"
                )
                _render_icon_image(base_sz * 2).save(
                    str(iconset_dir / f"icon_{base_sz}x{base_sz}@2x.png"), "PNG"
                )
            icns_path = out_dir / "cholopori.icns"
            proc = subprocess.run(
                [iconutil, "-c", "icns", str(iconset_dir), "-o", str(icns_path)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode == 0 and icns_path.is_file():
                outputs["icns"] = icns_path
        finally:
            shutil.rmtree(iconset_dir, ignore_errors=True)

    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate CholoPori app icons.")
    parser.add_argument("--out", default="assets", help="Output directory for icons.")
    args = parser.parse_args()
    outputs = generate_icons(Path(args.out))
    for kind, path in outputs.items():
        print(f"Generated {kind}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
