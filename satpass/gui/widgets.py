"""Custom widgets: sky plot, summary card, guided tour overlay."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

from PyQt6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class SkyPlot(QWidget):
    """Polar view of the sky: centre is straight overhead, the edge is the horizon."""

    def __init__(self):
        super().__init__()
        self.points: list[tuple[float, float]] = []
        self.setMinimumSize(230, 230)

    def set_track(self, azimuths, elevations):
        self.points = [(float(a), float(e)) for a, e in zip(azimuths, elevations)]
        self.update()

    def clear(self):
        self.points = []
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = min(self.width(), self.height()) / 2 - 34
        centre = QPointF(self.width() / 2, self.height() / 2)

        painter.setBrush(QColor("white"))
        painter.setPen(QPen(QColor("#9fb0c8"), 1.2))
        painter.drawEllipse(centre, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor("#d5deea"), 1))
        for elevation in (30, 60):
            r = radius * (90 - elevation) / 90
            painter.drawEllipse(centre, r, r)
            painter.drawText(QPointF(centre.x() + 3, centre.y() - r - 2), f"{elevation}°")
        painter.drawLine(QPointF(centre.x() - radius, centre.y()), QPointF(centre.x() + radius, centre.y()))
        painter.drawLine(QPointF(centre.x(), centre.y() - radius), QPointF(centre.x(), centre.y() + radius))
        painter.setPen(QColor("#1f3a5f"))
        for label, az in (("N", 0), ("E", 90), ("S", 180), ("W", 270)):
            a = math.radians(az)
            x = centre.x() + (radius + 11) * math.sin(a)
            y = centre.y() - (radius + 11) * math.cos(a)
            painter.drawText(QRectF(x - 10, y - 10, 20, 20), Qt.AlignmentFlag.AlignCenter, label)

        if not self.points:
            painter.setPen(QColor("#8b98ab"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Select a pass")
            return

        def place(az, el) -> QPointF:
            r = radius * (90 - max(el, 0)) / 90
            a = math.radians(az)
            return QPointF(centre.x() + r * math.sin(a), centre.y() - r * math.cos(a))

        path = QPainterPath(place(*self.points[0]))
        for point in self.points[1:]:
            path.lineTo(place(*point))
        painter.setPen(QPen(QColor("#2563eb"), 2.5))
        painter.drawPath(path)

        highest = max(range(len(self.points)), key=lambda i: self.points[i][1])
        for index, color, label in ((0, "#15803d", "AOS"), (highest, "#d97706", "MAX"),
                                    (len(self.points) - 1, "#b91c1c", "LOS")):  # fmt: skip
            spot = place(*self.points[index])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawEllipse(spot, 5, 5)
            painter.setPen(QColor(color))
            painter.drawText(spot + QPointF(7, -5), label)


class Card(QFrame):
    def __init__(self, label: str):
        super().__init__()
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(2)
        self.value = QLabel("-")
        self.value.setObjectName("cardValue")
        caption = QLabel(label)
        caption.setObjectName("cardLabel")
        layout.addWidget(self.value)
        layout.addWidget(caption)


@dataclass
class TourStep:
    title: str
    text: str
    target: Callable[[], QWidget | None] = lambda: None
    before: Callable[[], None] = lambda: None


class Tour(QWidget):
    """Dims the window, highlights one control at a time and explains it."""

    finished = pyqtSignal()

    def __init__(self, window: QWidget, steps: list[TourStep]):
        super().__init__(window)
        self.steps, self.index = steps, 0
        self.hole = QRect()

        self.bubble = QFrame(self)
        self.bubble.setObjectName("bubble")
        self.bubble.setFixedWidth(360)
        layout = QVBoxLayout(self.bubble)
        layout.setContentsMargins(16, 14, 16, 12)
        self.title = QLabel()
        self.title.setObjectName("bubbleTitle")
        self.title.setWordWrap(True)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.counter = QLabel()
        self.counter.setObjectName("cardLabel")
        buttons = QHBoxLayout()
        self.skip = QPushButton("Close tutorial")
        self.back = QPushButton("Back")
        self.next = QPushButton("Next")
        self.next.setObjectName("primary")
        self.skip.clicked.connect(self.finish)
        self.back.clicked.connect(lambda: self.show_step(self.index - 1))
        self.next.clicked.connect(self._advance)
        buttons.addWidget(self.skip)
        buttons.addStretch()
        buttons.addWidget(self.back)
        buttons.addWidget(self.next)
        for widget in (self.title, self.text, self.counter):
            layout.addWidget(widget)
        layout.addLayout(buttons)

        window.installEventFilter(self)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def start(self):
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self.setFocus()
        self.show_step(0)

    def finish(self):
        self.parentWidget().removeEventFilter(self)
        self.hide()
        self.finished.emit()
        self.deleteLater()

    def _advance(self):
        if self.index + 1 >= len(self.steps):
            self.finish()
        else:
            self.show_step(self.index + 1)

    def show_step(self, index: int):
        self.index = index
        step = self.steps[index]
        step.before()
        self.title.setText(step.title)
        self.text.setText(step.text)
        self.counter.setText(f"Step {index + 1} of {len(self.steps)}")
        self.back.setEnabled(index > 0)
        self.next.setText("Finish" if index == len(self.steps) - 1 else "Next")
        self._layout()

    def _layout(self):
        target = self.steps[self.index].target()
        if target is not None and target.isVisible():
            # Make sure page changes made by `before` have been laid out first.
            target.window().layout().activate()
            top_left = self.mapFromGlobal(target.mapToGlobal(target.rect().topLeft()))
            self.hole = QRect(top_left, target.size()).adjusted(-6, -6, 6, 6)
        else:
            self.hole = QRect()
        self.bubble.layout().activate()
        self.bubble.adjustSize()
        width, height = self.bubble.width(), self.bubble.sizeHint().height()
        height = max(height, self.bubble.layout().heightForWidth(width))
        self.bubble.resize(width, height)
        area, hole = self.rect(), self.hole
        if hole.isNull():
            x, y = (area.width() - width) // 2, (area.height() - height) // 2
        elif area.bottom() - hole.bottom() > height + 14:
            x, y = hole.left(), hole.bottom() + 12
        elif hole.top() > height + 14:
            x, y = hole.left(), hole.top() - height - 12
        elif area.right() - hole.right() > width + 14:
            x, y = hole.right() + 12, hole.top()
        else:  # target fills the window: sit inside it, bottom right
            x, y = area.right() - width - 20, area.bottom() - height - 20
        x = max(10, min(x, area.width() - width - 10))
        y = max(10, min(y, area.height() - height - 10))
        self.bubble.move(x, y)
        self.update()

    def eventFilter(self, obj, event):
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
            self._layout()
        return False

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.finish()
        elif event.key() in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._advance()
        elif event.key() == Qt.Key.Key_Left and self.index:
            self.show_step(self.index - 1)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shade = QPainterPath()
        shade.addRect(QRectF(self.rect()))
        if not self.hole.isNull():
            cut = QPainterPath()
            cut.addRoundedRect(QRectF(self.hole), 10, 10)
            shade = shade.subtracted(cut)
        painter.fillPath(shade, QColor(10, 20, 40, 150))
        if not self.hole.isNull():
            painter.setPen(QPen(QColor("#60a5fa"), 3))
            painter.drawRoundedRect(QRectF(self.hole), 10, 10)
