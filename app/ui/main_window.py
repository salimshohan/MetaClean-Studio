"""Main application window with 11-item sidebar navigation and fade transitions."""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from app.constants import APP_NAME, APP_VERSION
from app.database.history import HistoryDatabase
from app.resources.icons import get_app_icon, get_app_logo_pixmap, get_svg_icon
from app.ui.about import AboutPage
from app.ui.analyzer import AnalyzerPage
from app.ui.batch_processor import BatchProcessorPage
from app.ui.c2pa_viewer import C2PAViewerPage
from app.ui.cleaner import CleanerPage
from app.ui.comparison import ComparisonPage
from app.ui.context import AppContext
from app.ui.dashboard import DashboardPage
from app.ui.encoder import EncoderPage
from app.ui.history import HistoryPage
from app.ui.inspector import InspectorPage
from app.ui.settings import SettingsPage
from app.ui.widgets import FadeStackedWidget


class MainWindow(QMainWindow):
    """Primary desktop window for MetaClean Studio."""

    NAV_ITEMS: list[tuple[str, str, str]] = [
        ("dashboard", "Dashboard", "dashboard"),
        ("analyzer", "Image Analyzer", "analyzer"),
        ("inspector", "Metadata Inspector", "inspector"),
        ("cleaner", "Metadata Cleaner", "cleaner"),
        ("batch", "Batch Processor", "batch"),
        ("encoder", "Image Re-encoder", "encoder"),
        ("c2pa", "C2PA Inspector", "c2pa"),
        ("comparison", "Before && After", "compare"),
        ("history", "Processing History", "history"),
        ("settings", "Settings", "settings"),
        ("about", "About", "about"),
    ]

    def __init__(self, db: Optional[HistoryDatabase] = None) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.setWindowIcon(get_app_icon())
        self.resize(1340, 860)
        self.setMinimumSize(1080, 720)

        self.db = db or HistoryDatabase()
        self.ctx = AppContext(self.db, self)

        central = QWidget()
        central.setObjectName("MainRoot")
        self.setCentralWidget(central)

        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Sidebar
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(238)
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(14, 18, 14, 16)
        sb_layout.setSpacing(6)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        logo_lbl = QLabel()
        logo_lbl.setPixmap(get_app_logo_pixmap(38))
        brand_row.addWidget(logo_lbl)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(1)
        b_title = QLabel("MetaClean Studio")
        b_title.setObjectName("BrandTitle")
        b_sub = QLabel(f"v{APP_VERSION} · Offline Edition")
        b_sub.setObjectName("BrandSubtitle")
        brand_text.addWidget(b_title)
        brand_text.addWidget(b_sub)
        brand_row.addLayout(brand_text)
        sb_layout.addLayout(brand_row)

        sb_layout.addSpacing(12)

        self._nav_buttons: dict[str, QPushButton] = {}
        self._page_indices: dict[str, int] = {}

        self.stack = FadeStackedWidget()

        pages: dict[str, QWidget] = {
            "dashboard": DashboardPage(self.ctx),
            "analyzer": AnalyzerPage(self.ctx),
            "inspector": InspectorPage(self.ctx),
            "cleaner": CleanerPage(self.ctx),
            "batch": BatchProcessorPage(self.ctx),
            "encoder": EncoderPage(self.ctx),
            "c2pa": C2PAViewerPage(self.ctx),
            "comparison": ComparisonPage(self.ctx),
            "history": HistoryPage(self.ctx),
            "settings": SettingsPage(self.ctx),
            "about": AboutPage(self.ctx),
        }

        for idx, (key, title, icon_name) in enumerate(self.NAV_ITEMS):
            page = pages[key]
            self.stack.addWidget(page)
            self._page_indices[key] = idx

            btn = QPushButton(f"  {title}")
            btn.setObjectName("NavButton")
            btn.setIcon(get_svg_icon(icon_name, color="#c8d6ec", size=18))
            btn.setIconSize(QSize(18, 18))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("active", False)
            btn.clicked.connect(lambda _checked=False, k=key: self.navigate_to(k))
            self._nav_buttons[key] = btn
            sb_layout.addWidget(btn)

            if key in ("c2pa", "history"):
                sb_layout.addSpacing(8)

        sb_layout.addStretch()

        offline_lbl = QLabel("● Offline Local Mode Active")
        offline_lbl.setStyleSheet(
            "color: #4ade80; font-size: 11px; font-weight: 600; padding: 6px 8px;"
        )
        sb_layout.addWidget(offline_lbl)

        main_layout.addWidget(sidebar)
        main_layout.addWidget(self.stack, stretch=1)

        # Status bar
        status_bar = QStatusBar()
        self.setStatusBar(status_bar)
        status_bar.showMessage("Ready — All metadata inspection and cleaning runs 100% locally offline.")

        self.ctx.navigate_requested.connect(self.navigate_to)
        self.ctx.source_image_loaded.connect(self._on_source_loaded)
        self.ctx.processing_completed.connect(self._on_processing_completed)

        self.navigate_to("dashboard")

    def navigate_to(self, page_key: str) -> None:
        if page_key not in self._page_indices:
            return
        self.stack.setCurrentIndexAnimated(self._page_indices[page_key])
        for key, btn in self._nav_buttons.items():
            is_active = key == page_key
            btn.setProperty("active", is_active)
            icon_name = dict((k, ic) for k, _, ic in self.NAV_ITEMS)[key]
            btn.setIcon(
                get_svg_icon(
                    icon_name,
                    color="#ff7a18" if is_active else "#c8d6ec",
                    size=18,
                )
            )
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _on_source_loaded(self, report) -> None:
        if report.error_message:
            self.statusBar().showMessage(f"Validation error: {report.error_message}", 8000)
        else:
            self.statusBar().showMessage(
                f"Loaded {report.filename} ({report.image_format}, {report.width}x{report.height}, {report.total_fields} metadata fields)"
            )

    def _on_processing_completed(self, output_path: Path, verification) -> None:
        self.statusBar().showMessage(
            f"{verification.status_label}: {output_path.name} — {len(verification.removed_fields)} removed, {verification.remaining_field_count} remaining"
        )
