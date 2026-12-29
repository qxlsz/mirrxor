"""Qt drawing for the live preview and session dashboard."""
from datetime import datetime
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

BG, PANEL, LINE = "#0c121a", "#151e2a", "#2a3646"
INK, SOFT, MINT, BLUE, GOLD = "#f1f6ff", "#a4b5cc", "#58e4bd", "#99adff", "#ffbd82"
WIDTH, HEIGHT = 1080, 724


def local(t):
    return datetime.fromtimestamp(t).strftime("%H:%M:%S")


def box(p, x, y, w, h, color=PANEL, r=15):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)


def label(p, x, y, text, size=14, color=INK, bold=False, width=0):
    font = QFont("Helvetica Neue")
    font.setPixelSize(size)
    font.setWeight(QFont.DemiBold if bold else QFont.Normal)
    p.setFont(font)
    p.setPen(QColor(color))
    if width:
        text = p.fontMetrics().elidedText(text, Qt.ElideRight, width)
    p.drawText(QPointF(x, y), text)


def dot(p, x, y, color, r=4):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QPointF(x, y), r, r)


def plot(p, x, y, w, h, data, color, peak=None):
    for i in range(3):
        box(p, x, y+h*i/2, w, 1, LINE, 0)
    if len(data) < 2:
        return
    low, high = min(data), max(data)
    line = QPainterPath()
    for i, value in enumerate(data):
        a = x + i*w/(len(data)-1)
        b = y+h*(1-(value-low)/(high-low)) if high > low else y+h/2
        (line.lineTo if i else line.moveTo)(a, b)
        if i == peak:
            box(p, a-0.6, y-3, 1.2, h+5, MINT, 0)
            dot(p, a, b, MINT, 5)
    p.strokePath(line, QPen(QColor(color), 1.6))


def preview(p, ui, r):
    box(p, 24, 78, 466, 326)
    label(p, 43, 106, "Camera regions", 16, bold=True)
    label(p, 298, 105, "Forehead  +  cheeks", 13, MINT)
    target = QRectF(40, 120, 434, 268)
    box(p, 40, 120, 434, 268, "#080e15", 9)
    image = ui.image
    if image is None:
        p.setPen(QPen(QColor(LINE), 2, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(257, 225), 63, 82)
        label(p, 210, 226, "Camera off" if not ui.proc else "No preview", 16, SOFT, True)
        label(p, 104, 348, "Face the light and hold still. One person only.", 14, SOFT)
    else:
        scale = min(target.width()/image.width(), target.height()/image.height())
        p.save()
        p.translate(target.center())
        p.scale(-scale, scale)
        p.translate(-image.width()/2, -image.height()/2)
        p.drawImage(0, 0, image)
        p.setPen(QPen(QColor(MINT), 2/scale))
        p.setBrush(QColor(88, 228, 189, 32))
        for coords in r["rois"]:
            p.drawRoundedRect(QRectF(*coords), 4/scale, 4/scale)
        p.restore()


def timeline(p, session):
    box(p, 506, 424, 550, 213)
    label(p, 527, 454, "Session  /  BPM", 16, bold=True)
    for x, c, title in [(830, MINT, "Camera"), (931, BLUE, "Watch")]:
        dot(p, x, 449, c)
        label(p, x+10, 454, title, 13, SOFT)
    series = session.windows
    # Cap rendering cost for long desk sessions. Metrics cover the entire session.
    if len(series) > 900:
        series = series[-900:]
        label(p, 675, 454, "Latest 900", 12, SOFT)
    values = [v for row in series for v in (row.camera, row.watch) if v is not None]
    if values:
        lo, hi = int(min(values))-3, int(max(values))+4
        for i, v in enumerate((hi, lo)):
            label(p, 526, 483+72*i, str(v), 12, SOFT)
            box(p, 560, 478+72*i, 472, 1, LINE, 0)
        first, last = series[0].end, series[-1].end
        label(p, 560, 572, local(first), 12, SOFT)
        if last > first:
            label(p, 981, 572, local(last), 12, SOFT)
        for row in series:
            x = 560 + 472*(row.end-first)/max(1, last-first)
            if row.camera is not None:
                cy = 550 - 72*(row.camera-lo)/(hi-lo)
                if row.watch is not None:
                    wy = 550 - 72*(row.watch-lo)/(hi-lo)
                    box(p, x-1, min(wy, cy), 2, abs(wy-cy), BLUE, 0)
                    dot(p, x, wy, BLUE, 5)
                dot(p, x, cy, MINT, 3)
    else:
        label(p, 527, 519, "Accepted camera estimates will appear here.", 15, SOFT)
    n, mae, bias = session.stats()
    label(p, 527, 606, f"{n} provisional pair{'s' * (n != 1)}", 16, bold=True)
    label(p, 712, 606, f"MAE   {mae:.1f} BPM" if n else "MAE   —", 15, SOFT)
    label(p, 885, 606, f"Bias   {bias:+.1f} BPM" if n else "Bias   —", 15, SOFT)


def draw(ui):
    p = QPainter(ui)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.fillRect(ui.rect(), QColor(BG))
    p.scale(ui.width()/WIDTH, ui.height()/HEIGHT)
    r = ui.result
    label(p, 25, 45, "Pulse", 30, MINT, True)
    label(p, 119, 44, "Camera × Apple Watch", 20, INK, True)
    label(p, 380, 43, "RESEARCH ONLY   ·   May be inaccurate", 13, GOLD, True)
    preview(p, ui, r)
    box(p, 24, 420, 466, 276)
    label(p, 43, 450, "Optical trace", 16, bold=True)
    label(p, 251, 449, "Mean green intensity  ·  valid frames", 12, SOFT)
    plot(p, 44, 470, 426, 60, r.get("trace", []), MINT)
    label(p, 43, 570, "Model ranking scores", 16, bold=True)
    axis, scores = r.get("bpm_axis", []), r.get("scores", [])
    bpm = r.get("bpm") if r.get("status") == "accepted" else None
    peak = axis.index(bpm) if bpm in axis else None
    label(p, 322, 569, f"Peak   {bpm:g} BPM" if peak is not None else "No selection", 14, MINT)
    plot(p, 44, 593, 426, 60, scores, BLUE, peak)
    if axis:
        for x, v in ((44, axis[0]), (240, axis[len(axis)//2]), (421, axis[-1])):
            label(p, x, 679, f"{v:g}", 12, SOFT)
    box(p, 506, 78, 550, 141)
    label(p, 527, 108, "Live camera estimate", 16, bold=True)
    progress = r.get("progress", 0)
    label(p, 861, 108, f"{progress*20:4.1f} / 20 s window", 14, SOFT)
    label(p, 526, 176, f"{bpm:g}" if bpm is not None else "—", 52, MINT, True)
    label(p, 639, 174, "BPM", 14, SOFT, True)
    status = (ui.status_headline() if hasattr(ui, "status_headline")
              else r.get("status", "Starting" if ui.proc else "Camera off"))
    label(p, 710, 147, status.replace("_", " ").replace("+", " · ").capitalize(),
          16, MINT if bpm is not None else GOLD, True, 325)
    label(p, 710, 174, ui.guidance(), 13, SOFT, width=325)
    box(p, 527, 197, 508, 5, LINE, 2)
    box(p, 527, 197, progress*508, 5, MINT, 2)
    box(p, 506, 235, 550, 173)
    label(p, 527, 267, "Apple Watch", 16, bold=True)
    label(p, 527, 289, ui.watch_status(), 13, BLUE, True, 506)
    label(p, 527, 306, ui.note, 12, SOFT, width=506)
    box(p, 527, 310, 508, 1, LINE)
    pair = max(ui.session.pairs, key=lambda w: w.end, default=None)
    detail = (f"History   {local(pair.start)} – {local(pair.end)}    /    Watch {local(pair.observed)}"
              f"   ·   {pair.source}   ·   Provisional") if pair else "History   /   No matched reference"
    label(p, 527, 334, detail, 13, SOFT)
    for x, name, color, value in [
        (527, "Camera", MINT, f"{pair.camera:g}" if pair else "—"),
        (692, "Watch", BLUE, f"{pair.watch:g}" if pair else "—"),
        (840, "Cam − Watch", INK, f"{pair.delta:+.1f}" if pair else "—")]:
        label(p, x, 377, name, 13, SOFT)
        label(p, x+(98 if x == 840 else 62), 380, value, 24, color, True)
    timeline(p, ui.session)
    elapsed = int(ui.elapsed + (time.monotonic() - ui.started if ui.proc else 0))
    s = ui.session
    typed = sum(w.typed for w in s.pairs)
    apart = f"   ·   {typed} typed left out" if 0 < typed < len(s.pairs) else ""
    label(p, 527, 627, f"{elapsed//60:02d}:{elapsed%60:02d}   ·   {s.usable}/{len(s.windows)} usable windows   ·   "
          f"{len(s.overlap)} Watch overlaps   ·   {s.usable-len(s.pairs)} unlabeled{apart}", 12, SOFT, width=520)
    if ui.active and ui.personal is not None and bpm is not None:
        label(p, 530, 193, f"Personal   {ui.personal:.1f}", 12, BLUE)
    privacy = "Profile saves numeric summaries" if ui.profile else "Hide or reset clears session"
    if ui.session.camera_category:
        privacy = "Trace in memory · Reset clears"
    mode = "Private relay on" if ui.receiver else "On device"
    label(p, 508, 705, f"Camera only   ·   {mode}   ·   No video saved   ·   {privacy}", 13, SOFT)
    if getattr(ui, "synthetic", False):
        box(p, 47, 130, 147, 26, "#233145", 6)
        label(p, 57, 148, "SYNTHETIC TEST", 13, GOLD, True)
    p.end()
