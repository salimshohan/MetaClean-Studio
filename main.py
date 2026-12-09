"""Application entry point for MetaClean Studio."""

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from app.constants import APP_NAME, APP_ORG, APP_VERSION
from app.ui.main_window import MainWindow
from app.utils.file_handler import get_bundle_root
from app.utils.logger import setup_logging


def load_stylesheet() -> str:
    """Load the navy-blue & orange theme QSS from bundled resources."""
    candidates = [
        get_bundle_root() / "app" / "resources" / "styles" / "theme.qss",
        get_bundle_root() / "resources" / "styles" / "theme.qss",
    ]
    for qss_path in candidates:
        if qss_path.is_file():
            return qss_path.read_text(encoding="utf-8")
    return ""


def main() -> int:
    setup_logging()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_ORG)
    app.setFont(QFont("Segoe UI", 10))

    stylesheet = load_stylesheet()
    if stylesheet:
        app.setStyleSheet(stylesheet)

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
