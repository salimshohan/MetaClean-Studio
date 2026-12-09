"""Metadata Inspector (AI Metadata Signals) page."""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.engine.ai_inspector import AIInspectionReport, AISignalItem, inspect_ai_metadata
from app.engine.metadata_reader import MetadataReport
from app.ui.context import AppContext
from app.ui.widgets import ModernCard, PageHeader


class InspectorPage(QWidget):
    """Inspects AI-related metadata tags while clearly distinguishing scope and limits."""

    def __init__(self, ctx: AppContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.ctx = ctx

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Metadata Inspector (AI Signals)",
            "Inspects DigitalSourceType, trainedAlgorithmicMedia, generator software, XMP AI tags, and C2PA actions.",
        )
        load_btn = QPushButton("Select Image")
        load_btn.setObjectName("PrimaryButton")
        load_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        load_btn.clicked.connect(self._browse_image)
        header.actions_layout.addWidget(load_btn)
        root.addWidget(header)

        # Mandatory scientific honesty banner
        banner = QFrame()
        banner.setObjectName("AlertBannerWarning")
        b_lay = QVBoxLayout(banner)
        b_lay.setContentsMargins(14, 10, 14, 10)
        b_title = QLabel("Important Scope & Scientific Accuracy Notice")
        b_title.setStyleSheet("font-weight: 700; color: #ffb36b;")
        b_desc = QLabel(
            "Metadata analysis only inspects embedded declarations and tool tags. "
            "It cannot reliably determine whether an image is AI-generated, and removing "
            "metadata does NOT defeat pixel-based AI detectors or invisible watermarks."
        )
        b_desc.setWordWrap(True)
        b_lay.addWidget(b_title)
        b_lay.addWidget(b_desc)
        root.addWidget(banner)

        self.file_lbl = QLabel("Active image: None loaded")
        self.file_lbl.setObjectName("MutedText")
        root.addWidget(self.file_lbl)

        self.table_found = self._make_section_card(
            "1. AI-Related Metadata Found", root
        )
        self.table_not_found = self._make_section_card(
            "2. AI-Related Metadata Not Found", root
        )
        self.table_unknown = self._make_section_card(
            "3. Unknown or Unsupported Signals", root
        )

        self.ctx.source_image_loaded.connect(self._on_source_loaded)
        self.ctx.c2pa_loaded.connect(self._on_c2pa_loaded)

    def _on_c2pa_loaded(self, _c2pa) -> None:
        if self.ctx.active_metadata is not None:
            self._on_source_loaded(self.ctx.active_metadata)

    def _make_section_card(self, title: str, parent_layout: QVBoxLayout) -> QTableWidget:
        card = ModernCard(title)
        table = QTableWidget(0, 4)
        table.setHorizontalHeaderLabels(["Signal", "Source", "Observed Value", "Explanation"])
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        hdr = table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        card.content_layout.addWidget(table)
        parent_layout.addWidget(card, stretch=1)
        return table

    def _browse_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Image for AI Metadata Inspection",
            "",
            "Images (*.jpg *.jpeg *.png *.webp);;All Files (*)",
        )
        if path:
            self.ctx.load_source_image(path)

    def _on_source_loaded(self, report: MetadataReport) -> None:
        ai_report = inspect_ai_metadata(
            report.path,
            metadata_report=report,
            c2pa_report=self.ctx.active_c2pa,
            custom_exiftool_path=self.ctx.get_exiftool_path(),
            custom_c2patool_path=self.ctx.get_c2patool_path(),
        )
        self.display_ai_report(ai_report)

    def _fill_table(self, table: QTableWidget, items: list[AISignalItem], empty_msg: str) -> None:
        if not items:
            table.setRowCount(1)
            table.setItem(0, 0, QTableWidgetItem("None"))
            table.setItem(0, 1, QTableWidgetItem("—"))
            table.setItem(0, 2, QTableWidgetItem("—"))
            table.setItem(0, 3, QTableWidgetItem(empty_msg))
            return
        table.setRowCount(len(items))
        for idx, item in enumerate(items):
            table.setItem(idx, 0, QTableWidgetItem(item.signal_name))
            table.setItem(idx, 1, QTableWidgetItem(item.source))
            table.setItem(idx, 2, QTableWidgetItem(item.value))
            table.setItem(idx, 3, QTableWidgetItem(item.detail))

    def display_ai_report(self, report: AIInspectionReport) -> None:
        self.file_lbl.setText(
            f"Active image: {report.path.name}  |  C2PA Status: {report.c2pa_status}"
        )
        self._fill_table(
            self.table_found,
            report.found_signals,
            "No explicit AI-related declarations were found in inspected metadata.",
        )
        self._fill_table(
            self.table_not_found,
            report.not_found_signals,
            "All checked AI metadata fields were present.",
        )
        self._fill_table(
            self.table_unknown,
            report.unknown_or_unsupported,
            "No unknown or unsupported gaps reported.",
        )
