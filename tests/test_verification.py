"""Tests for post-export Verification Engine."""

from pathlib import Path

from app.engine.metadata_cleaner import CleanOptions, clean_image_metadata
from app.engine.verification import verify_processed_image


def test_verification_reports_removed_and_remaining_accurately(
    sample_jpeg: Path, tmp_path: Path
) -> None:
    out_path = tmp_path / "verified_clean.jpg"
    res = clean_image_metadata(
        sample_jpeg, CleanOptions(create_backup=False, output_path=out_path)
    )
    assert res.success is True
    ver = verify_processed_image(
        original_path=sample_jpeg,
        output_path=out_path,
        requested_removed_categories={"exif", "gps", "xmp", "comments", "software", "thumbnail"},
        before_report=res.before_report,
    )
    assert ver.verified is True
    assert ver.dimensions_preserved is True
    assert ver.original_field_count > 0
    assert ver.remaining_field_count == 0
    assert len(ver.removed_fields) == ver.original_field_count
