"""Metadata Cleaner page: granular category removal, backup control, and verified output."""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.constants import CLEANABLE_CATEGORIES
from app.engine.metadata_cleaner import CleanOptions, clean_image_metadata
from app.engine.metadata_reader import MetadataReport
from app.engine.verification import verify_processed_image
from app.ui.context import AppContext
from app.ui.widgets import ModernCard, PageHeader
from app.utils.file_handler import build_safe_output_path


class CleanerPage(QWidget):
    """Privacy-oriented granular metadata cleaner with automatic post-export verification."""

    def __init__(self, ctx: AppContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._checkboxes: dict[str, QCheckBox] = {}
        self._last_output: Optional[Path] = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Metadata Cleaner",
            "Select metadata categories to remove while preserving visual quality, dimensions, and original files.",
        )
        pick_btn = QPushButton("Select Image")
        pick_btn.setObjectName("SecondaryButton")
        pick_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        pick_btn.clicked.connect(self._browse_image)
        header.actions_layout.addWidget(pick_btn)

        self.compare_btn = QPushButton("View Before && After")
        self.compare_btn.setObjectName("SecondaryButton")
        self.compare_btn.setEnabled(False)
        self.compare_btn.clicked.connect(lambda: self.ctx.navigate_requested.emit("comparison"))
        header.actions_layout.addWidget(self.compare_btn)
        root.addWidget(header)

        # Active source summary card
        src_card = ModernCard("Target Image")
        self.src_label = QLabel("No image loaded. Select an image or load one from Dashboard / Analyzer.")
        self.src_label.setWordWrap(True)
        src_card.content_layout.addWidget(self.src_label)
        self.counts_label = QLabel("")
        self.counts_label.setObjectName("MutedText")
        self.counts_label.setWordWrap(True)
        src_card.content_layout.addWidget(self.counts_label)
        root.addWidget(src_card)

        # C2PA protection banner (visible when C2PA container detected)
        self.c2pa_banner = QFrame()
        self.c2pa_banner.setObjectName("AlertBannerWarning")
        cb_lay = QVBoxLayout(self.c2pa_banner)
        cb_lay.setContentsMargins(14, 10, 14, 10)
        cb_title = QLabel("C2PA Content Credentials Detected")
        cb_title.setStyleSheet("font-weight: 700; color: #ffb36b;")
        cb_desc = QLabel(
            "This file contains embedded C2PA provenance metadata. MetaClean Studio will NOT "
            "silently strip or invalidate provenance credentials. Inspect them in C2PA Inspector "
            "or explicitly confirm below if you wish to discard provenance data."
        )
        cb_desc.setWordWrap(True)
        self.allow_c2pa_chk = QCheckBox(
            "I understand and explicitly allow removing/invalidating C2PA provenance credentials"
        )
        cb_lay.addWidget(cb_title)
        cb_lay.addWidget(cb_desc)
        cb_lay.addWidget(self.allow_c2pa_chk)
        self.c2pa_banner.setVisible(False)
        root.addWidget(self.c2pa_banner)

        # Granular category checkboxes
        cat_card = ModernCard("Metadata Categories to Remove")
        top_btns = QHBoxLayout()
        sel_all_btn = QPushButton("Select All Supported")
        sel_all_btn.setObjectName("SecondaryButton")
        sel_all_btn.clicked.connect(lambda: self._set_all_categories(True))
        sel_none_btn = QPushButton("Clear Selection")
        sel_none_btn.setObjectName("SecondaryButton")
        sel_none_btn.clicked.connect(lambda: self._set_all_categories(False))
        privacy_preset_btn = QPushButton("Privacy Preset (GPS + Device + Software + Thumb)")
        privacy_preset_btn.setObjectName("SecondaryButton")
        privacy_preset_btn.clicked.connect(self._apply_privacy_preset)
        top_btns.addWidget(sel_all_btn)
        top_btns.addWidget(sel_none_btn)
        top_btns.addWidget(privacy_preset_btn)
        top_btns.addStretch()
        cat_card.content_layout.addLayout(top_btns)

        grid = QGridLayout()
        grid.setSpacing(10)
        for idx, (cat_key, cat_title, cat_desc) in enumerate(CLEANABLE_CATEGORIES):
            chk = QCheckBox(cat_title)
            chk.setChecked(True)
            chk.setStyleSheet("font-weight: 600;")
            desc = QLabel(cat_desc)
            desc.setObjectName("MutedText")
            desc.setWordWrap(True)
            box = QVBoxLayout()
            box.setSpacing(2)
            box.addWidget(chk)
            box.addWidget(desc)
            cell = QWidget()
            cell.setLayout(box)
            grid.addWidget(cell, idx // 2, idx % 2)
            self._checkboxes[cat_key] = chk
        cat_card.content_layout.addLayout(grid)
        root.addWidget(cat_card)

        # Output & safety options
        opt_card = ModernCard("Safety & Export Options")
        self.preserve_icc_chk = QCheckBox(
            "Preserve embedded ICC color profile (recommended for accurate colors)"
        )
        self.preserve_icc_chk.setChecked(
            self.ctx.db.get_bool_setting("preserve_color_profile", True)
        )
        self.backup_chk = QCheckBox(
            "Create automatic timestamped backup of the original file before processing"
        )
        self.backup_chk.setChecked(self.ctx.db.get_bool_setting("auto_backup", True))
        opt_card.content_layout.addWidget(self.preserve_icc_chk)
        opt_card.content_layout.addWidget(self.backup_chk)

        action_row = QHBoxLayout()
        action_row.setSpacing(10)
        self.clean_selected_btn = QPushButton("Clean Selected Metadata (Save as New File)")
        self.clean_selected_btn.setObjectName("PrimaryButton")
        self.clean_selected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clean_selected_btn.clicked.connect(lambda: self._run_clean(all_supported=False))

        self.clean_all_btn = QPushButton("Clean All Supported Metadata (Save as New File)")
        self.clean_all_btn.setObjectName("SecondaryButton")
        self.clean_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clean_all_btn.clicked.connect(lambda: self._run_clean(all_supported=True))

        action_row.addWidget(self.clean_selected_btn)
        action_row.addWidget(self.clean_all_btn)
        action_row.addStretch()
        opt_card.content_layout.addLayout(action_row)
        root.addWidget(opt_card)

        # Verification report box
        report_card = ModernCard("Post-Export Verification Report")
        self.report_box = QTextEdit()
        self.report_box.setReadOnly(True)
        self.report_box.setMinimumHeight(170)
        self.report_box.setPlaceholderText(
            "Verification details (removed fields, remaining fields, dimensions, format, size) will appear here after cleaning."
        )
        report_card.content_layout.addWidget(self.report_box)
        root.addWidget(report_card)

        root.addStretch()
        scroll.setWidget(container)
        outer.addWidget(scroll)

        self.ctx.source_image_loaded.connect(self._on_source_loaded)

    def _browse_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Image to Clean",
            "",
            "Images (*.jpg *.jpeg *.png *.webp);;All Files (*)",
        )
        if path:
            self.ctx.load_source_image(path)

    def _set_all_categories(self, checked: bool) -> None:
        for chk in self._checkboxes.values():
            chk.setChecked(checked)

    def _apply_privacy_preset(self) -> None:
        privacy = {"gps", "software", "thumbnail", "xmp", "iptc", "comments"}
        for key, chk in self._checkboxes.items():
            chk.setChecked(key in privacy)

    def _on_source_loaded(self, report: MetadataReport) -> None:
        if report.error_message:
            self.src_label.setText(f"Error loading image: {report.error_message}")
            self.counts_label.setText("")
            self.c2pa_banner.setVisible(False)
            return
        self.src_label.setText(f"Source: {report.path}")
        cat_counts = report.category_counts()
        summary_parts = [f"{k}: {v}" for k, v in sorted(cat_counts.items())]
        self.counts_label.setText(
            f"Format: {report.image_format} | {report.width}×{report.height} px | "
            f"{report.total_fields} metadata field(s) detected"
            + (f" ({', '.join(summary_parts)})" if summary_parts else "")
        )
        self.c2pa_banner.setVisible(report.has_c2pa_container)
        self.allow_c2pa_chk.setChecked(False)

    def _run_clean(self, all_supported: bool) -> None:
        if self.ctx.active_source_path is None:
            QMessageBox.information(self, "No Image Loaded", "Please select an image first.")
            return

        if all_supported:
            cats = {key for key, _, _ in CLEANABLE_CATEGORIES}
        else:
            cats = {key for key, chk in self._checkboxes.items() if chk.isChecked()}
            if not cats:
                QMessageBox.warning(
                    self,
                    "No Categories Selected",
                    "Select at least one metadata category to remove.",
                )
                return

        src = self.ctx.active_source_path
        default_out_dir = self.ctx.db.get_setting("default_output_dir", "")
        suggested_dir = Path(default_out_dir) if default_out_dir else src.parent
        suggested_path = build_safe_output_path(src, output_dir=suggested_dir, suffix="_cleaned")

        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Cleaned Image As (Original Preserved)",
            str(suggested_path),
            f"Image (*{src.suffix.lower()});;All Files (*)",
        )
        if not save_path:
            return

        backup_dir_str = self.ctx.db.get_setting("backup_dir", "")
        opts = CleanOptions(
            categories=cats,
            preserve_color_profile=self.preserve_icc_chk.isChecked(),
            create_backup=self.backup_chk.isChecked(),
            backup_dir=Path(backup_dir_str) if backup_dir_str else None,
            output_path=Path(save_path),
            allow_c2pa_removal=self.allow_c2pa_chk.isChecked(),
            allow_overwrite_original=False,
            custom_exiftool_path=self.ctx.get_exiftool_path(),
            max_file_size_mb=self.ctx.get_max_file_size_mb(),
            max_pixels=self.ctx.get_max_pixels(),
        )

        res = clean_image_metadata(src, opts)
        if res.c2pa_blocked:
            QMessageBox.warning(self, "C2PA Provenance Protection", res.c2pa_warning)
            return

        if not res.success or res.output_path is None:
            self.ctx.db.add_record(
                filename=src.name,
                original_path=str(src),
                output_path=str(save_path),
                operation_type="Clean All Supported" if all_supported else "Clean Selected",
                detected_metadata_count=res.before_report.total_fields if res.before_report else 0,
                removed_metadata_count=0,
                remaining_metadata_count=res.before_report.total_fields if res.before_report else 0,
                status="Failed",
                notes=res.error_message,
            )
            self.ctx.history_updated.emit()
            QMessageBox.critical(self, "Cleaning Failed", res.error_message)
            return

        verification = verify_processed_image(
            original_path=src,
            output_path=res.output_path,
            requested_removed_categories=cats,
            before_report=res.before_report,
            custom_exiftool_path=self.ctx.get_exiftool_path(),
        )

        op_name = "Clean All Supported" if all_supported else "Clean Selected"
        self.ctx.db.add_record(
            filename=src.name,
            original_path=str(src),
            output_path=str(res.output_path),
            operation_type=op_name,
            detected_metadata_count=verification.original_field_count,
            removed_metadata_count=len(verification.removed_fields),
            remaining_metadata_count=verification.remaining_field_count,
            status=verification.status_label,
            notes=verification.summary,
        )

        lines = [
            f"Status: {verification.status_label}",
            f"Original File: {verification.original_path}",
            f"Output File: {verification.output_path}",
            f"Backup File: {res.backup_path or 'Not created'}",
            f"Dimensions: {verification.original_dimensions[0]}x{verification.original_dimensions[1]} -> "
            f"{verification.output_dimensions[0]}x{verification.output_dimensions[1]} "
            f"({'Preserved' if verification.dimensions_preserved else 'Changed'})",
            f"Format & Size: {verification.original_format} ({verification.original_size_bytes:,} B) -> "
            f"{verification.output_format} ({verification.output_size_bytes:,} B)",
            f"Fields Removed: {len(verification.removed_fields)} | Remaining: {verification.remaining_field_count} | "
            f"Unsupported: {len(verification.unsupported_fields)}",
            "",
            "Removed Fields:",
        ]
        for f in verification.removed_fields[:50]:
            lines.append(f"  - [{f.category}] {f.key}: {f.value[:100]}")
        if len(verification.removed_fields) > 50:
            lines.append(f"  ... and {len(verification.removed_fields) - 50} more.")

        if verification.remaining_fields:
            lines.append("")
            lines.append("Remaining Fields:")
            for f in verification.remaining_fields[:50]:
                lines.append(f"  * [{f.category}] {f.key}: {f.value[:100]}")

        self.report_box.setPlainText("\n".join(lines))
        self._last_output = res.output_path
        self.compare_btn.setEnabled(True)
        self.ctx.notify_processed(res.output_path, verification)
