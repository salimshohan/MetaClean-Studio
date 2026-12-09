"""Tests for SQLite processing history and dashboard aggregation."""

from pathlib import Path

from app.database.history import HistoryDatabase


def test_history_db_crud_and_stats(tmp_path: Path) -> None:
    db = HistoryDatabase(tmp_path / "test_history.db")
    r1 = db.add_record(
        filename="photo1.jpg",
        original_path="C:/in/photo1.jpg",
        output_path="C:/out/photo1_cleaned.jpg",
        operation_type="Clean Selected",
        detected_metadata_count=15,
        removed_metadata_count=12,
        remaining_metadata_count=3,
        status="Verified Clean",
        job_id="job-1",
    )
    r2 = db.add_record(
        filename="photo2.png",
        original_path="C:/in/photo2.png",
        output_path="C:/out/photo2_cleaned.png",
        operation_type="Batch Clean",
        detected_metadata_count=8,
        removed_metadata_count=8,
        remaining_metadata_count=0,
        status="Verified Clean",
        job_id="job-2",
    )
    assert r1 > 0 and r2 > r1

    stats = db.get_dashboard_stats()
    assert stats.total_images_processed == 2
    assert stats.total_metadata_fields_detected == 23
    assert stats.total_metadata_fields_removed == 20
    assert stats.total_processing_jobs == 2

    records = db.list_records(search_query="photo1")
    assert len(records) == 1
    assert db.delete_records([r1]) == 1
    assert len(db.list_records()) == 1
    db.clear_history()
    assert len(db.list_records()) == 0
