"""Public dashboard consent controls and non-blocking update handoff."""
import subprocess

from PySide6.QtCore import QSettings, QThreadPool, Signal, Slot
from PySide6.QtWidgets import QCheckBox, QDialog, QLabel, QPushButton, QVBoxLayout

from . import updater


def consent(ui):
    dialog = QDialog(ui)
    dialog.setWindowTitle("Settings & Consent")
    layout = QVBoxLayout(dialog)

    def explain(text):
        label = QLabel(text)
        label.setFixedWidth(475)
        label.setWordWrap(True)
        layout.addWidget(label)

    def toggle(text, active, enabled, action):
        box = QCheckBox(text)
        box.setChecked(active)
        box.setEnabled(enabled)
        box.clicked.connect(lambda: (dialog.accept(), action()))
        layout.addWidget(box)

    explain("On this Mac · Start processes camera frames in memory. No video or audio is saved. "
            "Estimates and any Watch readings you add stay in session memory until Reset, hide or close.")
    explain("Trace adds a numeric optical log and comparison pairs for this session. "
            "Choose optional signal samples before Start. Turning Trace off resets the session.")
    tracing = bool(ui.session.camera_category)
    toggle("Comparison trace for this session", tracing, tracing or ui.trace.isEnabled(),
           ui.reset if tracing else ui.comparison)
    explain("After stopping, Preview lets you review a local file and separately opt into a research "
            "copy each time. Pairs UTC saves dated pairs. Save privately. Delete files in Finder.")
    preview = QPushButton("Preview and choose research consent…")
    preview.setEnabled(tracing and ui.trace.isEnabled())
    preview.clicked.connect(lambda: (dialog.accept(), ui.comparison()))
    layout.addWidget(preview)
    explain("Off this Mac · Nothing by default. MirrXor never uploads measurements or feedback. "
            "Sharing requires you to send a saved copy yourself. During capture, Link iPhone "
            "receives Watch BPM and timestamps on your chosen private LAN. Use trusted local Wi-Fi. "
            "The Mac replies to the phone. Stop closes the link.")
    toggle("Link iPhone on my private network", bool(ui.receiver), bool(ui.proc), ui.link)
    explain("Optional update checks contact https://mirrxor.com/api/mac-release and reveal "
            "your IP address. Downloads require confirmation and SHA-256 verification.")
    updates = QPushButton("Updates…")
    updates.clicked.connect(lambda: (dialog.accept(), ui.updates.show()))
    layout.addWidget(updates)
    done = QPushButton("Done")
    done.clicked.connect(dialog.accept)
    layout.addWidget(done)
    dialog.exec()
    dialog.deleteLater()


class Updates(QDialog):
    finished_job = Signal(object)

    def __init__(self, ui):
        super().__init__(ui)
        self.setWindowTitle("MirrXor Updates")
        self.settings = QSettings("MirrXor", "MirrXor")
        self.release = None
        layout = QVBoxLayout(self)
        intro = QLabel(f"MirrXor {updater.VERSION}  ·  Built by Blood\n\n"
                       "Check https://mirrxor.com/api/mac-release on request or at launch. "
                       "The server sees your IP address. No session data is sent. Downloads "
                       "may also contact GitHub and require your confirmation.")
        intro.setWordWrap(True)
        intro.setFixedWidth(460)
        layout.addWidget(intro)
        self.auto = QCheckBox("Auto-check updates at launch")
        self.auto.setChecked(self.settings.value("autoCheck", False, type=bool))
        self.auto.toggled.connect(self.save_preference)
        layout.addWidget(self.auto)
        self.check = QPushButton("Check for updates")
        self.check.clicked.connect(lambda: self.run(False))
        layout.addWidget(self.check)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.install = QPushButton("Download & install update")
        self.install.clicked.connect(lambda: self.run(True))
        self.install.hide()
        layout.addWidget(self.install)
        self.finished_job.connect(self.complete)
        if updater.offline():
            self.status.setText("Offline. Checks and downloads are unavailable.")
            self.check.setEnabled(False)

    def save_preference(self, enabled):
        self.settings.setValue("autoCheck", enabled)

    def startup(self):
        if self.auto.isChecked() and self.check.isEnabled():
            self.run(False, automatic=True)

    def run(self, download, automatic=False):
        release = self.release
        self.check.setEnabled(False)
        self.install.hide()
        self.status.setText("Downloading and verifying…" if download else "Checking…")

        def work():
            try:
                result = (updater.download(release) if download else
                          updater.check(automatic=automatic, manual=not automatic))
            except Exception:
                result = False
            self.finished_job.emit(result)

        QThreadPool.globalInstance().start(work)

    @Slot(object)
    def complete(self, result):
        self.check.setEnabled(True)
        self.parent().update_button.setText("Updates…")
        if result is False:
            self.status.setText("Update request or verification failed. Nothing was opened.")
        elif result is None:
            self.status.setText("MirrXor is up to date.")
        elif isinstance(result, updater.Release):
            self.release = result
            self.status.setText(f"Version {result.version} is available. After SHA-256 verification, "
                                "Finder opens the disk image. Quit MirrXor, back up the current app, "
                                "then drag MirrXor into Applications. Restore your backup to roll back.")
            self.install.show()
            self.parent().update_button.setText("Update ready")
        else:
            try:
                subprocess.run(["/usr/bin/open", str(result)], check=True)
                self.status.setText("Verified. Quit MirrXor and back up the app before replacing "
                                    "it in Applications. Restore the backup to roll back.")
            except (OSError, subprocess.CalledProcessError):
                self.status.setText("Verified, but Finder could not open the disk image.")
