"""Tests for AI metadata inspector separation and disclaimers."""

from pathlib import Path

from app.engine.ai_inspector import inspect_ai_metadata


def test_ai_inspector_finds_signals_and_separates_categories(sample_jpeg: Path) -> None:
    report = inspect_ai_metadata(sample_jpeg)
    found_names = " ".join(item.signal_name.lower() for item in report.found_signals)
    assert "digitalsourcetype" in found_names
    assert len(report.not_found_signals) >= 1
    assert len(report.unknown_or_unsupported) >= 1
    assert "cannot reliably determine" in report.disclaimer.lower()


def test_ai_inspector_png_prompt_detection(sample_png_rgba: Path) -> None:
    report = inspect_ai_metadata(sample_png_rgba)
    found_names = " ".join(item.signal_name.lower() for item in report.found_signals)
    assert "parameters" in found_names or "comfyui" in " ".join(
        item.value.lower() for item in report.found_signals
    )
