"""Explicit consent for persistent numeric training data on this Mac."""
from pathlib import Path

from PySide6.QtWidgets import QMessageBox
from calibration.personal import PersonalCalibration


def settings(ui):
    directory = Path.home() / "Library/Application Support/MirrXor Pulse"
    profile = ui.profile or PersonalCalibration(directory, "local-owner")
    try:
        r = profile.report()
        box = QMessageBox(ui)
        box.setWindowTitle("Personal pulse experiment")
        raw, corrected = [r["metrics"][k]["mae"] for k in ("raw", "corrected")]
        error = (f"Raw MAE {raw:.1f}   ·   Personal MAE {corrected:.1f} BPM"
                 if raw is not None else "Later-day errors pending")
        if raw is not None:
            error += f"\nYield {r['yield_rate']:.0%}   ·   Errors ≥10 BPM (raw / personal)  "
            error += f"{r['metrics']['raw']['large_errors']} / {r['metrics']['corrected']['large_errors']}"
        box.setText(f"Local profile   /   {r['mode']}\n"
                    f"{r['train_n']} training pairs   ·   {r['test_n']} usable of "
                    f"{r['attempts']} checks over {r['test_days']} days\n{error}")
        box.setInformativeText(
            "Opt in to store future window times, accepted camera BPM, missing results "
            "and matched Watch labels locally across sessions. No frames. One owner per Mac account. "
            "Reset clears the dashboard. Erase removes the saved profile.\n\n"
            "Use 10 disjoint training pairs, then at least 20 usable checks, including 5 on each of 3 later UTC dates. "
            "Only a passing correction can be enabled. Start with a fresh session.")
        toggle = box.addButton("Turn off" if ui.profile else "Opt in and save", QMessageBox.AcceptRole)
        activate = box.addButton("Enable correction", QMessageBox.ActionRole)
        activate.setEnabled(r["eligible"] and r["mode"] != "active")
        rollback = box.addButton("Rollback", QMessageBox.ActionRole)
        rollback.setEnabled(r["mode"] == "active")
        erase = box.addButton("Erase profile", QMessageBox.DestructiveRole)
        box.setDefaultButton(box.addButton(QMessageBox.Cancel))
        box.exec()
        action = box.clickedButton()
        if action == toggle:
            ui.profile = None if ui.profile else PersonalCalibration(directory, "local-owner", opted_in=True)
            ui.note = "Profile enabled for future windows." if ui.profile else "Profile paused."
        elif action == activate:
            profile.activate()
        elif action == rollback:
            profile.rollback()
        elif action == erase and QMessageBox.question(ui, "Erase local data",
                "Permanently delete the local profile and clear this session?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            profile.erase()
            ui.profile = None
            ui.reset()
        ui.active = bool(ui.profile and ui.profile.report()["mode"] == "active")
    except Exception:
        ui.profile = None
        ui.note = "Profile unavailable. Check local storage."
