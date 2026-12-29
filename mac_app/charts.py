"""Qt drawing for the live preview and session dashboard."""
from datetime import datetime
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

BG, PANEL, LINE = "#0c121a", "#151e2a", "#2a3646"
INK, SOFT, MINT, BLUE, GOLD = "#f1f6ff", "#a4b5cc", "#58e4bd", "#99adff", "#ffbd82"
CORAL, SLATE, VIOLET = "#ff8e7a", "#8b9cb3", "#d98cff"
WIDTH, HEIGHT = 1080, 724

_CAUSE_LABELS = {
    "frozen": "frozen",
    "camera_disconnected": "disconnected",
    "camera_stalled": "stalled",
    "camera_time_jumped": "time jump",
    "clock_changed": "clock jump",
    "capture_failed": "capture fail",
    "camera_permission_revoked": "perm revoked",
    "gap": "gap",
    "repeated_frame": "repeated",
    "low_fps": "low fps",
    "short": "short win",
    "non_monotonic_timestamp": "clock order",
    "face": "no face",
    "multiple_faces": "multi face",
    "cut": "scene cut",
    "motion": "motion",
    "compression_or_low_resolution": "low res",
    "color_jump": "color jump",
    "flat": "flat signal",
    "outside_band": "out of band",
    "stale_chroma": "stale chroma",
    "edge": "edge rate",
    "temporal_noise": "noise",
    "spatial_correlation": "lighting",
    "unstable": "unstable",
    "pos_disagreement": "pos mismatch",
    "weak_consensus": "weak consensus",
    "weak_peak": "weak peak",
    "competing_peak": "competing peak",
    "stale_reading": "stale reading",
    "permission_pending": "perm pending",
    "permission_denied": "perm denied",
    "permission_restricted": "restricted",
    "permission_timeout": "perm timeout",
    "relaunch_required": "restart req",
    "camera_bridge_missing": "bridge missing",
    "rosetta_translation": "rosetta",
    "unsupported_architecture": "arch",
    "macos_version_unknown": "os unknown",
    "macos_too_old": "os too old",
    "metal_unavailable": "no metal",
    "missing_camera_usage_description": "plist missing",
    "compatibility_blocked": "compat",
    "no_camera": "no camera",
    "camera_unavailable": "cam unavail",
    "model_unavailable": "model unavail",
    "startup_timeout": "start timeout",
}

_UNKNOWN_ABSTENTION_CAUSES = ("unknown_abstention",)
_UNKNOWN_UNAVAILABLE_CAUSES = ("unknown_unavailable", "permission_unknown")


def format_duration(seconds):
    seconds = max(0.0, float(seconds))
    if seconds == 0.0:
        return "0s"
    if seconds < 10.0:
        return f"{seconds:.1f}s"
    whole = int(round(seconds))
    if whole < 60:
        return f"{whole}s"
    return f"{whole // 60}:{whole % 60:02d}"


def coverage_view(summary, *, elapsed_seconds=0):
    """Build privacy-safe, accuracy-distinct coverage copy and bar segments."""
    if summary is None:
        return {
            "fresh_seconds": 0.0,
            "warmup_seconds": 0.0,
            "capture_loss_seconds": 0.0,
            "withheld_seconds": 0.0,
            "unavailable_seconds": 0.0,
            "unknown_seconds": 0.0,
            "unknown_count": 0,
            "has_unknown": False,
            "summary_line": "Fresh 0s  ·  Warmup 0s  ·  Capture loss 0s  ·  Withheld 0s",
            "detail_line": (
                f"Coverage tracks capture state, not BPM accuracy  ·  "
                f"{int(elapsed_seconds)//60:02d}:{int(elapsed_seconds)%60:02d} elapsed"
            ),
            "segments": [],
        }

    unknown_abst_s = sum(
        summary.quality_abstention_cause_seconds.get(k, 0.0)
        for k in _UNKNOWN_ABSTENTION_CAUSES
    )
    unknown_unavail_s = sum(
        summary.unavailable_cause_seconds.get(k, 0.0)
        for k in _UNKNOWN_UNAVAILABLE_CAUSES
    )
    unknown_s = unknown_abst_s + unknown_unavail_s
    unknown_count = sum(
        summary.quality_abstention_cause_counts.get(k, 0)
        for k in _UNKNOWN_ABSTENTION_CAUSES
    ) + sum(
        summary.unavailable_cause_counts.get(k, 0)
        for k in _UNKNOWN_UNAVAILABLE_CAUSES
    )

    fresh_s = summary.fresh_reading_seconds
    warmup_s = summary.warmup_seconds
    loss_s = summary.camera_loss_seconds + summary.lost_frame_seconds
    withheld_s = max(
        0.0,
        summary.missed_detection_seconds + summary.quality_abstention_seconds - unknown_abst_s,
    )
    unavail_s = max(0.0, summary.unavailable_seconds - unknown_unavail_s)
    unavail_count = max(
        0,
        summary.unavailable_events
        - sum(
            summary.unavailable_cause_counts.get(k, 0)
            for k in _UNKNOWN_UNAVAILABLE_CAUSES
        ),
    )

    has_unknown = unknown_s > 0.0 or unknown_count > 0
    loss_label = "Loss" if (unavail_s > 0.0 or unavail_count > 0) and has_unknown else "Capture loss"
    parts = [
        f"Fresh {format_duration(fresh_s)}",
        f"Warmup {format_duration(warmup_s)}",
        f"{loss_label} {format_duration(loss_s)}",
        f"Withheld {format_duration(withheld_s)}",
    ]
    if unavail_s > 0.0:
        parts.append(f"Unavail {format_duration(unavail_s)}")
    elif unavail_count > 0:
        parts.append(f"Unavail ({unavail_count})")
    if unknown_s > 0.0:
        parts.append(f"Unknown {format_duration(unknown_s)}")
    elif unknown_count > 0:
        parts.append(f"Unknown ({unknown_count})")
    summary_line = "  ·  ".join(parts)

    cause_items = []
    for sec_map, cnt_map, excluded in (
        (summary.camera_loss_cause_seconds, summary.camera_loss_cause_counts, ()),
        (summary.lost_frame_cause_seconds, summary.lost_frame_cause_counts, ()),
        (summary.missed_detection_cause_seconds, summary.missed_detection_cause_counts, ()),
        (
            summary.quality_abstention_cause_seconds,
            summary.quality_abstention_cause_counts,
            _UNKNOWN_ABSTENTION_CAUSES,
        ),
        (
            summary.unavailable_cause_seconds,
            summary.unavailable_cause_counts,
            _UNKNOWN_UNAVAILABLE_CAUSES,
        ),
    ):
        for key in set(sec_map) | set(cnt_map):
            if key in excluded:
                continue
            dur = sec_map.get(key, 0.0)
            cnt = cnt_map.get(key, 0)
            if dur > 0.0 or cnt > 0:
                label_text = _CAUSE_LABELS.get(key, key.replace("_", " "))
                text = f"{label_text} {format_duration(dur)}" if dur > 0.0 else f"{label_text} ({cnt})"
                cause_items.append((dur, cnt, text))
    cause_items.sort(key=lambda item: (-item[0], -item[1], item[2]))

    detail_parts = []
    if has_unknown:
        if unknown_s > 0.0:
            detail_parts.append(f"Unknown cause {format_duration(unknown_s)} ({unknown_count})")
        else:
            detail_parts.append(f"Unknown cause ({unknown_count})")
    if cause_items:
        max_causes = 2 if has_unknown else 3
        top = ", ".join(item[2] for item in cause_items[:max_causes])
        detail_parts.append(f"Causes: {top}")
    if summary.active_seconds > 0.0:
        post_warmup = summary.active_seconds - warmup_s - summary.unavailable_seconds
        if post_warmup > 0.0:
            detail_parts.append(f"Post-warmup fresh {summary.post_warmup_fresh_fraction * 100:.0f}%")
        else:
            detail_parts.append(f"Active {format_duration(summary.active_seconds)}")
    if not detail_parts:
        detail_line = (
            f"Coverage tracks capture state, not BPM accuracy  ·  "
            f"{int(elapsed_seconds)//60:02d}:{int(elapsed_seconds)%60:02d} elapsed"
        )
    else:
        detail_line = "  ·  ".join(detail_parts)

    segments = []
    if summary.active_seconds > 0.0:
        total = summary.active_seconds
        for value, color in (
            (fresh_s, MINT),
            (warmup_s, BLUE),
            (loss_s, CORAL),
            (withheld_s, GOLD),
            (unavail_s, SLATE),
            (unknown_s, VIOLET),
        ):
            if value > 0.0:
                segments.append((value / total, color))

    return {
        "fresh_seconds": fresh_s,
        "warmup_seconds": warmup_s,
        "capture_loss_seconds": loss_s,
        "withheld_seconds": withheld_s,
        "unavailable_seconds": unavail_s,
        "unknown_seconds": unknown_s,
        "unknown_count": unknown_count,
        "has_unknown": has_unknown,
        "summary_line": summary_line,
        "detail_line": detail_line,
        "segments": segments,
    }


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
    box(p, 506, 424, 550, 215)
    label(p, 527, 447, "Session  /  BPM", 15, bold=True)
    for x, c, title in [(830, MINT, "Camera"), (931, BLUE, "Watch")]:
        dot(p, x, 442, c)
        label(p, x+10, 447, title, 12, SOFT)
    series = session.windows
    # Cap rendering cost for long desk sessions. Metrics cover the entire session.
    if len(series) > 900:
        series = series[-900:]
        label(p, 675, 447, "Latest 900", 12, SOFT)
    values = [v for row in series for v in (row.camera, row.watch) if v is not None]
    if values:
        lo, hi = int(min(values))-3, int(max(values))+4
        for i, v in enumerate((hi, lo)):
            label(p, 526, 467+52*i, str(v), 11, SOFT)
            box(p, 560, 462+52*i, 472, 1, LINE, 0)
        first, last = series[0].end, series[-1].end
        label(p, 560, 533, local(first), 11, SOFT)
        if last > first:
            label(p, 981, 533, local(last), 11, SOFT)
        for row in series:
            x = 560 + 472*(row.end-first)/max(1, last-first)
            if row.camera is not None:
                cy = 514 - 52*(row.camera-lo)/(hi-lo)
                if row.watch is not None:
                    wy = 514 - 52*(row.watch-lo)/(hi-lo)
                    box(p, x-1, min(wy, cy), 2, abs(wy-cy), BLUE, 0)
                    dot(p, x, wy, BLUE, 4.5)
                dot(p, x, cy, MINT, 3)
    else:
        label(p, 527, 496, "Accepted camera estimates will appear here.", 14, SOFT)
    box(p, 527, 541, 508, 1, LINE, 0)
    n, mae, bias = session.stats()
    label(p, 527, 560, f"{n} provisional pair{'s' * (n != 1)}", 13, BLUE, True)
    label(p, 722, 560, f"MAE  {mae:.1f} BPM" if n else "MAE  —", 13, SOFT)
    label(p, 876, 560, f"Bias  {bias:+.1f} BPM" if n else "Bias  —", 13, SOFT)
    box(p, 527, 569, 508, 1, LINE, 0)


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
    q = ui.quality_summary() if hasattr(ui, "quality_summary") else None
    cov = coverage_view(q, elapsed_seconds=elapsed)
    label(p, 527, 587, "Capture coverage (not accuracy)", 12, MINT, True)
    label(
        p,
        734,
        587,
        f"{s.usable}/{len(s.windows)} usable win  ·  {len(s.overlap)} Watch  ·  {s.usable-len(s.pairs)} unlab{apart}",
        11,
        SOFT,
        width=301,
    )
    bar_x, bar_y, bar_w, bar_h = 527, 594, 508, 5
    box(p, bar_x, bar_y, bar_w, bar_h, LINE, 2)
    cursor = bar_x
    for idx, (frac, color) in enumerate(cov["segments"]):
        seg_w = (bar_x + bar_w - cursor) if idx == len(cov["segments"]) - 1 else max(2.0, frac * bar_w)
        seg_w = min(seg_w, bar_x + bar_w - cursor)
        if seg_w > 0:
            box(p, cursor, bar_y, seg_w, bar_h, color, 2)
            cursor += seg_w
    summary_size = 11 if len(cov["summary_line"]) > 74 else 12
    label(p, 527, 616, cov["summary_line"], summary_size, INK, False, 508)
    label(
        p,
        527,
        632,
        cov["detail_line"],
        11,
        GOLD if cov["has_unknown"] else SOFT,
        False,
        508,
    )
    if ui.active and ui.personal is not None and bpm is not None:
        label(p, 530, 193, f"Personal   {ui.personal:.1f}", 12, BLUE)
    privacy = "Profile saves numeric summaries" if ui.profile else "Hide or reset clears session"
    mode = "Private relay on" if ui.receiver else "On device"
    label(p, 508, 705, f"Camera only   ·   {mode}   ·   No recording   ·   {privacy}", 13, SOFT)
    if getattr(ui, "synthetic", False):
        box(p, 47, 130, 147, 26, "#233145", 6)
        label(p, 57, 148, "SYNTHETIC TEST", 13, GOLD, True)
    p.end()
