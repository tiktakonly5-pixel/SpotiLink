from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from . import theme as t
from .theme import theme


def draw_logo(painter: QPainter, box: QRectF, accent: QColor | None = None, eye: bool = True) -> None:
    accent = QColor(accent or theme.accent)
    painter.save()
    painter.translate(box.topLeft())
    painter.scale(box.width() / 100, box.height() / 100)

    shade = QLinearGradient(20, 0, 80, 100)
    shade.setColorAt(0, t.mix(accent, t.INK, 0.22))
    shade.setColorAt(1, t.mix(accent, QColor("#000000"), 0.12))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(shade)
    painter.drawEllipse(QRectF(0, 0, 100, 100))

    ink = QColor("#07110b")
    body = QPainterPath(QPointF(68, 32))
    body.cubicTo(60, 20, 31, 20, 32, 37)
    body.cubicTo(33, 53, 69, 45, 69, 63)
    body.cubicTo(69, 80, 40, 81, 28, 68)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(ink, 14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPath(body)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ink)
    painter.drawEllipse(QPointF(68.5, 33), 9.4, 8.6)
    if eye:
        painter.setBrush(t.mix(accent, t.INK, 0.45))
        painter.drawEllipse(QPointF(70.5, 31), 2.9, 2.9)
    painter.restore()


def logo_image(size: int, accent: QColor | None = None) -> QImage:
    # draw big, then shrink, looks cleaner
    big = QImage(size * 4, size * 4, QImage.Format.Format_ARGB32_Premultiplied)
    big.fill(Qt.GlobalColor.transparent)
    painter = t.smooth(QPainter(big))
    margin = size // 30 * 4
    draw_logo(painter, QRectF(margin, margin, size * 4 - margin * 2, size * 4 - margin * 2), accent, eye=size >= 32)
    painter.end()
    return big.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)


def app_icon() -> QIcon:
    result = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        result.addPixmap(QPixmap.fromImage(logo_image(size)))
    return result


class Logo(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.face = t.font(19, t.HEAVY, -2)
        self.setFixedSize(QSize(38 + round(t.text_width("SpotiLink", self.face)) + 8, 40))
        self.setProperty("dragsWindow", True)
        theme.changed.connect(self.update)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        draw_logo(painter, QRectF(0, 5, 30, 30))
        t.draw_text(painter, QRectF(39, 0, self.width() - 39, 40), "SpotiLink", self.face, t.INK)
