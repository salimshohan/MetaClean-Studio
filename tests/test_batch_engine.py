"""Tests for batch engine: skipping unsupported, handling errors, cancellation, and reports."""

from pathlib import Path
import threading

from app.database.history import HistoryDatabase
from app.engine.batch_engine import (
    export_batch_report_csv,
    export_batch_report_json,
    run_batch_clean,
)
from app.engine.metadata_cleaner import CleanOptions


def test_batch_processes_valid_skips_unsupported_and_flags_corrupted(
    sample_jpeg: Path,
    sample_png_rgba: Path,
    corrupted_jpeg: Path,
    unsupported_file: Path,
    tmp_path: Path,
) -> None:
    db = HistoryDatabase(tmp_path / "batch.db")
    out_dir = tmp_path / "batch_out"
    opts = CleanOptions(create_backup=False, output_dir=out_dir)

    summary = run_batch_clean(
        input_paths=[sample_jpeg, sample_png_rgba, corrupted_jpeg, unsupported_file],
        base_options=opts,
        history_db=db,
    )
    assert summary.total_files == 4
    assert summary.verified_count == 2
    assert summary.skipped_count == 1
    assert summary.failed_count == 1

    csv_path = export_batch_report_csv(summary, tmp_path / "report.csv")
    json_path = export_batch_report_json(summary, tmp_path / "report.json")
    assert csv_path.is_file() and csv_path.stat().st_size > 0
    assert json_path.is_file() and "verified_count" in json_path.read_text(encoding="utf-8")


def test_batch_cancellation(sample_jpeg: Path, sample_png_rgba: Path, tmp_path: Path) -> None:
    cancel = threading.Event()
    cancel.set()
    summary = run_batch_clean(
        input_paths=[sample_jpeg, sample_png_rgba],
        base_options=CleanOptions(create_backup=False, output_dir=tmp_path / "out"),
        cancel_event=cancel,
    )
    assert summary.cancelled is True
    assert all(item.status == "Cancelled" for item in summary.items)
