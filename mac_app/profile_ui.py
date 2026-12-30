"""Explicit consent for persistent numeric training data on this Mac."""
from pathlib import Path
import weakref

from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QMessageBox
from calibration.personal import PersonalCalibration

# Personalize is on hold. No current Watch reading can prove which window it was measured in,
# so windows saved now could never be labeled. While this is True nobody can opt in, nothing
# is stored and no saved correction is used. A saved profile stays until its owner erases it.
# Changing this alone does not resume training, since the dashboard passes no reading to the
# profile. See "Mac matching review" in docs/webcam-learning.md.
PAUSED = True


def exclude_from_backups(ui, folder):
    """Keep later backups from outliving an erase. tmutil can take seconds, so do not wait."""
    me = weakref.proxy(ui)  # This callback must not keep a closed dashboard alive.

    def failed(*_):
        me.note = "Time Machine may still back up the profile folder. See the README."
        me.update()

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
                                   "in use by another copy of MirrXor.\n\n")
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
        earlier = ("\n\nThis profile also holds Watch labels from an earlier version, with the same "
                   "doubt. Erase it before training resumes." if r["train_n"] or r["attempts"] else "")
        box.setInformativeText((
            "Personalize is paused. You cannot opt in, nothing is saved and no saved correction is used. "
            "A profile from an earlier version stays on this Mac until you erase it.\n\n"
            "Typed, CSV and relayed readings cannot prove which 20-second window they were measured in. "
            "They stay provisional, for comparison and export only.\n\n"
            "Erase deletes the profile files, but traces can remain on the disk and in backups."
            if PAUSED else
            "Opt in to store future window times, accepted camera BPM and missing results "
            "locally across sessions. No frames or Watch readings. One owner per Mac account. "
            "Reset clears the dashboard. Erase deletes the profile files, but traces can remain "
            "on the disk and in backups.\n\n"
            "Training is paused. Typed, CSV and relayed readings cannot prove which 20-second window "
            "they were measured in. They stay provisional, for comparison and export only.") + earlier)
        toggle = box.addButton("Turn off" if ui.profile else "Opt in and save", QMessageBox.AcceptRole)
        toggle.setEnabled(bool(ui.profile) or not PAUSED)
        activate = box.addButton("Enable correction", QMessageBox.ActionRole)
        activate.setEnabled(not PAUSED and r["eligible"] and r["mode"] != "active")
        rollback = box.addButton("Rollback", QMessageBox.ActionRole)
        rollback.setEnabled(not PAUSED and r["mode"] == "active")
        erase = box.addButton("Erase profile", QMessageBox.DestructiveRole)
        box.setDefaultButton(box.addButton(QMessageBox.Cancel))
        box.exec()
        action = box.clickedButton()
        if PAUSED and action != erase:
            ui.profile = action = None  # Do not rely on every platform dialog honoring a disabled button.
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
        ui.active = bool(not PAUSED and ui.profile and ui.profile.report()["mode"] == "active")
    except Exception:
        ui.profile = None
        ui.note = "Profile unavailable. Check local storage."
