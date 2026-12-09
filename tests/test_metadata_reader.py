"""Tests for JPEG, PNG, and WebP metadata inspection."""

from pathlib import Path

from app.engine.metadata_reader import read_image_metadata


def test_read_jpeg_metadata_exif_gps_xmp_thumbnail(sample_jpeg: Path) -> None:
    report = read_image_metadata(sample_jpeg, use_exiftool=False)
    assert report.error_message == ""
    assert report.image_format == "JPEG"
    assert report.width == 120 and report.height == 80
    assert report.camera_make == "MetaCam"
    assert report.camera_model == "MC-100 Pro"
    assert report.editing_software == "MetaEdit Studio 2.0"
    assert report.gps_latitude is not None and abs(report.gps_latitude - 23.8104) < 0.01
    assert report.gps_longitude is not None and abs(report.gps_longitude - 90.4125) < 0.01
    assert report.has_thumbnail is True
    assert report.thumbnail_bytes is not None

    cats = report.category_counts()
    assert cats.get("EXIF", 0) > 0
    assert cats.get("GPS", 0) > 0
    assert cats.get("XMP", 0) > 0
    assert cats.get("Comments", 0) > 0
    assert cats.get("Thumbnail", 0) > 0


def test_read_png_metadata_text_and_exif(sample_png_rgba: Path) -> None:
    report = read_image_metadata(sample_png_rgba, use_exiftool=False)
    assert report.error_message == ""
    assert report.image_format == "PNG"
    assert report.has_transparency is True
    keys = {f.key.lower() for f in report.fields}
    assert "author" in keys
    assert "parameters" in keys
    assert "software" in keys


def test_read_webp_metadata(sample_webp_rgba: Path) -> None:
    report = read_image_metadata(sample_webp_rgba, use_exiftool=False)
    assert report.error_message == ""
    assert report.image_format == "WEBP"
    assert report.has_transparency is True
    cats = report.category_counts()
    assert cats.get("EXIF", 0) > 0
    assert cats.get("XMP", 0) > 0


def test_read_jpeg_metadata_with_exiftool_if_present(sample_jpeg: Path) -> None:
    from app.utils.file_handler import find_external_tool

    if find_external_tool("exiftool") is None:
        return
    report = read_image_metadata(sample_jpeg, use_exiftool=True)
    assert report.exiftool_used is True
    assert report.exiftool_version != ""
    assert report.total_fields > 0
