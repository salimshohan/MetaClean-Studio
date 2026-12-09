"""Settings page for backups, external tools (ExifTool/c2patool), and safety limits."""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.constants import DEFAULT_MAX_FILE_SIZE_MB, DEFAULT_MAX_IMAGE_PIXELS, get_app_data_dir
from app.ui.context import AppContext
from app.ui.widgets import ModernCard, PageHeader
from app.utils.file_handler import find_external_tool


class SettingsPage(QWidget):
    """Persists application preferences, backup paths, and external tool configuration."""

    def __init__(self, ctx: AppContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.ctx = ctx

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        root = QVBoxLayout(container)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Settings",
            "Configure local backup protection, default output directories, safety limits, and external tool paths.",
        )
        save_btn = QPushButton("Save Settings")
        save_btn.setObjectName("PrimaryButton")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._save_settings)
        header.actions_layout.addWidget(save_btn)
        root.addWidget(header)

        # Backup & Output Card
        io_card = ModernCard("Backup & Output Defaults")
        self.auto_backup_chk = QCheckBox("Enable automatic backups before cleaning by default")
        self.preserve_icc_chk = QCheckBox("Preserve ICC color profiles by default")
        self.batch_rec_chk = QCheckBox("Scan subfolders recursively when adding folders in Batch Processor")
        io_card.content_layout.addWidget(self.auto_backup_chk)
        io_card.content_layout.addWidget(self.preserve_icc_chk)
        io_card.content_layout.addWidget(self.batch_rec_chk)

        io_grid = QGridLayout()
        io_grid.setSpacing(10)
        io_grid.addWidget(QLabel("Backup Directory (optional):"), 0, 0)
        self.backup_dir_edit = QLineEdit()
        self.backup_dir_edit.setPlaceholderText(str(get_app_data_dir() / "backups"))
        b_btn = QPushButton("Browse")
        b_btn.setObjectName("SecondaryButton")
        b_btn.clicked.connect(lambda: self._pick_dir(self.backup_dir_edit))
        io_grid.addWidget(self.backup_dir_edit, 0, 1)
        io_grid.addWidget(b_btn, 0, 2)

        io_grid.addWidget(QLabel("Default Output Directory (optional):"), 1, 0)
        self.output_dir_edit = QLineEdit()
        self.output_dir_edit.setPlaceholderText("Same folder as source image (new filename)")
        o_btn = QPushButton("Browse")
        o_btn.setObjectName("SecondaryButton")
        o_btn.clicked.connect(lambda: self._pick_dir(self.output_dir_edit))
        io_grid.addWidget(self.output_dir_edit, 1, 1)
        io_grid.addWidget(o_btn, 1, 2)
        io_card.content_layout.addLayout(io_grid)
        root.addWidget(io_card)

        # External Tools Card
        tools_card = ModernCard("External Inspection Tools (Offline Binaries)")
        t_grid = QGridLayout()
        t_grid.setSpacing(10)

        t_grid.addWidget(QLabel("ExifTool Executable (optional override):"), 0, 0)
        self.exiftool_edit = QLineEdit()
        self.exiftool_edit.setPlaceholderText("Auto-detected from bundled tools or system PATH")
        et_btn = QPushButton("Browse")
        et_btn.setObjectName("SecondaryButton")
        et_btn.clicked.connect(lambda: self._pick_exe(self.exiftool_edit))
        t_grid.addWidget(self.exiftool_edit, 0, 1)
        t_grid.addWidget(et_btn, 0, 2)

        t_grid.addWidget(QLabel("c2patool Executable (optional override):"), 1, 0)
        self.c2patool_edit = QLineEdit()
        self.c2patool_edit.setPlaceholderText("Auto-detected from bundled tools or system PATH")
        c2_btn = QPushButton("Browse")
        c2_btn.setObjectName("SecondaryButton")
        c2_btn.clicked.connect(lambda: self._pick_exe(self.c2patool_edit))
        t_grid.addWidget(self.c2patool_edit, 1, 1)
        t_grid.addWidget(c2_btn, 1, 2)
        tools_card.content_layout.addLayout(t_grid)

        self.tool_status_lbl = QLabel("")
        self.tool_status_lbl.setObjectName("MutedText")
        self.tool_status_lbl.setWordWrap(True)
        tools_card.content_layout.addWidget(self.tool_status_lbl)

        detect_btn = QPushButton("Re-check Detected Tools")
        detect_btn.setObjectName("SecondaryButton")
        detect_btn.clicked.connect(self._refresh_tool_status)
        tools_card.content_layout.addWidget(detect_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        root.addWidget(tools_card)

        # Security & Limits Card
        sec_card = ModernCard("Security & Memory Limits")
        s_grid = QGridLayout()
        s_grid.setSpacing(10)
        s_grid.addWidget(QLabel("Max Image File Size (MB):"), 0, 0)
        self.max_size_spin = QSpinBox()
        self.max_size_spin.setRange(10, 2000)
        self.max_size_spin.setValue(DEFAULT_MAX_FILE_SIZE_MB)
        s_grid.addWidget(self.max_size_spin, 0, 1)

        s_grid.addWidget(QLabel("Max Pixel Count (Decompression Bomb Guard):"), 1, 0)
        self.max_pixels_spin = QSpinBox()
        self.max_pixels_spin.setRange(1_000_000, 500_000_000)
        self.max_pixels_spin.setSingleStep(10_000_000)
        self.max_pixels_spin.setValue(DEFAULT_MAX_IMAGE_PIXELS)
        s_grid.addWidget(self.max_pixels_spin, 1, 1)
        sec_card.content_layout.addLayout(s_grid)
        root.addWidget(sec_card)

        root.addStretch()
        scroll.setWidget(container)
        outer.addWidget(scroll)

        self._load_settings()

    def _pick_dir(self, target: QLineEdit) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Directory")
        if folder:
            target.setText(folder)

    def _pick_exe(self, target: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Executable", "", "Executables (*.exe);;All Files (*)"
        )
        if path:
            target.setText(path)

    def _load_settings(self) -> None:
        self.auto_backup_chk.setChecked(self.ctx.db.get_bool_setting("auto_backup", True))
        self.preserve_icc_chk.setChecked(
            self.ctx.db.get_bool_setting("preserve_color_profile", True)
        )
        self.batch_rec_chk.setChecked(self.ctx.db.get_bool_setting("batch_recursive", True))
        self.backup_dir_edit.setText(self.ctx.db.get_setting("backup_dir", ""))
        self.output_dir_edit.setText(self.ctx.db.get_setting("default_output_dir", ""))
        self.exiftool_edit.setText(self.ctx.db.get_setting("exiftool_path", ""))
        self.c2patool_edit.setText(self.ctx.db.get_setting("c2patool_path", ""))
        self.max_size_spin.setValue(
            self.ctx.db.get_int_setting("max_file_size_mb", DEFAULT_MAX_FILE_SIZE_MB)
        )
        self.max_pixels_spin.setValue(
            self.ctx.db.get_int_setting("max_image_pixels", DEFAULT_MAX_IMAGE_PIXELS)
        )
        self._refresh_tool_status()

    def _refresh_tool_status(self) -> None:
        et = find_external_tool("exiftool", self.exiftool_edit.text().strip())
        c2 = find_external_tool("c2patool", self.c2patool_edit.text().strip())
        try:
            import c2pa  # noqa: F401
            c2pa_py = "Installed"
        except ImportError:
            c2pa_py = "Not installed"
        self.tool_status_lbl.setText(
            f"ExifTool: {et if et else 'Not found (using built-in Pillow/piexif/XMP/IPTC parser)'}\n"
            f"c2pa-python: {c2pa_py}  |  c2patool CLI: {c2 if c2 else 'Not found'}"
        )

    def _save_settings(self) -> None:
        self.ctx.db.set_setting(
            "auto_backup", "true" if self.auto_backup_chk.isChecked() else "false"
        )
        self.ctx.db.set_setting(
            "preserve_color_profile",
            "true" if self.preserve_icc_chk.isChecked() else "false",
        )
        self.ctx.db.set_setting(
            "batch_recursive", "true" if self.batch_rec_chk.isChecked() else "false"
        )
        self.ctx.db.set_setting("backup_dir", self.backup_dir_edit.text().strip())
        self.ctx.db.set_setting("default_output_dir", self.output_dir_edit.text().strip())
        self.ctx.db.set_setting("exiftool_path", self.exiftool_edit.text().strip())
        self.ctx.db.set_setting("c2patool_path", self.c2patool_edit.text().strip())
        self.ctx.db.set_setting("max_file_size_mb", str(self.max_size_spin.value()))
        self.ctx.db.set_setting("max_image_pixels", str(self.max_pixels_spin.value()))
        self._refresh_tool_status()
        self.ctx.settings_updated.emit()
        QMessageBox.information(self, "Settings Saved", "Your settings have been saved locally.")
