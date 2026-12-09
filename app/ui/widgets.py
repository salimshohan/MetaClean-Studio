"""Reusable modern UI components for MetaClean Studio."""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.constants import SUPPORTED_EXTENSIONS
from app.resources.icons import get_svg_icon


class ModernCard(QFrame):
    """Dark navy rounded card container."""

    def __init__(self, title: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("ModernCard")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(18, 16, 18, 16)
        self._layout.setSpacing(10)
        if title:
            lbl = QLabel(title)
            lbl.setObjectName("CardTitle")
            self._layout.addWidget(lbl)

    @property
    def content_layout(self) -> QVBoxLayout:
        return self._layout


class StatCard(ModernCard):
    """Dashboard metric card with accent indicator."""

    def __init__(
        self,
        title: str,
        value: str = "0",
        subtitle: str = "",
        icon_name: str = "dashboard",
        accent_color: str = "#ff7a18",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent=parent)
        self.setMinimumHeight(112)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("StatLabel")
        top_row.addWidget(self.title_label)
        top_row.addStretch()

        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_svg_icon(icon_name, color=accent_color, size=20).pixmap(20, 20))
        top_row.addWidget(icon_lbl)
        self.content_layout.addLayout(top_row)

        self.value_label = QLabel(value)
        self.value_label.setObjectName("StatValue")
        self.content_layout.addWidget(self.value_label)

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("MutedText")
        self.content_layout.addWidget(self.subtitle_label)

    def set_value(self, value: str, subtitle: Optional[str] = None) -> None:
        self.value_label.setText(value)
        if subtitle is not None:
            self.subtitle_label.setText(subtitle)


class PageHeader(QWidget):
    """Consistent page header with title, subtitle, and optional right-aligned actions."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 6)
        layout.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("PageTitle")
        self.sub_lbl = QLabel(subtitle)
        self.sub_lbl.setObjectName("PageSubtitle")
        self.sub_lbl.setWordWrap(True)

        text_col.addWidget(self.title_lbl)
        text_col.addWidget(self.sub_lbl)
        layout.addLayout(text_col, stretch=1)

        self.actions_layout = QHBoxLayout()
        self.actions_layout.setContentsMargins(0, 0, 0, 0)
        self.actions_layout.setSpacing(8)
        layout.addLayout(self.actions_layout)


class ImageDropZone(QFrame):
    """Drag-and-drop image selector card."""

    file_dropped = Signal(str)
    browse_clicked = Signal()

    def __init__(
        self,
        prompt_text: str = "Drag & drop JPEG, PNG, or WebP image here",
        button_text: str = "Select Image",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(110)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(16)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_svg_icon("upload", color="#ff7a18", size=28).pixmap(28, 28))
        layout.addWidget(icon_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(3)
        self.main_lbl = QLabel(prompt_text)
        self.main_lbl.setStyleSheet("font-size: 14px; font-weight: 600; color: #ffffff;")
        self.sub_lbl = QLabel("100% offline processing — JPEG, PNG, WebP supported")
        self.sub_lbl.setObjectName("MutedText")
        text_col.addWidget(self.main_lbl)
        text_col.addWidget(self.sub_lbl)
        layout.addLayout(text_col, stretch=1)

        self.browse_btn = QPushButton(button_text)
        self.browse_btn.setObjectName("PrimaryButton")
        self.browse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.browse_btn.clicked.connect(self.browse_clicked.emit)
        layout.addWidget(self.browse_btn)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if Path(url.toLocalFile()).suffix.lower() in SUPPORTED_EXTENSIONS:
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            local = url.toLocalFile()
            if local and Path(local).suffix.lower() in SUPPORTED_EXTENSIONS:
                self.file_dropped.emit(local)
                event.acceptProposedAction()
                return
        event.ignore()


class ZoomableImageView(QGraphicsView):
    """Smooth zoomable and pannable image canvas for Before & After comparison."""

    zoom_changed = Signal(float)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item: Optional[QGraphicsPixmapItem] = None
        self._zoom_factor = 1.0
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setStyleSheet(
            "background-color: #071226; border: 1px solid #1c3663; border-radius: 10px;"
        )

    def set_image(self, image_path: Optional[Path]) -> None:
        self._scene.clear()
        self._pixmap_item = None
        self._zoom_factor = 1.0
        self.resetTransform()
        if image_path and image_path.is_file():
            pix = QPixmap(str(image_path))
            if not pix.isNull():
                self._pixmap_item = self._scene.addPixmap(pix)
                self._scene.setSceneRect(QRectF(pix.rect()))
                self.fit_to_view()
                return
        self._scene.addText("No image loaded").setDefaultTextColor(Qt.GlobalColor.lightGray)

    def fit_to_view(self) -> None:
        if self._pixmap_item is None:
            return
        self.fitInView(self._pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)
        self._zoom_factor = self.transform().m11()
        self.zoom_changed.emit(self._zoom_factor)

    def set_zoom(self, scale: float) -> None:
        scale = max(0.05, min(8.0, scale))
        self.resetTransform()
        self.scale(scale, scale)
        self._zoom_factor = scale
        self.zoom_changed.emit(self._zoom_factor)

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom_factor * 1.25)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom_factor / 1.25)

    def wheelEvent(self, event) -> None:
        if self._pixmap_item is None:
            return
        if event.angleDelta().y() > 0:
            self.zoom_in()
        else:
            self.zoom_out()


class FadeStackedWidget(QStackedWidget):
    """Stacked widget with a subtle fade-in transition on page switches."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._anim: Optional[QPropertyAnimation] = None

    def setCurrentIndexAnimated(self, index: int) -> None:
        if index == self.currentIndex():
            return
        self.setCurrentIndex(index)
        widget = self.currentWidget()
        if widget is None:
            return
        effect = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(170)
        anim.setStartValue(0.65)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def _cleanup() -> None:
            widget.setGraphicsEffect(None)

        anim.finished.connect(_cleanup)
        self._anim = anim
        anim.start()


def make_status_badge(text: str, tone: str = "info") -> QLabel:
    """Create a styled pill badge for status indicators."""
    colors = {
        "success": ("#0f3b2e", "#22c55e", "#bbf7d0"),
        "warning": ("#3a250f", "#ff7a18", "#fed7aa"),
        "error": ("#3b1219", "#ef4444", "#fecaca"),
        "info": ("#112a52", "#3b82f6", "#bfdbfe"),
        "neutral": ("#15233b", "#475569", "#cbd5e1"),
    }
    bg, border, fg = colors.get(tone, colors["info"])
    lbl = QLabel(text)
    lbl.setStyleSheet(
        f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
        "border-radius: 10px; padding: 3px 10px; font-size: 11px; font-weight: 600;"
    )
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return lbl
