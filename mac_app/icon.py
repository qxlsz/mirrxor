"""Generate the private package icon from vector geometry during the build."""
from pathlib import Path
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen

folder = Path(".private/Pulse.iconset")
folder.mkdir(exist_ok=True)
for size in (16, 32, 128, 256, 512):
    for scale in (1, 2):
        n = size * scale
        image = QImage(n, n, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        painter.scale(n / 100, n / 100)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        gradient = QLinearGradient(0, 7, 0, 93)
        gradient.setColorAt(0, QColor("#273950"))
        gradient.setColorAt(1, QColor("#0a121f"))
        painter.setBrush(gradient)
        painter.drawRoundedRect(QRectF(7, 7, 86, 86), 21, 21)
        path = QPainterPath(QPointF(21, 51))
        path.lineTo(31, 51)
        path.cubicTo(42, 51, 39, 28, 46, 28)
        path.cubicTo(53, 28, 50, 72, 57, 72)
        path.cubicTo(64, 72, 61, 51, 70, 51)
        path.lineTo(79, 51)
        painter.strokePath(path, QPen(QColor("#58e4bd"), 6, Qt.SolidLine, Qt.RoundCap))
        painter.end()
        suffix = "@2x" if scale == 2 else ""
        image.save(str(folder / f"icon_{size}x{size}{suffix}.png"))
