"""Tests for frozen bundle resource helpers, icon generation, and packaging hooks."""

import importlib.util
import sys
from pathlib import Path

import pytest

from cholopori.config import get_bundle_root, get_bundled_helper_path, get_resource_path
from cholopori.ocr_service import _WINDOWS_OCR_PS_SCRIPT, OCRService
from cholopori.voice_service import (
    _WINDOWS_VOICE_PS_SCRIPT,
    VoiceRecognitionService,
    _build_windows_voice_command,
)


def _load_generate_icon_module():
    script_path = Path(__file__).resolve().parent.parent / "packaging" / "generate_icon.py"
    spec = importlib.util.spec_from_file_location("cholopori_generate_icon", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_resource_paths_in_dev_and_frozen(tmp_path, monkeypatch):
    # Dev mode resolves relative to repo root
    assert get_bundle_root() == Path(__file__).resolve().parent.parent
    assert get_resource_path("assets", "sample_article.txt").is_file()

    # Frozen PyInstaller _MEIPASS mode resolves from temp bundle dir
    fake_bundle = tmp_path / "meipass"
    (fake_bundle / "assets").mkdir(parents=True)
    (fake_bundle / "helpers").mkdir(parents=True)
    helper = fake_bundle / "helpers" / "cholopori_vision_ocr"
    helper.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    helper.chmod(0o755)

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(fake_bundle), raising=False)

    assert get_bundle_root() == fake_bundle
    assert get_resource_path("assets") == fake_bundle / "assets"
    assert get_bundled_helper_path("cholopori_vision_ocr") == helper
    assert get_bundled_helper_path("nonexistent_helper") is None


def test_generate_icons_outputs_valid_png_ico_and_icns(tmp_path):
    generate_icons = _load_generate_icon_module().generate_icons
    outputs = generate_icons(tmp_path)
    png_bytes = outputs["png"].read_bytes()
    ico_bytes = outputs["ico"].read_bytes()

    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    assert ico_bytes[:4] == b"\x00\x00\x01\x00"
    if sys.platform == "darwin":
        assert "icns" in outputs
        assert outputs["icns"].read_bytes()[:4] == b"icns"


def test_windows_ocr_and_voice_scripts_defined():
    assert "Windows.Media.Ocr.OcrEngine" in _WINDOWS_OCR_PS_SCRIPT
    assert "System.Speech" in _WINDOWS_VOICE_PS_SCRIPT
    assert "Register-ObjectEvent" in _WINDOWS_VOICE_PS_SCRIPT


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS helper export requires macOS")
def test_export_macos_helper_binaries(tmp_path):
    ocr_out = OCRService(cache_dir=tmp_path / "ocr_cache").export_vision_helper_binary(
        tmp_path / "bundle_helpers" / "cholopori_vision_ocr"
    )
    voice_out = VoiceRecognitionService(
        cache_dir=tmp_path / "voice_cache"
    ).export_voice_helper_binary(
        tmp_path / "bundle_helpers" / "cholopori_voice_listener"
    )
    assert ocr_out.is_file()
    assert voice_out.is_file()


def test_windows_voice_command_includes_hints(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: r"C:\Windows\System32\powershell.exe" if name == "powershell" else None)
    script = tmp_path / "voice.ps1"
    hints = tmp_path / "hints.txt"
    cmd = _build_windows_voice_command(script, hints)
    assert "-File" in cmd and str(script) in cmd
    assert "-HintsFile" in cmd and str(hints) in cmd
