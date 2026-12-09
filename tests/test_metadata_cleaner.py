"""Tests for granular metadata removal, backups, and C2PA protection."""

from pathlib import Path

from app.engine.metadata_cleaner import CleanOptions, clean_image_metadata
from app.engine.metadata_reader import read_image_metadata


def test_clean_only_gps_preserves_camera_exif(sample_jpeg: Path, tmp_path: Path) -> None:
    out_path = tmp_path / "no_gps.jpg"
    opts = CleanOptions(
        categories={"gps"},
        create_backup=True,
        backup_dir=tmp_path / "backups",
        output_path=out_path,
    )
    res = clean_image_metadata(sample_jpeg, opts)
    assert res.success is True
    assert res.backup_path is not None and res.backup_path.is_file()
    assert res.after_report is not None
    assert res.after_report.gps_latitude is None
    assert res.after_report.camera_make == "MetaCam"
    assert res.after_report.width == 120 and res.after_report.height == 80


def test_clean_all_jpeg_metadata(sample_jpeg: Path, tmp_path: Path) -> None:
    out_path = tmp_path / "clean_all.jpg"
    opts = CleanOptions(create_backup=False, output_path=out_path)
    res = clean_image_metadata(sample_jpeg, opts)
    assert res.success is True
    after = read_image_metadata(out_path, use_exiftool=False)
    assert after.total_fields == 0
    assert after.width == 120 and after.height == 80


def test_clean_png_preserves_alpha_and_strips_text(sample_png_rgba: Path, tmp_path: Path) -> None:
    out_path = tmp_path / "clean.png"
    opts = CleanOptions(create_backup=False, output_path=out_path)
    res = clean_image_metadata(sample_png_rgba, opts)
    assert res.success is True
    after = read_image_metadata(out_path, use_exiftool=False)
    assert after.total_fields == 0
    assert after.has_transparency is True
    assert after.width == 100 and after.height == 100


def test_clean_webp_preserves_alpha_and_strips_metadata(sample_webp_rgba: Path, tmp_path: Path) -> None:
    out_path = tmp_path / "clean.webp"
    opts = CleanOptions(create_backup=False, output_path=out_path)
    res = clean_image_metadata(sample_webp_rgba, opts)
    assert res.success is True
    after = read_image_metadata(out_path, use_exiftool=False)
    assert after.total_fields == 0
    assert after.has_transparency is True


def test_c2pa_protection_blocks_silent_stripping(
    sample_c2pa_container_jpeg: Path, tmp_path: Path
) -> None:
    out_path = tmp_path / "should_not_exist.jpg"
    opts = CleanOptions(output_path=out_path, allow_c2pa_removal=False)
    res = clean_image_metadata(sample_c2pa_container_jpeg, opts)
    assert res.success is False
    assert res.c2pa_blocked is True
    assert not out_path.exists()
