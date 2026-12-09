"""Image Re-encoder page: format conversion, quality, resizing, transparency protection."""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.engine.image_encoder import (
    EncodeOptions,
    assess_conversion_warnings,
    reencode_image,
)
from app.engine.metadata_reader import MetadataReport
from app.ui.context import AppContext
from app.ui.widgets import ModernCard, PageHeader
from app.utils.file_handler import build_safe_output_path


class EncoderPage(QWidget):
    """Pillow-backed JPEG/PNG/WebP re-encoder with explicit transparency & lossiness guards."""

    def __init__(self, ctx: AppContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._source_format = "JPEG"
        self._has_transparency = False
        self._aspect_ratio = 1.0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Image Re-encoder",
            "Convert between JPEG, PNG, and WebP, resize safely, control quality/compression, and verify metadata export.",
        )
        pick_btn = QPushButton("Select Image")
        pick_btn.setObjectName("SecondaryButton")
        pick_btn.clicked.connect(self._browse_image)
        header.actions_layout.addWidget(pick_btn)
        root.addWidget(header)

        self.src_lbl = QLabel("Active image: None loaded")
        self.src_lbl.setObjectName("MutedText")
        root.addWidget(self.src_lbl)

        # Dynamic quality/transparency warning banner
        self.warn_banner = QFrame()
        self.warn_banner.setObjectName("AlertBannerWarning")
        wb_lay = QVBoxLayout(self.warn_banner)
        wb_lay.setContentsMargins(14, 10, 14, 10)
        self.warn_lbl = QLabel("")
        self.warn_lbl.setWordWrap(True)
        wb_lay.addWidget(self.warn_lbl)
        self.warn_banner.setVisible(False)
        root.addWidget(self.warn_banner)

        # Format & Quality Card
        fmt_card = ModernCard("Format & Compression Settings")
        grid = QGridLayout()
        grid.setSpacing(12)

        grid.addWidget(QLabel("Target Format:"), 0, 0)
        self.format_combo = QComboBox()
        self.format_combo.addItems(["JPEG", "PNG", "WEBP"])
        self.format_combo.currentTextChanged.connect(self._update_controls_and_warnings)
        grid.addWidget(self.format_combo, 0, 1)

        # JPEG Quality
        grid.addWidget(QLabel("JPEG Quality (1–100):"), 1, 0)
        jq_row = QHBoxLayout()
        self.jpeg_slider = QSlider(Qt.Orientation.Horizontal)
        self.jpeg_slider.setRange(1, 100)
        self.jpeg_slider.setValue(90)
        self.jpeg_val_lbl = QLabel("90")
        self.jpeg_slider.valueChanged.connect(
            lambda v: (self.jpeg_val_lbl.setText(str(v)), self._update_controls_and_warnings())
        )
        jq_row.addWidget(self.jpeg_slider)
        jq_row.addWidget(self.jpeg_val_lbl)
        grid.addLayout(jq_row, 1, 1)

        # WebP Quality + Lossless
        grid.addWidget(QLabel("WebP Quality (1–100):"), 2, 0)
        wq_row = QHBoxLayout()
        self.webp_slider = QSlider(Qt.Orientation.Horizontal)
        self.webp_slider.setRange(1, 100)
        self.webp_slider.setValue(90)
        self.webp_val_lbl = QLabel("90")
        self.webp_lossless_chk = QCheckBox("Lossless WebP")
        self.webp_slider.valueChanged.connect(
            lambda v: (self.webp_val_lbl.setText(str(v)), self._update_controls_and_warnings())
        )
        self.webp_lossless_chk.toggled.connect(self._update_controls_and_warnings)
        wq_row.addWidget(self.webp_slider)
        wq_row.addWidget(self.webp_val_lbl)
        wq_row.addWidget(self.webp_lossless_chk)
        grid.addLayout(wq_row, 2, 1)

        # PNG Compression
        grid.addWidget(QLabel("PNG Compression Level (0–9):"), 3, 0)
        png_row = QHBoxLayout()
        self.png_spin = QSpinBox()
        self.png_spin.setRange(0, 9)
        self.png_spin.setValue(6)
        self.png_opt_chk = QCheckBox("Optimize PNG palette/deflate")
        self.png_opt_chk.setChecked(True)
        png_row.addWidget(self.png_spin)
        png_row.addWidget(self.png_opt_chk)
        png_row.addStretch()
        grid.addLayout(png_row, 3, 1)

        fmt_card.content_layout.addLayout(grid)
        root.addWidget(fmt_card)

        # Resize & Transparency Card
        resize_card = ModernCard("Resize, Transparency & Metadata Options")
        self.resize_chk = QCheckBox("Resize image dimensions")
        self.resize_chk.toggled.connect(self._toggle_resize_inputs)
        resize_card.content_layout.addWidget(self.resize_chk)

        dim_row = QHBoxLayout()
        dim_row.addWidget(QLabel("Width:"))
        self.width_spin = QSpinBox()
        self.width_spin.setRange(1, 32000)
        self.width_spin.setValue(1920)
        self.width_spin.valueChanged.connect(self._on_width_changed)
        dim_row.addWidget(self.width_spin)

        dim_row.addWidget(QLabel("Height:"))
        self.height_spin = QSpinBox()
        self.height_spin.setRange(1, 32000)
        self.height_spin.setValue(1080)
        self.height_spin.valueChanged.connect(self._on_height_changed)
        dim_row.addWidget(self.height_spin)

        self.aspect_chk = QCheckBox("Preserve aspect ratio")
        self.aspect_chk.setChecked(True)
        dim_row.addWidget(self.aspect_chk)
        dim_row.addStretch()
        resize_card.content_layout.addLayout(dim_row)

        self.transparency_combo = QComboBox()
        self.transparency_combo.addItem(
            "Block transparent -> JPEG conversion (Recommended safe guard)", "block"
        )
        self.transparency_combo.addItem(
            "Flatten transparency onto solid white background when exporting JPEG", "flatten"
        )
        self.transparency_combo.currentIndexChanged.connect(self._update_controls_and_warnings)
        t_row = QHBoxLayout()
        t_row.addWidget(QLabel("Transparency Handling:"))
        t_row.addWidget(self.transparency_combo, stretch=1)
        resize_card.content_layout.addLayout(t_row)

        self.icc_chk = QCheckBox("Preserve embedded ICC color profile")
        self.icc_chk.setChecked(True)
        self.include_meta_chk = QCheckBox("Include original EXIF/XMP metadata in re-encoded file (unchecked = strip metadata)")
        self.include_meta_chk.setChecked(False)
        self.allow_c2pa_chk = QCheckBox("Allow invalidating/discarding C2PA credentials if present")
        self.allow_c2pa_chk.setChecked(False)

        resize_card.content_layout.addWidget(self.icc_chk)
        resize_card.content_layout.addWidget(self.include_meta_chk)
        resize_card.content_layout.addWidget(self.allow_c2pa_chk)

        self.encode_btn = QPushButton("Re-encode && Verify Output")
        self.encode_btn.setObjectName("PrimaryButton")
        self.encode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.encode_btn.clicked.connect(self._run_encode)
        resize_card.content_layout.addWidget(self.encode_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        root.addWidget(resize_card)

        # Output log card
        log_card = ModernCard("Re-encode & Verification Output")
        self.output_log = QTextEdit()
        self.output_log.setReadOnly(True)
        self.output_log.setMinimumHeight(140)
        log_card.content_layout.addWidget(self.output_log)
        root.addWidget(log_card)

        root.addStretch()
        scroll.setWidget(container)
        outer.addWidget(scroll)

        self._toggle_resize_inputs(False)
        self._update_controls_and_warnings()
        self.ctx.source_image_loaded.connect(self._on_source_loaded)

    def _browse_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Image to Re-encode",
            "",
            "Images (*.jpg *.jpeg *.png *.webp);;All Files (*)",
        )
        if path:
            self.ctx.load_source_image(path)

    def _toggle_resize_inputs(self, enabled: bool) -> None:
        self.width_spin.setEnabled(enabled)
        self.height_spin.setEnabled(enabled)
        self.aspect_chk.setEnabled(enabled)

    def _on_width_changed(self, new_w: int) -> None:
        if self.aspect_chk.isChecked() and self._aspect_ratio > 0:
            self.height_spin.blockSignals(True)
            self.height_spin.setValue(max(1, int(round(new_w / self._aspect_ratio))))
            self.height_spin.blockSignals(False)

    def _on_height_changed(self, new_h: int) -> None:
        if self.aspect_chk.isChecked() and self._aspect_ratio > 0:
            self.width_spin.blockSignals(True)
            self.width_spin.setValue(max(1, int(round(new_h * self._aspect_ratio))))
            self.width_spin.blockSignals(False)

    def _on_source_loaded(self, report: MetadataReport) -> None:
        if report.error_message:
            self.src_lbl.setText(f"Error: {report.error_message}")
            return
        self._source_format = report.image_format
        self._has_transparency = report.has_transparency
        if report.height > 0:
            self._aspect_ratio = report.width / report.height
        self.width_spin.blockSignals(True)
        self.height_spin.blockSignals(True)
        self.width_spin.setValue(max(1, report.width))
        self.height_spin.setValue(max(1, report.height))
        self.width_spin.blockSignals(False)
        self.height_spin.blockSignals(False)

        self.src_lbl.setText(
            f"Active: {report.path.name} ({report.image_format}, {report.width}×{report.height}, "
            f"{'with alpha transparency' if report.has_transparency else 'opaque'})"
        )
        self._update_controls_and_warnings()

    def _current_options(self, out_path: Optional[Path] = None) -> EncodeOptions:
        return EncodeOptions(
            target_format=self.format_combo.currentText(),
            jpeg_quality=self.jpeg_slider.value(),
            webp_quality=self.webp_slider.value(),
            webp_lossless=self.webp_lossless_chk.isChecked(),
            png_compress_level=self.png_spin.value(),
            png_optimize=self.png_opt_chk.isChecked(),
            resize_enabled=self.resize_chk.isChecked(),
            target_width=self.width_spin.value(),
            target_height=self.height_spin.value(),
            preserve_aspect_ratio=self.aspect_chk.isChecked(),
            transparency_policy=str(self.transparency_combo.currentData()),
            preserve_color_profile=self.icc_chk.isChecked(),
            include_metadata=self.include_meta_chk.isChecked(),
            allow_c2pa_removal=self.allow_c2pa_chk.isChecked(),
            create_backup=self.ctx.db.get_bool_setting("auto_backup", True),
            output_path=out_path,
            custom_exiftool_path=self.ctx.get_exiftool_path(),
            max_file_size_mb=self.ctx.get_max_file_size_mb(),
            max_pixels=self.ctx.get_max_pixels(),
        )

    def _update_controls_and_warnings(self) -> None:
        target = self.format_combo.currentText()
        self.jpeg_slider.setEnabled(target == "JPEG")
        self.webp_slider.setEnabled(target == "WEBP" and not self.webp_lossless_chk.isChecked())
        self.webp_lossless_chk.setEnabled(target == "WEBP")
        self.png_spin.setEnabled(target == "PNG")
        self.png_opt_chk.setEnabled(target == "PNG")

        warnings = assess_conversion_warnings(
            self._source_format,
            self._has_transparency,
            self._current_options(),
        )
        if warnings:
            self.warn_lbl.setText("Quality & Transparency Notes:\n• " + "\n• ".join(warnings))
            self.warn_banner.setVisible(True)
        else:
            self.warn_banner.setVisible(False)

    def _run_encode(self) -> None:
        if self.ctx.active_source_path is None:
            QMessageBox.information(self, "No Image Loaded", "Please select an image first.")
            return
        src = self.ctx.active_source_path
        target_fmt = self.format_combo.currentText()
        ext_map = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
        suggested = build_safe_output_path(
            src, suffix="_reencoded", target_extension=ext_map[target_fmt]
        )
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Re-encoded Image",
            str(suggested),
            f"{target_fmt} (*{ext_map[target_fmt]})",
        )
        if not save_path:
            return

        opts = self._current_options(out_path=Path(save_path))
        res = reencode_image(src, opts)

        if res.transparency_blocked:
            QMessageBox.warning(self, "Transparency Protection", res.error_message)
            return
        if res.c2pa_blocked:
            QMessageBox.warning(self, "C2PA Provenance Protection", res.error_message)
            return
        if not res.success or res.verification is None:
            QMessageBox.critical(self, "Re-encode Failed", res.error_message)
            return

        ver = res.verification
        self.ctx.db.add_record(
            filename=src.name,
            original_path=str(src),
            output_path=str(ver.output_path),
            operation_type=f"Re-encode ({target_fmt})",
            detected_metadata_count=ver.original_field_count,
            removed_metadata_count=len(ver.removed_fields),
            remaining_metadata_count=ver.remaining_field_count,
            status=ver.status_label,
            notes=ver.summary,
        )
        self.output_log.setPlainText(
            f"{ver.summary}\nBackup: {res.backup_path or 'None'}\n"
            + ("\nWarnings:\n- " + "\n- ".join(res.warnings) if res.warnings else "")
        )
        self.ctx.notify_processed(ver.output_path, ver)
