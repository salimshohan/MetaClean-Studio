"""Dashboard page backed by live SQLite statistics and quick actions."""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.ui.context import AppContext
from app.ui.widgets import ImageDropZone, ModernCard, PageHeader, StatCard


class DashboardPage(QWidget):
    """Overview dashboard displaying SQLite metrics, recent activity, and quick actions."""

    def __init__(self, ctx: AppContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.ctx = ctx

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        header = PageHeader(
            "Dashboard",
            "Offline privacy overview, local SQLite metrics, and quick image workflows.",
        )
        quick_batch_btn = QPushButton("Quick Batch Processing")
        quick_batch_btn.setObjectName("PrimaryButton")
        quick_batch_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quick_batch_btn.clicked.connect(lambda: self.ctx.navigate_requested.emit("batch"))
        header.actions_layout.addWidget(quick_batch_btn)

        quick_clean_btn = QPushButton("Open Metadata Cleaner")
        quick_clean_btn.setObjectName("SecondaryButton")
        quick_clean_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quick_clean_btn.clicked.connect(lambda: self.ctx.navigate_requested.emit("cleaner"))
        header.actions_layout.addWidget(quick_clean_btn)
        root.addWidget(header)

        # Metrics row (from SQLite)
        stats_grid = QGridLayout()
        stats_grid.setSpacing(14)

        self.card_images = StatCard(
            "Total Images Processed", "0", "Recorded in local SQLite", "encoder", "#ff7a18"
        )
        self.card_fields = StatCard(
            "Total Metadata Fields Detected", "0", "Across inspected files", "analyzer", "#38bdf8"
        )
        self.card_removed = StatCard(
            "Metadata Fields Removed", "0", "Verified stripped tags", "cleaner", "#22c55e"
        )
        self.card_jobs = StatCard(
            "Total Processing Jobs", "0", "Single & batch operations", "batch", "#a78bfa"
        )

        stats_grid.addWidget(self.card_images, 0, 0)
        stats_grid.addWidget(self.card_fields, 0, 1)
        stats_grid.addWidget(self.card_removed, 0, 2)
        stats_grid.addWidget(self.card_jobs, 0, 3)
        root.addLayout(stats_grid)

        # Quick image upload drop zone
        self.drop_zone = ImageDropZone(
            prompt_text="Quick Image Upload — Drop an image here to inspect & clean offline",
            button_text="Browse Image",
        )
        self.drop_zone.file_dropped.connect(self._on_quick_image)
        self.drop_zone.browse_clicked.connect(self._browse_quick_image)
        root.addWidget(self.drop_zone)

        # Quick action cards row
        actions_row = QHBoxLayout()
        actions_row.setSpacing(14)

        card_workflows = ModernCard("Quick Workflows")
        wf_row = QHBoxLayout()
        wf_row.setSpacing(10)
        for label, page_key in [
            ("Analyze Metadata", "analyzer"),
            ("AI Signal Inspector", "inspector"),
            ("Verify C2PA Credentials", "c2pa"),
            ("Re-encode Image", "encoder"),
            ("Before && After Diff", "comparison"),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("SecondaryButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, pk=page_key: self.ctx.navigate_requested.emit(pk))
            wf_row.addWidget(btn)
        card_workflows.content_layout.addLayout(wf_row)
        actions_row.addWidget(card_workflows)
        root.addLayout(actions_row)

        # Recent processing activity table
        recent_card = ModernCard("Recent Processing Activity")
        self.recent_table = QTableWidget(0, 7)
        self.recent_table.setHorizontalHeaderLabels(
            [
                "Filename",
                "Operation",
                "Detected",
                "Removed",
                "Remaining",
                "Status",
                "Date & Time",
            ]
        )
        self.recent_table.setAlternatingRowColors(True)
        self.recent_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.recent_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.recent_table.verticalHeader().setVisible(False)
        hdr = self.recent_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, 7):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        recent_card.content_layout.addWidget(self.recent_table)

        self.empty_hint = QLabel(
            "No processing activity recorded yet. Upload an image above or run a batch job."
        )
        self.empty_hint.setObjectName("MutedText")
        recent_card.content_layout.addWidget(self.empty_hint)

        root.addWidget(recent_card, stretch=1)

        self.ctx.history_updated.connect(self.refresh_data)
        self.refresh_data()

    def _browse_quick_image(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Image to Analyze",
            "",
            "Images (*.jpg *.jpeg *.png *.webp);;All Files (*)",
        )
        if file_path:
            self._on_quick_image(file_path)

    def _on_quick_image(self, file_path: str) -> None:
        if Path(file_path).is_file():
            self.ctx.load_source_image(file_path)
            self.ctx.navigate_requested.emit("analyzer")

    def refresh_data(self) -> None:
        stats = self.ctx.db.get_dashboard_stats()
        self.card_images.set_value(str(stats.total_images_processed))
        self.card_fields.set_value(str(stats.total_metadata_fields_detected))
        self.card_removed.set_value(str(stats.total_metadata_fields_removed))
        self.card_jobs.set_value(
            str(stats.total_processing_jobs),
            f"{stats.verified_count} verified · {stats.failed_count} failed",
        )

        records = self.ctx.db.list_records(limit=12)
        self.recent_table.setRowCount(len(records))
        self.empty_hint.setVisible(len(records) == 0)

        for row_idx, rec in enumerate(records):
            self.recent_table.setItem(row_idx, 0, QTableWidgetItem(rec.filename))
            self.recent_table.setItem(row_idx, 1, QTableWidgetItem(rec.operation_type))
            self.recent_table.setItem(
                row_idx, 2, QTableWidgetItem(str(rec.detected_metadata_count))
            )
            self.recent_table.setItem(
                row_idx, 3, QTableWidgetItem(str(rec.removed_metadata_count))
            )
            self.recent_table.setItem(
                row_idx, 4, QTableWidgetItem(str(rec.remaining_metadata_count))
            )
            self.recent_table.setItem(row_idx, 5, QTableWidgetItem(rec.status))
            self.recent_table.setItem(row_idx, 6, QTableWidgetItem(rec.processed_at))
