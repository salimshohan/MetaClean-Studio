"""Tests for image validation, corrupted file detection, and path safety."""

from pathlib import Path

from app.utils.validators import ValidationError, validate_image_file, validate_output_path


def test_validate_valid_jpeg(sample_jpeg: Path) -> None:
    res = validate_image_file(sample_jpeg)
    assert res.valid is True
    assert res.detected_format == "JPEG"
    assert res.width == 120
    assert res.height == 80
    assert res.has_transparency is False


def test_validate_valid_png_rgba(sample_png_rgba: Path) -> None:
    res = validate_image_file(sample_png_rgba)
    assert res.valid is True
    assert res.detected_format == "PNG"
    assert res.has_transparency is True


def test_validate_corrupted_file(corrupted_jpeg: Path) -> None:
    res = validate_image_file(corrupted_jpeg)
    assert res.valid is False
    assert res.error_message != ""


def test_validate_unsupported_file(unsupported_file: Path) -> None:
    res = validate_image_file(unsupported_file)
    assert res.valid is False
    assert "Unsupported" in res.error_message


def test_validate_output_path_prevents_overwrite(sample_jpeg: Path) -> None:
    try:
        validate_output_path(sample_jpeg, source_path=sample_jpeg, allow_overwrite_original=False)
        assert False, "Expected ValidationError when overwriting original"
    except ValidationError:
        pass
