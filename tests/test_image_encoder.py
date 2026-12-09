"""Tests for image re-encoding, resizing, transparency protection, and verification."""

from pathlib import Path

from app.engine.image_encoder import EncodeOptions, reencode_image
from app.engine.metadata_reader import read_image_metadata


def test_reencode_blocks_transparent_png_to_jpeg_by_default(
    sample_png_rgba: Path, tmp_path: Path
) -> None:
    opts = EncodeOptions(
        target_format="JPEG",
        transparency_policy="block",
        output_path=tmp_path / "blocked.jpg",
    )
    res = reencode_image(sample_png_rgba, opts)
    assert res.success is False
    assert res.transparency_blocked is True
    assert not (tmp_path / "blocked.jpg").exists()


def test_reencode_png_to_webp_preserves_transparency_and_strips_metadata(
    sample_png_rgba: Path, tmp_path: Path
) -> None:
    out_path = tmp_path / "converted.webp"
    opts = EncodeOptions(
        target_format="WEBP",
        webp_lossless=True,
        include_metadata=False,
        output_path=out_path,
    )
    res = reencode_image(sample_png_rgba, opts)
    assert res.success is True
    assert res.verification is not None and res.verification.verified is True
    after = read_image_metadata(out_path, use_exiftool=False)
    assert after.has_transparency is True
    assert after.total_fields == 0


def test_reencode_resize_preserves_aspect_ratio(sample_jpeg: Path, tmp_path: Path) -> None:
    out_path = tmp_path / "resized.jpg"
    opts = EncodeOptions(
        target_format="JPEG",
        jpeg_quality=85,
        resize_enabled=True,
        target_width=60,
        target_height=60,
        preserve_aspect_ratio=True,
        include_metadata=False,
        output_path=out_path,
    )
    res = reencode_image(sample_jpeg, opts)
    assert res.success is True
    assert res.verification is not None
    # Original is 120x80 (3:2), fitting inside 60x60 gives 60x40
    assert res.verification.output_dimensions == (60, 40)
