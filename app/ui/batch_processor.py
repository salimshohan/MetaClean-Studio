"""Batch Processor page with QThread worker, progress tracking, cancel, retry, and export."""

from pathlib import Path
import threading
from typing import Optional

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.engine.batch_engine import (
    BatchItemResult,
    BatchSummary,
    export_batch_report_csv,
    export_batch_report_json,
    run_batch_clean,
)
from app.engine.metadata_cleaner import CleanOptions
from app.ui.context import AppContext
from app.ui.widgets import ModernCard, PageHeader
from app.utils.file_handler import collect_supported_images


class _BatchWorker(QThread):
    item_done = Signal(int, int, object)
    finished_summary = Signal(object)

    def __init__(
        self,
        files: list[Path],
        options: CleanOptions,
        ctx: AppContext,
        cancel_event: threading.Event,
    ) -> None:
        super().__init__()
        self.files = files
        self.options = options
        self.ctx = ctx
        self.cancel_event = cancel_event

    def run(self) -> None:
        summary = run_batch_clean(
            input_paths=self.files,
            base_options=self.options,
            history_db=self.ctx.db,
            cancel_event=self.cancel_event,
            progress_callback=lambda idx, total, item: self.item_done.emit(idx, total, item),
        )
        self.finished_summary.emit(summary)


class BatchProcessorPage(QWidget):
    """Multi-file and folder batch metadata cleaner running off the UI thread."""

    def __init__(self, ctx: AppContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._queued_files: list[Path] = []
        self._row_map: dict[Path, int] = {}
        self._last_summary: Optional[BatchSummary] = None
        self._worker: Optional[_BatchWorker] = None
        self._cancel_event = threading.Event()
        self._output_dir: Optional[Path] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Batch Processor",
            "Process folders or hundreds of images in the background without overwriting originals.",
        )
        root.addWidget(header)

        # Selection & controls card
        ctrl_card = ModernCard("Queue & Options")
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.add_files_btn = QPushButton("Select Images")
        self.add_files_btn.setObjectName("SecondaryButton")
        self.add_files_btn.clicked.connect(self._select_files)

        self.add_folder_btn = QPushButton("Select Folder")
        self.add_folder_btn.setObjectName("SecondaryButton")
        self.add_folder_btn.clicked.connect(self._select_folder)

        self.out_dir_btn = QPushButton("Set Output Folder")
        self.out_dir_btn.setObjectName("SecondaryButton")
        self.out_dir_btn.clicked.connect(self._select_output_folder)

        self.clear_btn = QPushButton("Clear List")
        self.clear_btn.setObjectName("SecondaryButton")
        self.clear_btn.clicked.connect(self._clear_queue)

        btn_row.addWidget(self.add_files_btn)
        btn_row.addWidget(self.add_folder_btn)
        btn_row.addWidget(self.out_dir_btn)
        btn_row.addWidget(self.clear_btn)
        btn_row.addStretch()
        ctrl_card.content_layout.addLayout(btn_row)

        opt_row = QHBoxLayout()
        opt_row.setSpacing(16)
        self.backup_chk = QCheckBox("Create backups")
        self.backup_chk.setChecked(self.ctx.db.get_bool_setting("auto_backup", True))
        self.preserve_icc_chk = QCheckBox("Preserve color profiles (ICC)")
        self.preserve_icc_chk.setChecked(
            self.ctx.db.get_bool_setting("preserve_color_profile", True)
        )
        self.strip_c2pa_chk = QCheckBox("Allow stripping C2PA credentials (unchecked = skip protected)")
        self.strip_c2pa_chk.setChecked(False)
        opt_row.addWidget(self.backup_chk)
        opt_row.addWidget(self.preserve_icc_chk)
        opt_row.addWidget(self.strip_c2pa_chk)
        opt_row.addStretch()
        ctrl_card.content_layout.addLayout(opt_row)

        self.out_dir_lbl = QLabel("Output destination: <source folder>/MetaClean_Output (originals never overwritten)")
        self.out_dir_lbl.setObjectName("MutedText")
        ctrl_card.content_layout.addWidget(self.out_dir_lbl)

        run_row = QHBoxLayout()
        run_row.setSpacing(8)
        self.start_btn = QPushButton("Start Batch Cleaning")
        self.start_btn.setObjectName("PrimaryButton")
        self.start_btn.clicked.connect(self._start_batch)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("DangerButton")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_batch)

        self.retry_btn = QPushButton("Retry Failed Files")
        self.retry_btn.setObjectName("SecondaryButton")
        self.retry_btn.setEnabled(False)
        self.retry_btn.clicked.connect(self._retry_failed)

        self.export_csv_btn = QPushButton("Export Report (CSV)")
        self.export_csv_btn.setObjectName("SecondaryButton")
        self.export_csv_btn.setEnabled(False)
        self.export_csv_btn.clicked.connect(self._export_csv)

        self.export_json_btn = QPushButton("Export Report (JSON)")
        self.export_json_btn.setObjectName("SecondaryButton")
        self.export_json_btn.setEnabled(False)
        self.export_json_btn.clicked.connect(self._export_json)

        run_row.addWidget(self.start_btn)
        run_row.addWidget(self.cancel_btn)
        run_row.addWidget(self.retry_btn)
        run_row.addStretch()
        run_row.addWidget(self.export_csv_btn)
        run_row.addWidget(self.export_json_btn)
        ctrl_card.content_layout.addLayout(run_row)

        self.progress = QProgressBar()
        self.progress.setValue(0)
        ctrl_card.content_layout.addWidget(self.progress)

        self.summary_lbl = QLabel("Queued: 0 files")
        self.summary_lbl.setObjectName("MutedText")
        ctrl_card.content_layout.addWidget(self.summary_lbl)
        root.addWidget(ctrl_card)

        # File status table
        tbl_card = ModernCard("File Status")
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["Filename", "Status", "Detected", "Removed", "Remaining", "Details"]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        tbl_card.content_layout.addWidget(self.table)
        root.addWidget(tbl_card, stretch=1)

    def _select_files(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Images for Batch Processing",
            "",
            "All Files (*);;Images (*.jpg *.jpeg *.png *.webp)",
        )
        if paths:
            self._append_files([Path(p) for p in paths])

    def _select_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Folder to Process")
        if folder:
            recursive = self.ctx.db.get_bool_setting("batch_recursive", True)
            supported, skipped = collect_supported_images(Path(folder), recursive=recursive)
            # Include both supported & skipped so unsupported files are visibly reported as Skipped
            self._append_files(supported + skipped)

    def _select_output_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Output Directory")
        if folder:
            self._output_dir = Path(folder)
            self.out_dir_lbl.setText(f"Output destination: {self._output_dir}")

    def _append_files(self, paths: list[Path]) -> None:
        existing = set(self._queued_files)
        for p in paths:
            if p not in existing:
                self._queued_files.append(p)
                existing.add(p)
        self._rebuild_table()

    def _clear_queue(self) -> None:
        self._queued_files.clear()
        self._last_summary = None
        self.progress.setValue(0)
        self.retry_btn.setEnabled(False)
        self.export_csv_btn.setEnabled(False)
        self.export_json_btn.setEnabled(False)
        self._rebuild_table()

    def _rebuild_table(self) -> None:
        self._row_map.clear()
        self.table.setRowCount(len(self._queued_files))
        for idx, p in enumerate(self._queued_files):
            self._row_map[p] = idx
            self.table.setItem(idx, 0, QTableWidgetItem(p.name))
            self.table.setItem(idx, 1, QTableWidgetItem("Pending"))
            self.table.setItem(idx, 2, QTableWidgetItem("—"))
            self.table.setItem(idx, 3, QTableWidgetItem("—"))
            self.table.setItem(idx, 4, QTableWidgetItem("—"))
            self.table.setItem(idx, 5, QTableWidgetItem(str(p)))
        self.summary_lbl.setText(f"Queued: {len(self._queued_files)} file(s)")

    def _start_batch(self, subset: Optional[list[Path]] = None) -> None:
        targets = subset if subset is not None else list(self._queued_files)
        if not targets:
            QMessageBox.information(self, "Empty Queue", "Add images or a folder first.")
            return

        self._cancel_event.clear()
        self.progress.setMaximum(len(targets))
        self.progress.setValue(0)
        self.start_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.retry_btn.setEnabled(False)

        backup_dir_str = self.ctx.db.get_setting("backup_dir", "")
        default_out = self.ctx.db.get_setting("default_output_dir", "")
        out_dir = self._output_dir or (Path(default_out) if default_out else None)

        opts = CleanOptions(
            preserve_color_profile=self.preserve_icc_chk.isChecked(),
            create_backup=self.backup_chk.isChecked(),
            backup_dir=Path(backup_dir_str) if backup_dir_str else None,
            output_dir=out_dir,
            allow_c2pa_removal=self.strip_c2pa_chk.isChecked(),
            custom_exiftool_path=self.ctx.get_exiftool_path(),
            max_file_size_mb=self.ctx.get_max_file_size_mb(),
            max_pixels=self.ctx.get_max_pixels(),
        )

        self._worker = _BatchWorker(targets, opts, self.ctx, self._cancel_event)
        self._worker.item_done.connect(self._on_item_done)
        self._worker.finished_summary.connect(self._on_batch_finished)
        self._worker.start()

    def _cancel_batch(self) -> None:
        self._cancel_event.set()
        self.cancel_btn.setEnabled(False)
        self.summary_lbl.setText("Cancelling batch job...")

    def _on_item_done(self, idx: int, total: int, item: BatchItemResult) -> None:
        self.progress.setValue(idx)
        row = self._row_map.get(item.source_path)
        if row is not None:
            self.table.setItem(row, 1, QTableWidgetItem(item.status))
            self.table.setItem(row, 2, QTableWidgetItem(str(item.detected_fields)))
            self.table.setItem(row, 3, QTableWidgetItem(str(item.removed_fields)))
            self.table.setItem(row, 4, QTableWidgetItem(str(item.remaining_fields)))
            self.table.setItem(row, 5, QTableWidgetItem(item.message))
        self.summary_lbl.setText(f"Processing {idx}/{total}: {item.source_path.name} ({item.status})")

    def _on_batch_finished(self, summary: BatchSummary) -> None:
        self._last_summary = summary
        self.start_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.retry_btn.setEnabled(summary.failed_count > 0)
        self.export_csv_btn.setEnabled(True)
        self.export_json_btn.setEnabled(True)
        state = "Cancelled" if summary.cancelled else "Completed"
        self.summary_lbl.setText(
            f"{state} — Verified: {summary.verified_count} | Skipped: {summary.skipped_count} | "
            f"Failed: {summary.failed_count} | Total: {summary.total_files}"
        )
        self.ctx.history_updated.emit()

    def _retry_failed(self) -> None:
        if self._last_summary is None:
            return
        failed_paths = [
            item.source_path
            for item in self._last_summary.items
            if item.status == "Failed"
        ]
        if failed_paths:
            self._start_batch(subset=failed_paths)

    def _export_csv(self) -> None:
        if self._last_summary is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Batch Report (CSV)", "metaclean_batch_report.csv", "CSV (*.csv)"
        )
        if path:
            export_batch_report_csv(self._last_summary, Path(path))
            QMessageBox.information(self, "Report Exported", f"Saved CSV report to:\n{path}")

    def _export_json(self) -> None:
        if self._last_summary is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Batch Report (JSON)", "metaclean_batch_report.json", "JSON (*.json)"
        )
        if path:
            export_batch_report_json(self._last_summary, Path(path))
            QMessageBox.information(self, "Report Exported", f"Saved JSON report to:\n{path}")
