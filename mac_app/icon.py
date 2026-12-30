"""Generate the package icon during the build from assets/MirrXor-icon.svg.

The SVG is the single source for the emblem. It holds one backing rectangle and
one translated, scaled group of polygons, which is all this script reads.
"""
import re
from pathlib import Path
from xml.etree import ElementTree
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPolygonF

SVG = "{http://www.w3.org/2000/svg}"
art = ElementTree.parse(Path(__file__).resolve().parent / "assets" / "MirrXor-icon.svg").getroot()
canvas = float(art.get("viewBox").split()[3])
rect = art.find(SVG + "rect")
group = art.find(SVG + "g")
dx, dy, zoom = map(float, re.fullmatch(
    r"translate\(([\d.]+) ([\d.]+)\) scale\(([\d.]+)\)", group.get("transform")).groups())
shapes = [(QColor(polygon.get("fill")),
           QPolygonF([QPointF(*map(float, point.split(","))) for point in polygon.get("points").split()]))
          for polygon in group.findall(SVG + "polygon")]

folder = Path(".private/Pulse.iconset")
folder.mkdir(exist_ok=True)
for size in (16, 32, 128, 256, 512):
    for scale in (1, 2):
        n = size * scale
        image = QImage(n, n, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        painter.scale(n / canvas, n / canvas)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(rect.get("fill")))
        x, y, width, height, radius = (float(rect.get(key)) for key in ("x", "y", "width", "height", "rx"))
        painter.drawRoundedRect(QRectF(x, y, width, height), radius, radius)
        painter.translate(dx, dy)
        painter.scale(zoom, zoom)
        for color, polygon in shapes:
            painter.setBrush(color)
            painter.drawPolygon(polygon)
        painter.end()
        suffix = "@2x" if scale == 2 else ""
        image.save(str(folder / f"icon_{size}x{size}{suffix}.png"))
