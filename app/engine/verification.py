"""Post-export Verification Engine: reopens output files and audits every field."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from app.engine.metadata_reader import MetadataField, MetadataReport, read_image_metadata


_CATEGORY_TO_KEY = {
    "EXIF": "exif",
    "GPS": "gps",
    "XMP": "xmp",
    "IPTC": "iptc",
    "Comments": "comments",
    "Software": "software",
    "Thumbnail": "thumbnail",
    "Color Profile": "color_profile",
    "C2PA / Provenance": "c2pa",
    "Other": "other",
}


@dataclass(slots=True)
class VerificationReport:
    """Comprehensive before-vs-after verification result for an exported image."""

    verified: bool
    status_label: str  # "Verified Clean", "Verified with Remaining Metadata", "Verification Failed"
    original_path: Path
    output_path: Path
    original_format: str
    output_format: str
    original_dimensions: tuple[int, int]
    output_dimensions: tuple[int, int]
    dimensions_preserved: bool
    original_size_bytes: int
    output_size_bytes: int
    original_field_count: int
    remaining_field_count: int
    removed_fields: list[MetadataField] = field(default_factory=list)
    remaining_fields: list[MetadataField] = field(default_factory=list)
    unexpected_remaining_fields: list[MetadataField] = field(default_factory=list)
    unsupported_fields: list[MetadataField] = field(default_factory=list)
    summary: str = ""
    error_message: str = ""


def _field_signature(fld: MetadataField) -> tuple[str, str, str]:
    return (fld.category.lower(), fld.group.lower(), fld.key.lower())


def verify_processed_image(
    original_path: str | Path,
    output_path: str | Path,
    requested_removed_categories: Optional[Iterable[str]] = None,
    before_report: Optional[MetadataReport] = None,
    custom_exiftool_path: str = "",
) -> VerificationReport:
    """Reopen the exported file, re-run metadata inspection, and verify changes."""
    orig = Path(original_path)
    out = Path(output_path)

    before = before_report or read_image_metadata(orig, custom_exiftool_path=custom_exiftool_path)
    after = read_image_metadata(out, custom_exiftool_path=custom_exiftool_path)

    if after.error_message:
        return VerificationReport(
            verified=False,
            status_label="Verification Failed",
            original_path=orig,
            output_path=out,
            original_format=before.image_format,
            output_format=after.image_format,
            original_dimensions=(before.width, before.height),
            output_dimensions=(after.width, after.height),
            dimensions_preserved=False,
            original_size_bytes=before.file_size,
            output_size_bytes=after.file_size,
            original_field_count=before.total_fields,
            remaining_field_count=0,
            error_message=f"Re-opened output failed validation: {after.error_message}",
            summary=f"Verification failed: {after.error_message}",
        )

    after_sigs = {_field_signature(f) for f in after.fields}
    removed = [f for f in before.fields if _field_signature(f) not in after_sigs]
    remaining = list(after.fields)

    requested_set = {c.lower().strip() for c in (requested_removed_categories or [])}
    unexpected: list[MetadataField] = []
    unsupported: list[MetadataField] = []

    for fld in remaining:
        cat_key = _CATEGORY_TO_KEY.get(fld.category, "other")
        if cat_key in requested_set:
            if fld.source == "ExifTool" and cat_key == "other":
                unsupported.append(fld)
            else:
                unexpected.append(fld)
        elif fld.category == "Other" and "other" not in requested_set:
            # Non-requested miscellaneous items stay as remaining, not errors
            pass

    dims_preserved = (before.width, before.height) == (after.width, after.height)

    if unexpected:
        verified = False
        status_label = "Completed with Remaining Target Metadata"
    elif remaining:
        verified = True
        status_label = "Verified (Preserved Unselected Metadata)"
    else:
        verified = True
        status_label = "Verified Clean"

    summary = (
        f"{status_label}: {len(removed)} field(s) removed, {len(remaining)} remaining "
        f"({len(unexpected)} unexpected, {len(unsupported)} unsupported). "
        f"Dimensions {before.width}x{before.height} -> {after.width}x{after.height}, "
        f"Format {before.image_format} -> {after.image_format}, "
        f"Size {before.file_size} -> {after.file_size} bytes."
    )

    return VerificationReport(
        verified=verified,
        status_label=status_label,
        original_path=orig,
        output_path=out,
        original_format=before.image_format,
        output_format=after.image_format,
        original_dimensions=(before.width, before.height),
        output_dimensions=(after.width, after.height),
        dimensions_preserved=dims_preserved,
        original_size_bytes=before.file_size,
        output_size_bytes=after.file_size,
        original_field_count=before.total_fields,
        remaining_field_count=len(remaining),
        removed_fields=removed,
        remaining_fields=remaining,
        unexpected_remaining_fields=unexpected,
        unsupported_fields=unsupported,
        summary=summary,
    )
