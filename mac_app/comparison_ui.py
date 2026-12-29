"""Stopped-session trace controls. No export path is kept by the dashboard."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QLabel,
                               QPlainTextEdit, QPushButton, QVBoxLayout)

from .comparison import CAMERAS, save_new, snapshot
from .session import Session


def comparison(ui):
    if ui.proc or ui._closed:
        return
    session = ui.session
    if bool(session.windows) != bool(session.camera_category):
        return  # Never arm an existing ledger or preview an empty session.
    dialog = ui.trace_dialog = QDialog(ui)
    dialog.setWindowTitle("Comparison trace")
    dialog.setStyleSheet("QDialog, QPlainTextEdit {background:#151e2a;}")
    dialog.resize(620, 380)
    layout = QVBoxLayout(dialog)

    def add(widget):
        layout.addWidget(widget)
        return widget

    def explain(text):
        add(QLabel(text)).setWordWrap(True)

    def button(text, action):
        control = add(QPushButton(text))
        control.setAutoDefault(False)
        control.clicked.connect(action)

    explain("Sensitive numeric measurements. All Watch matches are provisional. "
            "No training or upload. Reset, hide or close clears memory. "
            "Delete saved copies separately in Finder.")
    if not session.camera_category:
        explain("Before Start, choose your camera category. Collect estimates, withheld windows, "
                "quality, relative times and paired Watch data in memory for this session. "
                "After Stop, import delayed CSV if needed, then return here for preview.")
        category = add(QComboBox())
        category.addItems(CAMERAS)
        category.setCurrentIndex(2)
        signal = add(QCheckBox("Also collect centered green signal (10 Hz)"))
        button("Collect locally this session", dialog.accept)
    else:
        explain("Review the complete JSON below. Save only into a private, unsynced folder. "
                "A research copy requires separate consent and manual delivery.")
        preview = add(QPlainTextEdit())
        preview.setReadOnly(True)
        consent = add(QCheckBox("I opt in to prepare this copy for research handback"))
        save = add(QPushButton())
        save.setAutoDefault(False)

        public = getattr(ui, "public", False)

        def refresh():
            preview.setPlainText(snapshot(session, research=consent.isChecked(), public=public))
            save.setText("Save research copy locally" if consent.isChecked() else "Save local copy")

        try:
            refresh()
        except (KeyError, ValueError, OverflowError):
            ui.note = "Invalid trace. No file written."
            ui.trace_dialog = None
            dialog.deleteLater()
            ui.update()
            return
        consent.toggled.connect(refresh)
        save.clicked.connect(dialog.accept)
    button("Cancel", dialog.reject)
    try:
        if not dialog.exec() or ui.session is not session or ui.proc:
            return
        if not session.camera_category:
            ui.session = Session(category.currentText(), signal.isChecked())
            ui.note = "Trace on for this session. Reset to discard."
        else:
            path, _ = QFileDialog.getSaveFileName(ui, "Save locally", "comparison.json", "JSON (*.json)")
            if path and ui.session is session:
                try:
                    save_new(path, preview.toPlainText())
                    ui.note = "Trace saved locally. Delete the file separately in Finder."
                except OSError:
                    ui.note = "Save failed. Choose a new writable filename."
        ui.controls()
    finally:
        ui.trace_dialog = None
        dialog.deleteLater()
