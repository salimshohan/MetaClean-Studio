"""C2PA Inspector page: Content Credentials manifest, assertions, actions, trust & signature status."""

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from app.engine.c2pa_checker import C2PAReport, C2PAStatus, inspect_c2pa
from app.ui.context import AppContext
from app.ui.widgets import ModernCard, PageHeader, make_status_badge


class C2PAViewerPage(QWidget):
    """Dedicated C2PA Content Credentials inspector and trust/signature explainer."""

    def __init__(self, ctx: AppContext, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.ctx = ctx

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "C2PA Inspector",
            "Inspect Content Credentials manifests, signer certificates, assertions, and cryptographic trust status.",
        )
        open_btn = QPushButton("Inspect Image C2PA")
        open_btn.setObjectName("PrimaryButton")
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(self._browse_image)
        header.actions_layout.addWidget(open_btn)
        root.addWidget(header)

        # Status & Trust Summary Card
        status_card = ModernCard("Trust & Signature Verification Status")
        badge_row = QHBoxLayout()
        self.file_lbl = QLabel("No image inspected yet.")
        self.file_lbl.setStyleSheet("font-weight: 600;")
        badge_row.addWidget(self.file_lbl, stretch=1)
        self.badge_container = QHBoxLayout()
        self.status_badge = make_status_badge("Idle", "neutral")
        self.badge_container.addWidget(self.status_badge)
        badge_row.addLayout(self.badge_container)
        status_card.content_layout.addLayout(badge_row)

        self.explanation_lbl = QLabel(
            "Load a JPEG, PNG, or WebP file to inspect embedded C2PA Content Credentials."
        )
        self.explanation_lbl.setWordWrap(True)
        self.explanation_lbl.setObjectName("MutedText")
        status_card.content_layout.addWidget(self.explanation_lbl)

        grid = QGridLayout()
        grid.setSpacing(8)
        self._meta_vals: dict[str, QLabel] = {}
        for idx, (label, key) in enumerate([
            ("Inspection Backend", "backend"),
            ("Manifest Label", "manifest"),
            ("Claim Generator", "generator"),
            ("Signer Issuer", "issuer"),
            ("Signer Common Name", "cn"),
            ("Signing Time", "time"),
            ("Cryptographic Signature", "sig"),
            ("Signer Trust Anchor", "trust"),
        ]):
            k = QLabel(f"{label}:")
            k.setObjectName("MutedText")
            v = QLabel("—")
            v.setWordWrap(True)
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self._meta_vals[key] = v
            row = idx // 2
            col = (idx % 2) * 2
            grid.addWidget(k, row, col)
            grid.addWidget(v, row, col + 1)
        status_card.content_layout.addLayout(grid)
        root.addWidget(status_card)

        # Actions & Assertions tables side by side or stacked
        tables_row = QHBoxLayout()
        tables_row.setSpacing(12)

        actions_card = ModernCard("Creation & Editing Actions")
        self.actions_table = QTableWidget(0, 4)
        self.actions_table.setHorizontalHeaderLabels(
            ["Action", "Software Agent", "DigitalSourceType", "Timestamp"]
        )
        self.actions_table.setAlternatingRowColors(True)
        self.actions_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.actions_table.verticalHeader().setVisible(False)
        ah = self.actions_table.horizontalHeader()
        ah.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        ah.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        ah.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        ah.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        actions_card.content_layout.addWidget(self.actions_table)
        tables_row.addWidget(actions_card, stretch=1)

        assertions_card = ModernCard("Manifest Assertions")
        self.assertions_table = QTableWidget(0, 2)
        self.assertions_table.setHorizontalHeaderLabels(["Assertion Label", "Summary"])
        self.assertions_table.setAlternatingRowColors(True)
        self.assertions_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.assertions_table.verticalHeader().setVisible(False)
        sh = self.assertions_table.horizontalHeader()
        sh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        sh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        assertions_card.content_layout.addWidget(self.assertions_table)
        tables_row.addWidget(assertions_card, stretch=1)
        root.addLayout(tables_row, stretch=1)

        raw_card = ModernCard("Validation Codes & Raw Manifest Store")
        self.raw_box = QTextEdit()
        self.raw_box.setReadOnly(True)
        self.raw_box.setMaximumHeight(150)
        self.raw_box.setStyleSheet("font-family: Consolas, monospace; font-size: 12px;")
        raw_card.content_layout.addWidget(self.raw_box)
        root.addWidget(raw_card)

        self.ctx.c2pa_loaded.connect(self.display_c2pa)

    def _browse_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Image for C2PA Inspection",
            "",
            "Images (*.jpg *.jpeg *.png *.webp);;All Files (*)",
        )
        if path:
            self.ctx.load_source_image(path)

    def _replace_badge(self, text: str, tone: str) -> None:
        self.badge_container.removeWidget(self.status_badge)
        self.status_badge.deleteLater()
        self.status_badge = make_status_badge(text, tone)
        self.badge_container.addWidget(self.status_badge)

    def display_c2pa(self, report: C2PAReport) -> None:
        self.file_lbl.setText(f"File: {report.path}")
        self.explanation_lbl.setText(report.explanation)

        tone_map = {
            C2PAStatus.VERIFIED: "success",
            C2PAStatus.UNTRUSTED_SIGNER: "warning",
            C2PAStatus.INVALID_SIGNATURE: "error",
            C2PAStatus.MISSING_MANIFEST: "neutral",
            C2PAStatus.UNSUPPORTED_OR_ERROR: "warning",
        }
        self._replace_badge(report.status.value, tone_map.get(report.status, "info"))

        self._meta_vals["backend"].setText(report.inspection_backend)
        self._meta_vals["manifest"].setText(report.active_manifest_label or "None")
        self._meta_vals["generator"].setText(report.claim_generator or "—")
        self._meta_vals["issuer"].setText(report.signer_issuer or "—")
        self._meta_vals["cn"].setText(report.signer_common_name or "—")
        self._meta_vals["time"].setText(report.signing_time or "—")
        self._meta_vals["sig"].setText(
            "Valid" if report.signature_valid is True else ("Invalid" if report.signature_valid is False else "Not verified")
        )
        self._meta_vals["trust"].setText(
            "Trusted" if report.signer_trusted is True else ("Untrusted" if report.signer_trusted is False else "Not verified")
        )

        self.actions_table.setRowCount(len(report.actions))
        for i, act in enumerate(report.actions):
            self.actions_table.setItem(i, 0, QTableWidgetItem(act.action))
            self.actions_table.setItem(i, 1, QTableWidgetItem(act.software_agent))
            self.actions_table.setItem(i, 2, QTableWidgetItem(act.digital_source_type))
            self.actions_table.setItem(i, 3, QTableWidgetItem(act.when))

        self.assertions_table.setRowCount(len(report.assertions))
        for i, asrt in enumerate(report.assertions):
            self.assertions_table.setItem(i, 0, QTableWidgetItem(asrt.label))
            self.assertions_table.setItem(i, 1, QTableWidgetItem(asrt.summary))

        codes_text = (
            "Validation Codes:\n" + "\n".join(f"  - {c}" for c in report.validation_codes)
            if report.validation_codes
            else "Validation Codes: None"
        )
        if report.raw_manifest_json:
            self.raw_box.setPlainText(f"{codes_text}\n\n{report.raw_manifest_json}")
        else:
            self.raw_box.setPlainText(codes_text)
