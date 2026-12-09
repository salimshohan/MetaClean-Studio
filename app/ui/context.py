"""Shared UI state and signal bus across MetaClean Studio pages."""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal

from app.constants import DEFAULT_MAX_FILE_SIZE_MB, DEFAULT_MAX_IMAGE_PIXELS
from app.database.history import HistoryDatabase
from app.engine.c2pa_checker import C2PAReport, inspect_c2pa
from app.engine.metadata_reader import MetadataReport, read_image_metadata
from app.engine.verification import VerificationReport


class AppContext(QObject):
    """Coordinates active image state, SQLite history, and cross-page navigation."""

    source_image_loaded = Signal(object)       # MetadataReport
    c2pa_loaded = Signal(object)               # C2PAReport
    processing_completed = Signal(object, object)  # Path, VerificationReport
    history_updated = Signal()
    settings_updated = Signal()
    navigate_requested = Signal(str)           # page key

    def __init__(self, db: HistoryDatabase, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.db = db
        self.active_source_path: Optional[Path] = None
        self.active_processed_path: Optional[Path] = None
        self.active_metadata: Optional[MetadataReport] = None
        self.active_c2pa: Optional[C2PAReport] = None
        self.active_verification: Optional[VerificationReport] = None

    def get_exiftool_path(self) -> str:
        return self.db.get_setting("exiftool_path", "")

    def get_c2patool_path(self) -> str:
        return self.db.get_setting("c2patool_path", "")

    def get_max_pixels(self) -> int:
        return self.db.get_int_setting("max_image_pixels", DEFAULT_MAX_IMAGE_PIXELS)

    def get_max_file_size_mb(self) -> int:
        return self.db.get_int_setting("max_file_size_mb", DEFAULT_MAX_FILE_SIZE_MB)

    def load_source_image(self, path_like: str | Path) -> MetadataReport:
        """Inspect a source image and broadcast results to all listening pages."""
        path = Path(path_like)
        report = read_image_metadata(
            path,
            custom_exiftool_path=self.get_exiftool_path(),
            max_file_size_mb=self.get_max_file_size_mb(),
            max_pixels=self.get_max_pixels(),
        )
        self.active_source_path = report.path
        self.active_metadata = report
        self.source_image_loaded.emit(report)

        c2pa_rep = inspect_c2pa(path, custom_c2patool_path=self.get_c2patool_path())
        self.active_c2pa = c2pa_rep
        self.c2pa_loaded.emit(c2pa_rep)
        return report

    def notify_processed(
        self, output_path: Path, verification: VerificationReport
    ) -> None:
        """Broadcast a completed and verified clean/re-encode operation."""
        self.active_processed_path = output_path
        self.active_verification = verification
        self.processing_completed.emit(output_path, verification)
        self.history_updated.emit()
