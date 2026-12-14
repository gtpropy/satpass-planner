"""Draw the application icon (run once: python packaging/make_icon.py)."""

from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen

app = QGuiApplication([])
image = QImage(1024, 1024, QImage.Format.Format_ARGB32)
image.fill(Qt.GlobalColor.transparent)
p = QPainter(image)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.setPen(Qt.PenStyle.NoPen)
p.setBrush(QColor("#1f3a5f"))
p.drawRoundedRect(QRectF(40, 40, 944, 944), 210, 210)

p.setBrush(QColor("#3b82f6"))  # planet
p.drawEllipse(QPointF(512, 512), 190, 190)

p.translate(512, 512)
p.rotate(-28)
p.setBrush(Qt.BrushStyle.NoBrush)
p.setPen(QPen(QColor("#e2ecfa"), 30))
p.drawEllipse(QPointF(0, 0), 390, 160)  # orbit
p.setPen(Qt.PenStyle.NoPen)
p.setBrush(QColor("#fbbf24"))  # satellite
p.drawEllipse(QPointF(338, -80), 66, 66)
p.end()

target = Path(__file__).resolve().parents[1] / "assets" / "icon.png"
target.parent.mkdir(exist_ok=True)
image.save(str(target))
print(target)
