"""Processing History page backed by SQLite."""

import csv
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.database.history import HistoryRecord
from app.ui.context import AppContext
from app.ui.widgets import ModernCard, PageHeader


class HistoryPage(QWidget):
    """Displays and manages persistent SQLite processing history records."""

    def __init__(self, ctx: AppContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._records: list[HistoryRecord] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Processing History",
            "Persistent offline SQLite log of processed files, metadata counts, and verification status.",
        )
        export_btn = QPushButton("Export CSV")
        export_btn.setObjectName("SecondaryButton")
        export_btn.clicked.connect(self._export_csv)
        del_sel_btn = QPushButton("Delete Selected")
        del_sel_btn.setObjectName("SecondaryButton")
        del_sel_btn.clicked.connect(self._delete_selected)
        clear_btn = QPushButton("Clear All History")
        clear_btn.setObjectName("DangerButton")
        clear_btn.clicked.connect(self._clear_all)
        header.actions_layout.addWidget(export_btn)
        header.actions_layout.addWidget(del_sel_btn)
        header.actions_layout.addWidget(clear_btn)
        root.addWidget(header)

        filter_card = ModernCard()
        f_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search filename, original path, output path, or operation...")
        self.search_input.textChanged.connect(self.refresh_history)
        f_row.addWidget(self.search_input, stretch=1)

        self.status_combo = QComboBox()
        self.status_combo.addItems(["All", "Verified Clean", "Verified (Preserved Unselected Metadata)", "Failed", "Skipped"])
        self.status_combo.currentTextChanged.connect(self.refresh_history)
        f_row.addWidget(self.status_combo)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.setObjectName("SecondaryButton")
        refresh_btn.clicked.connect(self.refresh_history)
        f_row.addWidget(refresh_btn)
        filter_card.content_layout.addLayout(f_row)
        root.addWidget(filter_card)

        tbl_card = ModernCard("Recorded Jobs")
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            [
                "Filename",
                "Original Path",
                "Output Path",
                "Date",
                "Operation",
                "Detected",
                "Removed",
                "Remaining",
                "Status",
            ]
        )
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for col in range(3, 9):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        tbl_card.content_layout.addWidget(self.table)
        root.addWidget(tbl_card, stretch=1)

        self.ctx.history_updated.connect(self.refresh_history)
        self.refresh_history()

    def refresh_history(self) -> None:
        self._records = self.ctx.db.list_records(
            search_query=self.search_input.text(),
            status_filter=self.status_combo.currentText(),
        )
        self.table.setRowCount(len(self._records))
        for idx, rec in enumerate(self._records):
            fn_item = QTableWidgetItem(rec.filename)
            fn_item.setData(Qt.ItemDataRole.UserRole, rec.id)
            self.table.setItem(idx, 0, fn_item)
            self.table.setItem(idx, 1, QTableWidgetItem(rec.original_path))
            self.table.setItem(idx, 2, QTableWidgetItem(rec.output_path))
            self.table.setItem(idx, 3, QTableWidgetItem(rec.processed_at))
            self.table.setItem(idx, 4, QTableWidgetItem(rec.operation_type))
            self.table.setItem(idx, 5, QTableWidgetItem(str(rec.detected_metadata_count)))
            self.table.setItem(idx, 6, QTableWidgetItem(str(rec.removed_metadata_count)))
            self.table.setItem(idx, 7, QTableWidgetItem(str(rec.remaining_metadata_count)))
            self.table.setItem(idx, 8, QTableWidgetItem(rec.status))

    def _delete_selected(self) -> None:
        selected_rows = {idx.row() for idx in self.table.selectionModel().selectedRows()}
        if not selected_rows:
            QMessageBox.information(self, "No Selection", "Select one or more history rows to delete.")
            return
        ids: list[int] = []
        for r in selected_rows:
            item = self.table.item(r, 0)
            if item is not None:
                rec_id = item.data(Qt.ItemDataRole.UserRole)
                if isinstance(rec_id, int):
                    ids.append(rec_id)
        if ids:
            self.ctx.db.delete_records(ids)
            self.ctx.history_updated.emit()

    def _clear_all(self) -> None:
        reply = QMessageBox.question(
            self,
            "Clear Processing History",
            "Delete all recorded processing history entries from SQLite?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.ctx.db.clear_history()
            self.ctx.history_updated.emit()

    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Processing History", "metaclean_history.csv", "CSV (*.csv)"
        )
        if not path:
            return
        with Path(path).open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(
                [
                    "ID",
                    "Filename",
                    "Original Path",
                    "Output Path",
                    "Processed At",
                    "Operation",
                    "Detected",
                    "Removed",
                    "Remaining",
                    "Status",
                ]
            )
            for rec in self._records:
                writer.writerow(
                    [
                        rec.id,
                        rec.filename,
                        rec.original_path,
                        rec.output_path,
                        rec.processed_at,
                        rec.operation_type,
                        rec.detected_metadata_count,
                        rec.removed_metadata_count,
                        rec.remaining_metadata_count,
                        rec.status,
                    ]
                )
        QMessageBox.information(self, "Export Complete", f"Exported history to:\n{path}")
