"""Explicit consent for persistent numeric training data on this Mac."""
from pathlib import Path

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QMessageBox
from calibration.personal import PersonalCalibration


def exclude_from_backups(ui, folder):
    """Keep later backups from outliving an erase. tmutil can take seconds, so do not wait."""
    def failed(*_):
        ui.note = "Time Machine may still back up the profile folder. See the README."
        ui.update()
    proc = QProcess(ui)
    proc.finished.connect(lambda code, _: failed() if code else None)
    proc.errorOccurred.connect(failed)
    # Exclude the folder. An excluded file loses the mark when a reset recreates it.
    proc.start("/usr/bin/tmutil", ["addexclusion", str(folder)])


def erase_profile(ui, profile):
    """Withdraw consent. Nothing is stored from here on, even if a file cannot be deleted."""
    ui.profile = None
    ui.active = False
    ui.reset()  # Stops capture and drops queued readings and session windows.
    try:
        profile.erase()
        ui.note = "Local profile deleted. Backups, snapshots and exports are separate."
    except OSError:
        ui.note = "Some profile files remain. Unlock them in Finder, then erase again."


def ask_erase(ui, profile, reason=""):
    # macOS does not show message box titles, so the text must stand alone.
    if QMessageBox.question(ui, "Erase local data",
            reason + "Delete the local profile files and clear this session?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
        erase_profile(ui, profile)


def settings(ui):
    # Stay on the internal disk. Volumes mounted noowners ignore file ownership,
    # so mode 0600 would not keep other accounts out.
    directory = Path.home() / "Library/Application Support/MirrXor Pulse"
    profile = ui.profile or PersonalCalibration(directory, "local-owner")
    try:
        try:
            r = profile.report()
        except RuntimeError:
            # Another copy erased and recreated this healthy profile, which paused ours.
            ui.profile = None
            r = profile.report()
        except Exception:
            # Damaged files raise more than sqlite3 errors. Erase must stay reachable.
            ui.profile = None
            ui.active = False
            ui.note = "Profile unavailable. Check local storage."
            ask_erase(ui, profile, "The saved profile is unreadable. It may be damaged or "
                                   "in use by another copy of Pulse.\n\n")
            return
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
            "Reset clears the dashboard. Erase deletes the profile files, but traces can remain "
            "on the disk and in backups.\n\n"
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
            if ui.profile:
                exclude_from_backups(ui, directory)
        elif action == activate:
            profile.activate()
        elif action == rollback:
            profile.rollback()
        elif action == erase:
            ask_erase(ui, profile)
        ui.active = bool(ui.profile and ui.profile.report()["mode"] == "active")
    except Exception:
        ui.profile = None
        ui.note = "Profile unavailable. Check local storage."
