"""Thread-safe batch processing engine supporting progress, cancellation, retry, and reports."""

import csv
from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path
import threading
from typing import Callable, Optional
import uuid

from app.constants import SUPPORTED_EXTENSIONS
from app.database.history import HistoryDatabase
from app.engine.metadata_cleaner import CleanOptions, clean_image_metadata
from app.engine.verification import VerificationReport, verify_processed_image
from app.utils.file_handler import build_safe_output_path
from app.utils.logger import get_logger

logger = get_logger("batch_engine")


@dataclass(slots=True)
class BatchItemResult:
    """Status of one file within a batch run."""

    source_path: Path
    output_path: Optional[Path] = None
    status: str = "Pending"  # Pending | Verified | Skipped | Failed | Cancelled | C2PA Protected
    detected_fields: int = 0
    removed_fields: int = 0
    remaining_fields: int = 0
    message: str = ""
    verification: Optional[VerificationReport] = None


@dataclass(slots=True)
class BatchSummary:
    """Summary of an entire batch processing job."""

    job_id: str
    started_at: str
    finished_at: str = ""
    total_files: int = 0
    processed_count: int = 0
    verified_count: int = 0
    skipped_count: int = 0
    failed_count: int = 0
    cancelled: bool = False
    items: list[BatchItemResult] = field(default_factory=list)


def run_batch_clean(
    input_paths: list[Path],
    base_options: CleanOptions,
    history_db: Optional[HistoryDatabase] = None,
    cancel_event: Optional[threading.Event] = None,
    progress_callback: Optional[Callable[[int, int, BatchItemResult], None]] = None,
) -> BatchSummary:
    """Process a batch of files cleanly, skipping unsupported files and recording history."""
    job_id = str(uuid.uuid4())
    summary = BatchSummary(
        job_id=job_id,
        started_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        total_files=len(input_paths),
    )

    total = len(input_paths)
    for idx, src_path in enumerate(input_paths, start=1):
        if cancel_event is not None and cancel_event.is_set():
            summary.cancelled = True
            item = BatchItemResult(
                source_path=src_path,
                status="Cancelled",
                message="Cancelled by user.",
            )
            summary.items.append(item)
            if progress_callback:
                progress_callback(idx, total, item)
            continue

        if not src_path.exists() or not src_path.is_file():
            item = BatchItemResult(
                source_path=src_path,
                status="Failed",
                message="File not found.",
            )
            summary.failed_count += 1
            summary.items.append(item)
            if progress_callback:
                progress_callback(idx, total, item)
            continue

        if src_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            item = BatchItemResult(
                source_path=src_path,
                status="Skipped",
                message=f"Unsupported extension '{src_path.suffix or 'none'}'.",
            )
            summary.skipped_count += 1
            summary.items.append(item)
            if history_db is not None:
                history_db.add_record(
                    filename=src_path.name,
                    original_path=str(src_path),
                    output_path="",
                    operation_type="Batch Clean",
                    detected_metadata_count=0,
                    removed_metadata_count=0,
                    remaining_metadata_count=0,
                    status="Skipped",
                    job_id=job_id,
                    notes=item.message,
                )
            if progress_callback:
                progress_callback(idx, total, item)
            continue

        item_out_dir = base_options.output_dir or (src_path.parent / "MetaClean_Output")
        item_out_path = build_safe_output_path(
            src_path, output_dir=item_out_dir, suffix="_cleaned"
        )
        per_file_opts = CleanOptions(
            categories=set(base_options.categories),
            preserve_color_profile=base_options.preserve_color_profile,
            create_backup=base_options.create_backup,
            backup_dir=base_options.backup_dir,
            output_path=item_out_path,
            allow_c2pa_removal=base_options.allow_c2pa_removal,
            allow_overwrite_original=False,
            custom_exiftool_path=base_options.custom_exiftool_path,
            max_file_size_mb=base_options.max_file_size_mb,
            max_pixels=base_options.max_pixels,
        )

        clean_res = clean_image_metadata(src_path, per_file_opts)
        if clean_res.c2pa_blocked:
            before_cnt = clean_res.before_report.total_fields if clean_res.before_report else 0
            item = BatchItemResult(
                source_path=src_path,
                status="C2PA Protected",
                detected_fields=before_cnt,
                remaining_fields=before_cnt,
                message=clean_res.c2pa_warning,
            )
            summary.skipped_count += 1
            summary.items.append(item)
            if history_db is not None:
                history_db.add_record(
                    filename=src_path.name,
                    original_path=str(src_path),
                    output_path="",
                    operation_type="Batch Clean",
                    detected_metadata_count=before_cnt,
                    removed_metadata_count=0,
                    remaining_metadata_count=before_cnt,
                    status="Skipped (C2PA Protected)",
                    job_id=job_id,
                    notes=clean_res.c2pa_warning,
                )
            if progress_callback:
                progress_callback(idx, total, item)
            continue

        if not clean_res.success or clean_res.output_path is None:
            before_cnt = clean_res.before_report.total_fields if clean_res.before_report else 0
            item = BatchItemResult(
                source_path=src_path,
                status="Failed",
                detected_fields=before_cnt,
                message=clean_res.error_message,
            )
            summary.failed_count += 1
            summary.items.append(item)
            if history_db is not None:
                history_db.add_record(
                    filename=src_path.name,
                    original_path=str(src_path),
                    output_path="",
                    operation_type="Batch Clean",
                    detected_metadata_count=before_cnt,
                    removed_metadata_count=0,
                    remaining_metadata_count=before_cnt,
                    status="Failed",
                    job_id=job_id,
                    notes=clean_res.error_message,
                )
            if progress_callback:
                progress_callback(idx, total, item)
            continue

        verification = verify_processed_image(
            original_path=src_path,
            output_path=clean_res.output_path,
            requested_removed_categories=per_file_opts.categories,
            before_report=clean_res.before_report,
            custom_exiftool_path=per_file_opts.custom_exiftool_path,
        )

        status_label = "Verified" if verification.verified else "Failed"
        if verification.verified:
            summary.verified_count += 1
        else:
            summary.failed_count += 1
        summary.processed_count += 1

        item = BatchItemResult(
            source_path=src_path,
            output_path=clean_res.output_path,
            status=status_label,
            detected_fields=verification.original_field_count,
            removed_fields=len(verification.removed_fields),
            remaining_fields=verification.remaining_field_count,
            message=verification.summary,
            verification=verification,
        )
        summary.items.append(item)

        if history_db is not None:
            history_db.add_record(
                filename=src_path.name,
                original_path=str(src_path),
                output_path=str(clean_res.output_path),
                operation_type="Batch Clean",
                detected_metadata_count=verification.original_field_count,
                removed_metadata_count=len(verification.removed_fields),
                remaining_metadata_count=verification.remaining_field_count,
                status=verification.status_label,
                job_id=job_id,
                notes=verification.summary,
            )

        if progress_callback:
            progress_callback(idx, total, item)

    summary.finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return summary


def export_batch_report_csv(summary: BatchSummary, target_path: Path) -> Path:
    """Export a batch processing summary to CSV."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with target_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "Job ID",
                "Source File",
                "Output File",
                "Status",
                "Detected Fields",
                "Removed Fields",
                "Remaining Fields",
                "Message",
            ]
        )
        for item in summary.items:
            writer.writerow(
                [
                    summary.job_id,
                    str(item.source_path),
                    str(item.output_path) if item.output_path else "",
                    item.status,
                    item.detected_fields,
                    item.removed_fields,
                    item.remaining_fields,
                    item.message,
                ]
            )
    return target_path


def export_batch_report_json(summary: BatchSummary, target_path: Path) -> Path:
    """Export a batch processing summary to JSON."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "job_id": summary.job_id,
        "started_at": summary.started_at,
        "finished_at": summary.finished_at,
        "total_files": summary.total_files,
        "processed_count": summary.processed_count,
        "verified_count": summary.verified_count,
        "skipped_count": summary.skipped_count,
        "failed_count": summary.failed_count,
        "cancelled": summary.cancelled,
        "items": [
            {
                "source_path": str(item.source_path),
                "output_path": str(item.output_path) if item.output_path else "",
                "status": item.status,
                "detected_fields": item.detected_fields,
                "removed_fields": item.removed_fields,
                "remaining_fields": item.remaining_fields,
                "message": item.message,
            }
            for item in summary.items
        ],
    }
    target_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target_path
