"""Explicit private-LAN consent and interface choice dialog for Watch Reference."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from .lan import LanCandidate, LanInventory


class LanChoiceDialog(QDialog):
    """Modal dialog requiring explicit consent and LAN choice before binding."""

    def __init__(self, parent, inventory: LanInventory):
        super().__init__(parent)
        self.inventory = inventory
        self.setWindowTitle("Private network")
        self.setModal(True)
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        prompt = (
            "Open an encrypted local listener for incoming Watch BPM and timestamps? "
            "Use only on a trusted private network. Stop closes the listener."
        )
        if inventory.requires_explicit_choice:
            prompt += (
                "\n\nMultiple private LANs were found. Choose the exact interface "
                "shared with your iPhone before opening a listener."
            )
        else:
            prompt += "\n\nConfirm the private LAN interface below before opening a listener."

        self.prompt_label = QLabel(prompt, self)
        self.prompt_label.setWordWrap(True)
        layout.addWidget(self.prompt_label)

        self.selector = QComboBox(self)
        if inventory.requires_explicit_choice:
            self.selector.addItem("Choose a private LAN…", None)
        for candidate in inventory.candidates:
            self.selector.addItem(candidate.label, candidate)
        layout.addWidget(self.selector)

        self.excluded_label = None
        if inventory.excluded:
            count = len(inventory.excluded)
            noun = "address" if count == 1 else "addresses"
            self.excluded_label = QLabel(
                f"Excluded {count} non-LAN or ineligible {noun} "
                "(loopback, link-local, VPN, bridge, or inactive).",
                self,
            )
            self.excluded_label.setWordWrap(True)
            layout.addWidget(self.excluded_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Cancel", self)
        self.cancel_button.setDefault(True)
        self.cancel_button.setAutoDefault(True)
        self.cancel_button.clicked.connect(self.reject)
        self.open_button = QPushButton("Open listener", self)
        self.open_button.setAutoDefault(False)
        self.open_button.setEnabled(self.selected_candidate() is not None)
        self.open_button.clicked.connect(self.accept)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.open_button)
        layout.addLayout(buttons)

        self.selector.currentIndexChanged.connect(self._sync_buttons)

    def _sync_buttons(self) -> None:
        self.open_button.setEnabled(self.selected_candidate() is not None)

    def selected_candidate(self) -> LanCandidate | None:
        data = self.selector.currentData()
        return data if isinstance(data, LanCandidate) else None

    def accept(self) -> None:
        if self.selected_candidate() is None:
            self._sync_buttons()
            return
        super().accept()


def choose_lan(ui, inventory: LanInventory) -> LanCandidate | None:
    """Show the modal consent + LAN picker and return the confirmed candidate or None."""
    if not inventory.candidates:
        return None
    dialog = LanChoiceDialog(ui, inventory)
    ui.lan_choice_dialog = dialog
    try:
        accepted = dialog.exec() == QDialog.Accepted
        return dialog.selected_candidate() if accepted else None
    finally:
        if getattr(ui, "lan_choice_dialog", None) is dialog:
            ui.lan_choice_dialog = None
        dialog.deleteLater()
