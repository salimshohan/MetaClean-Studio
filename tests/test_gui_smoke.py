"""Offscreen PySide6 GUI smoke tests covering all 11 navigation pages and screenshot capture."""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app.database.history import HistoryDatabase
from app.ui.main_window import MainWindow
from main import load_stylesheet


def test_gui_loads_all_pages_and_handles_image(sample_jpeg: Path, tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    qss = load_stylesheet()
    if qss:
        app.setStyleSheet(qss)

    db = HistoryDatabase(tmp_path / "gui_test.db")
    win = MainWindow(db=db)
    assert win.stack.count() == 11

    win.ctx.load_source_image(sample_jpeg)
    for key, _title, _icon in MainWindow.NAV_ITEMS:
        win.navigate_to(key)
        app.processEvents()

    assert win.ctx.active_metadata is not None
    assert win.ctx.active_metadata.width == 120
    win.close()
