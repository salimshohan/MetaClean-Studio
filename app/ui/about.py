"""About page: application metadata, offline privacy pledge, and third-party notices."""

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.constants import APP_DESCRIPTION, APP_NAME, APP_VERSION
from app.resources.icons import get_app_logo_pixmap
from app.ui.context import AppContext
from app.ui.widgets import ModernCard, PageHeader


class AboutPage(QWidget):
    """Displays version info, offline architecture guarantees, and third-party licenses."""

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

        root.addWidget(
            PageHeader(
                "About MetaClean Studio",
                "Offline image metadata inspection, privacy management, and C2PA verification.",
            )
        )

        hero_card = ModernCard()
        hero_row = QHBoxLayout()
        hero_row.setSpacing(16)
        logo = QLabel()
        logo.setPixmap(get_app_logo_pixmap(64))
        hero_row.addWidget(logo, alignment=Qt.AlignmentFlag.AlignTop)

        info_col = QVBoxLayout()
        title = QLabel(f"{APP_NAME} v{APP_VERSION}")
        title.setStyleSheet("font-size: 20px; font-weight: 700; color: #ffffff;")
        desc = QLabel(APP_DESCRIPTION)
        desc.setWordWrap(True)
        desc.setObjectName("MutedText")
        info_col.addWidget(title)
        info_col.addWidget(desc)
        hero_row.addLayout(info_col, stretch=1)
        hero_card.content_layout.addLayout(hero_row)
        root.addWidget(hero_card)

        privacy_card = ModernCard("Offline & Privacy Guarantees")
        priv_lbl = QLabel(
            "• 100% Offline Core: No cloud uploads, no telemetry, no accounts, and no external APIs.\n"
            "• Untrusted Input Handling: Images and metadata are validated before parsing and never executed.\n"
            "• Non-Destructive Defaults: Originals are never overwritten by default; automatic backups supported.\n"
            "• Provenance Integrity: C2PA Content Credentials are never silently stripped.\n"
            "• Post-Export Verification: Every clean or re-encode operation re-opens and verifies output files."
        )
        priv_lbl.setWordWrap(True)
        privacy_card.content_layout.addWidget(priv_lbl)
        root.addWidget(privacy_card)

        lic_card = ModernCard("Open Source & Third-Party Licenses")
        lic_box = QTextEdit()
        lic_box.setReadOnly(True)
        lic_box.setMinimumHeight(210)
        lic_box.setPlainText(
            "MetaClean Studio — MIT License (Copyright 2026 salimshohan)\n\n"
            "Third-Party Components:\n"
            "• PySide6 (Qt for Python) — LGPLv3 / GPLv3\n"
            "• Pillow — HPND License\n"
            "• piexif — MIT License\n"
            "• c2pa-python / c2pa-rs (Content Authenticity Initiative) — Apache-2.0 / MIT\n"
            "• ExifTool (Phil Harvey) — Dual Artistic License 1.0 / GNU GPL v1+\n"
            "• SQLite — Public Domain\n"
            "• PyInstaller — GPLv2 with special exception allowing commercial/open distribution\n"
        )
        lic_card.content_layout.addWidget(lic_box)
        root.addWidget(lic_card)

        root.addStretch()
        scroll.setWidget(container)
        outer.addWidget(scroll)
