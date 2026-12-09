"""Image Analyzer page: searchable categorized metadata viewer, thumbnail & ICC preview."""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.engine.metadata_reader import MetadataReport
from app.ui.context import AppContext
from app.ui.widgets import ImageDropZone, ModernCard, PageHeader
from app.utils.file_handler import format_file_size


class AnalyzerPage(QWidget):
    """Deep inspection of EXIF, XMP, IPTC, GPS, color profile, thumbnail, and PNG text."""

    def __init__(self, ctx: AppContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._report: Optional[MetadataReport] = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Image Analyzer",
            "Inspect EXIF, XMP, IPTC, GPS coordinates, color profiles, thumbnails, and raw metadata.",
        )
        send_clean_btn = QPushButton("Send to Metadata Cleaner")
        send_clean_btn.setObjectName("PrimaryButton")
        send_clean_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        send_clean_btn.clicked.connect(lambda: self.ctx.navigate_requested.emit("cleaner"))
        header.actions_layout.addWidget(send_clean_btn)
        root.addWidget(header)

        self.drop_zone = ImageDropZone(
            prompt_text="Drop JPEG, PNG, or WebP to inspect all metadata containers",
            button_text="Open Image",
        )
        self.drop_zone.file_dropped.connect(self.ctx.load_source_image)
        self.drop_zone.browse_clicked.connect(self._browse_image)
        root.addWidget(self.drop_zone)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left column: Preview + Summary + Embedded Thumbnail
        left_panel = QWidget()
        left_col = QVBoxLayout(left_panel)
        left_col.setContentsMargins(0, 0, 8, 0)
        left_col.setSpacing(12)

        preview_card = ModernCard("Image Summary & Preview")
        self.preview_lbl = QLabel("No image loaded")
        self.preview_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_lbl.setMinimumHeight(180)
        self.preview_lbl.setStyleSheet(
            "background-color: #071226; border: 1px solid #1c3663; border-radius: 8px; color: #8ea6cb;"
        )
        preview_card.content_layout.addWidget(self.preview_lbl)

        self.info_grid = QGridLayout()
        self.info_grid.setSpacing(6)
        self._info_labels: dict[str, QLabel] = {}
        fields = [
            ("Format", "format"),
            ("Dimensions", "dims"),
            ("File Size", "size"),
            ("Color Profile", "icc"),
            ("Camera / Device", "device"),
            ("Date Taken", "date"),
            ("Editing Software", "software"),
            ("GPS Coordinates", "gps"),
            ("ExifTool Engine", "exiftool"),
        ]
        for idx, (label_text, key) in enumerate(fields):
            k_lbl = QLabel(f"{label_text}:")
            k_lbl.setObjectName("MutedText")
            v_lbl = QLabel("—")
            v_lbl.setWordWrap(True)
            v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._info_labels[key] = v_lbl
            self.info_grid.addWidget(k_lbl, idx, 0, Qt.AlignmentFlag.AlignTop)
            self.info_grid.addWidget(v_lbl, idx, 1)
        preview_card.content_layout.addLayout(self.info_grid)
        left_col.addWidget(preview_card)

        thumb_card = ModernCard("Embedded Thumbnail")
        self.thumb_status = QLabel("No embedded thumbnail detected.")
        self.thumb_status.setObjectName("MutedText")
        self.thumb_status.setWordWrap(True)
        thumb_card.content_layout.addWidget(self.thumb_status)
        self.thumb_preview = QLabel()
        self.thumb_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_preview.setMaximumHeight(110)
        self.thumb_preview.setVisible(False)
        thumb_card.content_layout.addWidget(self.thumb_preview)
        left_col.addWidget(thumb_card)
        left_col.addStretch()

        # Right column: Searchable categorized metadata viewer
        right_card = ModernCard("Categorized Metadata Fields")
        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search tag name, group, or raw value...")
        self.search_input.textChanged.connect(self._populate_tree)
        filter_row.addWidget(self.search_input, stretch=1)

        self.cat_combo = QComboBox()
        self.cat_combo.addItem("All Categories")
        self.cat_combo.currentTextChanged.connect(self._populate_tree)
        filter_row.addWidget(self.cat_combo)

        self.count_lbl = QLabel("0 fields")
        self.count_lbl.setObjectName("MutedText")
        filter_row.addWidget(self.count_lbl)
        right_card.content_layout.addLayout(filter_row)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Category / Tag", "Value (Raw / Decoded)", "Group", "Source"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setRootIsDecorated(True)
        t_hdr = self.tree.header()
        t_hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        t_hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        t_hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        t_hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        right_card.content_layout.addWidget(self.tree, stretch=1)

        splitter.addWidget(left_panel)
        splitter.addWidget(right_card)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 5)
        root.addWidget(splitter, stretch=1)

        self.ctx.source_image_loaded.connect(self.display_report)

    def _browse_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Image for Analysis",
            "",
            "Images (*.jpg *.jpeg *.png *.webp);;All Files (*)",
        )
        if path:
            self.ctx.load_source_image(path)

    def display_report(self, report: MetadataReport) -> None:
        self._report = report
        if report.error_message:
            self.preview_lbl.setPixmap(QPixmap())
            self.preview_lbl.setText(f"Error: {report.error_message}")
            self.tree.clear()
            self.count_lbl.setText("0 fields")
            return

        pix = QPixmap(str(report.path))
        if not pix.isNull():
            scaled = pix.scaled(300, 175, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.preview_lbl.setPixmap(scaled)
        else:
            self.preview_lbl.setText("Preview unavailable")

        self._info_labels["format"].setText(
            f"{report.image_format} ({report.color_mode})"
            + (" · Alpha" if report.has_transparency else "")
        )
        self._info_labels["dims"].setText(f"{report.width} × {report.height} px")
        self._info_labels["size"].setText(
            f"{format_file_size(report.file_size)} ({report.file_size:,} bytes)"
        )
        self._info_labels["icc"].setText(
            report.color_profile_name if report.has_icc_profile else "None embedded"
        )
        self._info_labels["device"].setText(report.device_info or "Not present")
        self._info_labels["date"].setText(report.date_taken or "Not present")
        self._info_labels["software"].setText(report.editing_software or "Not present")
        self._info_labels["gps"].setText(report.gps_display or "None detected")
        self._info_labels["exiftool"].setText(
            f"Active (v{report.exiftool_version})"
            if report.exiftool_used
            else "Fallback mode (ExifTool not installed)"
        )

        if report.has_thumbnail and report.thumbnail_bytes:
            t_pix = QPixmap()
            t_pix.loadFromData(report.thumbnail_bytes)
            if not t_pix.isNull():
                self.thumb_preview.setPixmap(
                    t_pix.scaled(160, 100, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
                self.thumb_preview.setVisible(True)
            else:
                self.thumb_preview.setVisible(False)
            self.thumb_status.setText(
                f"Embedded EXIF thumbnail detected ({report.thumbnail_dimensions}, {len(report.thumbnail_bytes):,} bytes)."
            )
        else:
            self.thumb_preview.setVisible(False)
            self.thumb_status.setText("No embedded thumbnail detected.")

        self.cat_combo.blockSignals(True)
        self.cat_combo.clear()
        self.cat_combo.addItem("All Categories")
        for cat in sorted(report.category_counts().keys()):
            self.cat_combo.addItem(cat)
        self.cat_combo.blockSignals(False)

        self._populate_tree()

    def _populate_tree(self) -> None:
        self.tree.clear()
        if self._report is None or self._report.error_message:
            self.count_lbl.setText("0 fields")
            return

        query = self.search_input.text().strip().lower()
        cat_filter = self.cat_combo.currentText()
        grouped = self._report.fields_by_category()

        visible_count = 0
        for category, items in sorted(grouped.items()):
            if cat_filter != "All Categories" and category != cat_filter:
                continue
            matching = [
                f
                for f in items
                if not query
                or query in f.key.lower()
                or query in f.value.lower()
                or query in f.group.lower()
                or query in f.category.lower()
            ]
            if not matching:
                continue

            cat_node = QTreeWidgetItem([f"{category} ({len(matching)})", "", "", ""])
            cat_node.setForeground(0, Qt.GlobalColor.white)
            font = cat_node.font(0)
            font.setBold(True)
            cat_node.setFont(0, font)

            for fld in matching:
                child = QTreeWidgetItem([fld.key, fld.value, fld.group, fld.source])
                cat_node.addChild(child)
                visible_count += 1

            self.tree.addTopLevelItem(cat_node)
            cat_node.setExpanded(True)

        self.count_lbl.setText(f"{visible_count} field(s)")
