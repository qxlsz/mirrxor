"""Explicit consent for persistent numeric training data on this Mac."""
from pathlib import Path

from PySide6.QtWidgets import QMessageBox
from calibration.personal import PersonalCalibration

# No current Watch reading can prove which window it was measured in. The dashboard passes
# none to the profile, and this holds any saved correction. Changing it alone does not
# resume training. See "Mac matching review" in docs/webcam-learning.md.
PAUSED = True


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
        earlier = ("\n\nThis profile also holds Watch labels from an earlier version, with the same "
                   "doubt. Erase it before training resumes." if r["train_n"] or r["attempts"] else "")
        box.setInformativeText(
            "Opt in to store future window times, accepted camera BPM and missing results "
            "locally across sessions. No frames or Watch readings. One owner per Mac account. "
            "Reset clears the dashboard. Erase removes the saved profile.\n\n"
            "Training is paused. Typed, CSV and relayed readings cannot prove which 20-second window "
            "they were measured in. They stay provisional, for comparison and export only." + earlier)
        toggle = box.addButton("Turn off" if ui.profile else "Opt in and save", QMessageBox.AcceptRole)
        activate = box.addButton("Enable correction", QMessageBox.ActionRole)
        activate.setEnabled(not PAUSED and r["eligible"] and r["mode"] != "active")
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
        ui.active = bool(not PAUSED and ui.profile and ui.profile.report()["mode"] == "active")
    except Exception:
        ui.profile = None
        ui.note = "Profile unavailable. Check local storage."
