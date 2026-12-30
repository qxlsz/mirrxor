"""Qt drawing for the live preview and session dashboard."""
from collections import Counter
from datetime import datetime
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

BG, PANEL, LINE = "#0c121a", "#151e2a", "#2a3646"
INK, SOFT, MINT, BLUE, GOLD = "#f1f6ff", "#a4b5cc", "#58e4bd", "#99adff", "#ffbd82"
RED, SLATE = "#f45468", "#6b7a90"
WIDTH, HEIGHT = 1080, 724

# Where capture time goes, in drawing order. Blue stays the Watch's. The empty track stands for a
# camera that was not ready, and near-white for a state the app cannot name.
PARTS = (("Fresh", MINT), ("Warm-up", SLATE), ("Withheld", GOLD), ("Lost", RED), ("Not ready", LINE), ("Unknown", INK))
CAUSES = dict(loop="looped frames", frozen="frozen frames", gap="missing frames", repeated_frame="repeated frames",
              non_monotonic_timestamp="frames out of order", short="short window", face="no face",
              multiple_faces="more than one face", compression_or_low_resolution="low resolution")


def minutes(seconds):
    whole = round(seconds)
    return f"{whole//60}:{whole%60:02d}" if whole or not seconds else "<0:01"


def capture_time(q):
    """Split a coverage summary into seconds for each of PARTS, and the main causes as text."""
    causes = Counter()
    for seconds in (q.camera_loss_cause_seconds, q.lost_frame_cause_seconds, q.missed_detection_cause_seconds,
                    q.quality_abstention_cause_seconds, q.unavailable_cause_seconds):
        causes.update(seconds)
    unnamed, unopened = causes.pop("unknown_abstention", 0), causes.pop("unknown_unavailable", 0)
    parts = (q.fresh_reading_seconds, q.warmup_seconds,
             q.missed_detection_seconds + q.quality_abstention_seconds - unnamed,
             q.camera_loss_seconds + q.lost_frame_seconds, q.unavailable_seconds - unopened, unnamed + unopened)
    return parts, [f"{CAUSES.get(name, name.replace('_', ' '))} {minutes(seconds)}"
                   for name, seconds in causes.most_common(3) if seconds >= .5]


def local(t):
    return datetime.fromtimestamp(t).strftime("%H:%M:%S")


def box(p, x, y, w, h, color=PANEL, r=15):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)


def font(p, size, bold=False):
    f = QFont("Helvetica Neue")
    f.setPixelSize(size)
    f.setWeight(QFont.DemiBold if bold else QFont.Normal)
    p.setFont(f)
    return p.fontMetrics()


def label(p, x, y, text, size=14, color=INK, bold=False, width=0):
    metrics = font(p, size, bold)
    p.setPen(QColor(color))
    if width:
        text = metrics.elidedText(text, Qt.ElideRight, width)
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
        label(p, 192, 348, "One person only.", 14, SOFT)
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
    hint = ui.isp_hint() if hasattr(ui, "isp_hint") else None
    if hint:
        label(p, 43, 400, hint, 11, GOLD, width=430)


def timeline(p, session):
    box(p, 506, 424, 550, 215)
    label(p, 527, 448, "Session  /  BPM", 16, bold=True)
    for x, c, title in [(830, MINT, "Camera"), (931, BLUE, "Watch")]:
        dot(p, x, 443, c)
        label(p, x+10, 448, title, 13, SOFT)
    series = session.windows
    # Cap rendering cost for long desk sessions. Metrics cover the entire session.
    if len(series) > 900:
        series = series[-900:]
        label(p, 675, 448, "Latest 900", 12, SOFT)
    values = [v for row in series for v in (row.camera, row.watch) if v is not None]
    if values:
        lo, hi = int(min(values))-3, int(max(values))+4
        for i, v in enumerate((hi, lo)):
            label(p, 526, 466+48*i, str(v), 12, SOFT)
            box(p, 560, 461+48*i, 472, 1, LINE, 0)
        first, last = series[0].end, series[-1].end
        label(p, 560, 524, local(first), 12, SOFT)
        if last > first:
            label(p, 981, 524, local(last), 12, SOFT)
        for row in series:
            x = 560 + 472*(row.end-first)/max(1, last-first)
            if row.camera is not None:
                cy = 509 - 48*(row.camera-lo)/(hi-lo)
                if row.watch is not None:
                    wy = 509 - 48*(row.watch-lo)/(hi-lo)
                    box(p, x-1, min(wy, cy), 2, abs(wy-cy), BLUE, 0)
                    dot(p, x, wy, BLUE, 5)
                dot(p, x, cy, GOLD if getattr(row, "is_early_or_masked", False) else MINT, 3)
    else:
        label(p, 527, 490, "Accepted camera estimates will appear here.", 15, SOFT)
    box(p, 527, 531, 508, 1, LINE, 0)
    n, mae, bias = session.stats()
    label(p, 527, 548, f"{n} provisional pair{'s' * (n != 1)} (not accuracy)", 14, bold=True)
    label(p, 795, 548, f"MAE   {mae:.1f} BPM" if n else "MAE   —", 14, SOFT)
    label(p, 916, 548, f"Bias   {bias:+.1f} BPM" if n else "Bias   —", 14, SOFT)


def coverage(p, q):
    """Capture time, apart from the pairs. A reading can be on screen all session and still be wrong."""
    seconds, causes = capture_time(q)
    parts = [(color, s, f"{name} {minutes(s)}") for (name, color), s in zip(PARTS, seconds) if s > 0 or name == "Fresh"]
    box(p, 527, 572, 508, 1, LINE, 0)
    label(p, 527, 589, "Capture coverage (not accuracy)", 14, bold=True)
    early_s = getattr(q, "early_provisional_seconds", 0.0)
    if early_s > 0.0:
        full_s = getattr(q, "full_fresh_reading_seconds", max(0.0, q.fresh_reading_seconds - early_s))
        label(p, 745, 589, f"Early · provisional {minutes(early_s)}   ·   Full {minutes(full_s)}", 12, GOLD, width=290)
    else:
        label(p, 795, 589, "Fresh   =   current reading only", 12, SOFT)
    bar = [(color, s) for color, s, _ in parts if s > 0] or [(LINE, 1)]
    room = 508 - 2*(len(bar)-1)
    widths = [max(2, room*s/sum(s for _, s in bar)) for _, s in bar]
    widths[widths.index(max(widths))] -= sum(widths) - room  # Slivers stay visible. The longest part gives way.
    x = 527
    for (color, _), w in zip(bar, widths):
        box(p, x, 596, w, 5, color, min(2, w/2))
        x += w + 2
    for size in (12, 11, 10):  # Smaller only when hours in every part would not fit.
        widths = [12 + font(p, size).horizontalAdvance(text) for *_, text in parts]
        gap = min(12, (508 - sum(widths))/max(1, len(parts)-1))
        if gap >= 5:
            break
    x = 531
    for (color, _, text), w in zip(parts, widths):
        if color == LINE:
            dot(p, x, 611, SLATE, 4)
        dot(p, x, 611, color, 3)
        label(p, x+8, 615, text, size)
        x += w + gap
    if causes:
        label(p, 527, 630, "Main causes   " + "   ·   ".join(causes), 12, SOFT, width=508)


def draw(ui):
    p = QPainter(ui)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.fillRect(ui.rect(), QColor(BG))
    p.scale(ui.width()/WIDTH, ui.height()/HEIGHT)
    r = ui.result
    label(p, 25, 45, "MirrXor", 28, MINT, True)
    if not getattr(ui, "public", False):
        label(p, 151, 44, "Camera × Apple Watch", 18, INK, True)
    label(p, 380, 43, "RESEARCH ONLY   ·   May be inaccurate", 13, GOLD, True)
    preview(p, ui, r)
    box(p, 24, 420, 466, 276)
    label(p, 43, 450, "Optical trace", 16, bold=True)
    label(p, 251, 449, "Mean green intensity  ·  valid frames", 12, SOFT)
    plot(p, 44, 470, 426, 60, r.get("trace", []), MINT)
    title = "Experimental POS spectrum" if getattr(ui, "public", False) else "Model ranking scores"
    label(p, 43, 570, title, 16, bold=True)
    axis, scores = r.get("bpm_axis", []), r.get("scores", [])
    bpm = r.get("bpm") if r.get("status") == "accepted" else None
    peak = axis.index(bpm) if bpm in axis else None
    label(p, 322, 569, f"Peak   {bpm:g} BPM" if peak is not None else "No selection", 14, MINT)
    plot(p, 44, 593, 426, 60, scores, BLUE, peak)
    if axis:
        for x, v in ((44, axis[0]), (240, axis[len(axis)//2]), (421, axis[-1])):
            label(p, x, 679, f"{v:g}", 12, SOFT)
    box(p, 506, 78, 550, 141)
    prior = ui.previous_estimate() if getattr(ui, "public", False) else None
    label(p, 527, 108, "Last camera estimate" if prior else "Live camera estimate", 16, bold=True)
    progress = r.get("progress", 0)
    label(p, 861, 108, f"{progress*20:4.1f} / 20 s window", 14, SOFT)
    shown = prior[0] if prior else bpm
    label(p, 526, 176, f"{shown:g}" if shown is not None else "—", 52, SOFT if prior else MINT, True)
    label(p, 639, 174, "BPM", 14, SOFT, True)
    status = (ui.status_headline() if hasattr(ui, "status_headline")
              else r.get("status", "Starting" if ui.proc else "Camera off"))
    is_provisional_live = (
        bpm is not None
        and (bool(r.get("early")) or bool(r.get("masked")) or bool(r.get("provisional")))
    )
    if prior:
        label(p, 710, 158, f"{prior[1]}s ago · waiting for clear frames", 14, SOFT, width=325)
    else:
        headline_color = GOLD if (bpm is None or is_provisional_live) else MINT
        label(p, 710, 147, status.replace("_", " ").replace("+", " · ").capitalize(),
              16, headline_color, True, 325)
        label(p, 710, 174, ui.guidance(), 13, SOFT, width=325)
    box(p, 527, 197, 508, 5, LINE, 2)
    box(p, 527, 197, progress*508, 5, MINT, 2)
    box(p, 506, 235, 550, 173)
    label(p, 527, 267, "Apple Watch", 16, bold=True)
    label(p, 527, 289, ui.watch_status(), 13, BLUE, True, 506)
    label(p, 527, 306, ui.note, 12, SOFT, width=506)
    box(p, 527, 310, 508, 1, LINE)
    pair = ui.session.latest_pair()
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
    typed = s.typed_count()
    apart = f"   ·   {typed} typed left out" if 0 < typed < len(s.pairs) else ""
    label(p, 527, 565, f"{elapsed//60:02d}:{elapsed%60:02d}   ·   {s.usable}/{len(s.windows)} usable windows   ·   "
          f"{len(s.overlap)} Watch overlaps   ·   {s.usable-len(s.pairs)} unlabeled{apart}", 12, SOFT, width=520)
    coverage(p, ui.quality_summary())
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
    label(p, 26, 705, "Built by Blood", 13, SOFT, True)
    p.end()
