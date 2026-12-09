"""Before & After Comparison page: side-by-side images, zoom controls, size & metadata diff."""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.engine.verification import VerificationReport, verify_processed_image
from app.ui.context import AppContext
from app.ui.widgets import ModernCard, PageHeader, ZoomableImageView
from app.utils.file_handler import format_file_size


class ComparisonPage(QWidget):
    """Side-by-side original vs processed image comparison with zoom and metadata diff."""

    def __init__(self, ctx: AppContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._orig_path: Optional[Path] = None
        self._proc_path: Optional[Path] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Before & After Comparison",
            "Inspect original vs processed images side-by-side with zoom controls, dimensions, size delta, and metadata diff.",
        )
        orig_btn = QPushButton("Load Original")
        orig_btn.setObjectName("SecondaryButton")
        orig_btn.clicked.connect(self._browse_original)
        proc_btn = QPushButton("Load Processed")
        proc_btn.setObjectName("SecondaryButton")
        proc_btn.clicked.connect(self._browse_processed)
        header.actions_layout.addWidget(orig_btn)
        header.actions_layout.addWidget(proc_btn)
        root.addWidget(header)

        # Zoom & summary toolbar
        ctrl_card = ModernCard()
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)
        for label, handler in [
            ("Zoom In (+)", self._zoom_in),
            ("Zoom Out (-)", self._zoom_out),
            ("Fit to View", self._fit_view),
            ("100% Actual", self._zoom_100),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("SecondaryButton")
            btn.clicked.connect(handler)
            ctrl_row.addWidget(btn)
        ctrl_row.addStretch()
        self.zoom_lbl = QLabel("Zoom: Fit")
        self.zoom_lbl.setObjectName("MutedText")
        ctrl_row.addWidget(self.zoom_lbl)
        ctrl_card.content_layout.addLayout(ctrl_row)

        self.metrics_lbl = QLabel(
            "Run Metadata Cleaner or Image Re-encoder, or select two files above to compare."
        )
        self.metrics_lbl.setWordWrap(True)
        ctrl_card.content_layout.addWidget(self.metrics_lbl)
        root.addWidget(ctrl_card)

        # Side-by-side visual split
        img_splitter = QSplitter(Qt.Orientation.Horizontal)

        left_card = ModernCard("Original Image (Before)")
        self.orig_info_lbl = QLabel("No original image loaded")
        self.orig_info_lbl.setObjectName("MutedText")
        self.orig_view = ZoomableImageView()
        self.orig_view.zoom_changed.connect(lambda z: self.zoom_lbl.setText(f"Zoom: {int(z * 100)}%"))
        left_card.content_layout.addWidget(self.orig_info_lbl)
        left_card.content_layout.addWidget(self.orig_view, stretch=1)

        right_card = ModernCard("Processed Image (After)")
        self.proc_info_lbl = QLabel("No processed image loaded")
        self.proc_info_lbl.setObjectName("MutedText")
        self.proc_view = ZoomableImageView()
        right_card.content_layout.addWidget(self.proc_info_lbl)
        right_card.content_layout.addWidget(self.proc_view, stretch=1)

        img_splitter.addWidget(left_card)
        img_splitter.addWidget(right_card)
        root.addWidget(img_splitter, stretch=3)

        # Metadata field diff table
        diff_card = ModernCard("Metadata Field Comparison (Removed vs Remaining)")
        self.diff_table = QTableWidget(0, 5)
        self.diff_table.setHorizontalHeaderLabels(
            ["Diff Status", "Category", "Tag", "Value", "Source"]
        )
        self.diff_table.setAlternatingRowColors(True)
        self.diff_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.diff_table.verticalHeader().setVisible(False)
        dh = self.diff_table.horizontalHeader()
        dh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        dh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        diff_card.content_layout.addWidget(self.diff_table)
        root.addWidget(diff_card, stretch=2)

        self.ctx.processing_completed.connect(self._on_processing_completed)
        self.ctx.source_image_loaded.connect(self._on_source_loaded)

    def _zoom_in(self) -> None:
        self.orig_view.zoom_in()
        self.proc_view.zoom_in()

    def _zoom_out(self) -> None:
        self.orig_view.zoom_out()
        self.proc_view.zoom_out()

    def _fit_view(self) -> None:
        self.orig_view.fit_to_view()
        self.proc_view.fit_to_view()

    def _zoom_100(self) -> None:
        self.orig_view.set_zoom(1.0)
        self.proc_view.set_zoom(1.0)

    def _browse_original(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Original Image", "", "Images (*.jpg *.jpeg *.png *.webp)"
        )
        if path:
            self._orig_path = Path(path)
            self.orig_view.set_image(self._orig_path)
            self._recompute_diff()

    def _browse_processed(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Processed Image", "", "Images (*.jpg *.jpeg *.png *.webp)"
        )
        if path:
            self._proc_path = Path(path)
            self.proc_view.set_image(self._proc_path)
            self._recompute_diff()

    def _on_source_loaded(self, report) -> None:
        if not report.error_message:
            self._orig_path = report.path
            self.orig_view.set_image(self._orig_path)
            self.orig_info_lbl.setText(
                f"{report.filename} | {report.width}×{report.height} | "
                f"{format_file_size(report.file_size)} | {report.total_fields} field(s)"
            )

    def _on_processing_completed(
        self, output_path: Path, verification: VerificationReport
    ) -> None:
        self._orig_path = verification.original_path
        self._proc_path = output_path
        self.orig_view.set_image(self._orig_path)
        self.proc_view.set_image(self._proc_path)
        self._display_verification(verification)

    def _recompute_diff(self) -> None:
        if self._orig_path and self._proc_path:
            ver = verify_processed_image(
                self._orig_path,
                self._proc_path,
                custom_exiftool_path=self.ctx.get_exiftool_path(),
            )
            self._display_verification(ver)

    def _display_verification(self, ver: VerificationReport) -> None:
        self.orig_info_lbl.setText(
            f"{ver.original_path.name} | {ver.original_dimensions[0]}×{ver.original_dimensions[1]} "
            f"({ver.original_format}) | {format_file_size(ver.original_size_bytes)} | "
            f"{ver.original_field_count} field(s)"
        )
        self.proc_info_lbl.setText(
            f"{ver.output_path.name} | {ver.output_dimensions[0]}×{ver.output_dimensions[1]} "
            f"({ver.output_format}) | {format_file_size(ver.output_size_bytes)} | "
            f"{ver.remaining_field_count} field(s)"
        )
        size_delta = ver.output_size_bytes - ver.original_size_bytes
        sign = "+" if size_delta > 0 else ""
        self.metrics_lbl.setText(
            f"{ver.status_label} — Removed: {len(ver.removed_fields)} | "
            f"Remaining: {ver.remaining_field_count} | "
            f"Dimensions: {'Identical' if ver.dimensions_preserved else 'Changed'} | "
            f"Size Delta: {sign}{size_delta:,} bytes"
        )

        rows: list[tuple[str, str, str, str, str]] = []
        for f in ver.removed_fields:
            rows.append(("Removed", f.category, f.key, f.value, f.source))
        for f in ver.remaining_fields:
            rows.append(("Remaining", f.category, f.key, f.value, f.source))

        self.diff_table.setRowCount(len(rows))
        for idx, (status, cat, key, val, src) in enumerate(rows):
            self.diff_table.setItem(idx, 0, QTableWidgetItem(status))
            self.diff_table.setItem(idx, 1, QTableWidgetItem(cat))
            self.diff_table.setItem(idx, 2, QTableWidgetItem(key))
            self.diff_table.setItem(idx, 3, QTableWidgetItem(val))
            self.diff_table.setItem(idx, 4, QTableWidgetItem(src))
