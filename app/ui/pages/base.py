from PySide6.QtCore import QEasingCurve, QRectF, QSize, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ...core.artwork import tint
from .. import theme as t
from ..hub import Hub
from ..icons import icon
from ..kit import Align, Ease, Paragraph, PillButton, PlayButton, SmoothScroll, add_button
from ..theme import theme


class Canvas(QWidget):
    def __init__(self, reach: int = 360, parent=None):
        super().__init__(parent)
        self.reach = reach
        self.color = QColor(t.PANEL)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        area = event.rect()
        painter.fillRect(area, t.PANEL)
        if area.top() < self.reach:
            shade = QLinearGradient(0, 0, 0, self.reach)
            for share in (0.0, 0.25, 0.5, 0.75, 1.0):
                shade.setColorAt(share, t.mix(self.color, t.PANEL, share**0.82))
            painter.fillRect(0, 0, self.width(), self.reach, shade)
            painter.drawTiledPixmap(0, 0, self.width(), self.reach, t.grain())


class Page(SmoothScroll):
    SIDE = 28

    def __init__(self, hub: Hub, reach: int = 360):
        super().__init__()
        self.hub = hub
        self.canvas = Canvas(reach)
        self.setWidget(self.canvas)
        self.column = QVBoxLayout(self.canvas)
        self.column.setContentsMargins(0, 26, 0, 36)
        self.column.setSpacing(0)
        self._stale = True
        self._soon = QTimer(self, singleShot=True, interval=0)
        self._soon.timeout.connect(self._refresh_if_visible)
        self._shade = QVariantAnimation(self, duration=380, easingCurve=QEasingCurve.Type.OutCubic)
        self._shade.valueChanged.connect(self._set_color)

    def add(self, widget: QWidget, side: int = SIDE) -> None:
        row = QHBoxLayout()
        row.setContentsMargins(side, 0, side, 0)
        row.addWidget(widget)
        self.column.addLayout(row)

    def invalidate(self, *_) -> None:
        self._stale = True
        self._soon.start()

    def _refresh_if_visible(self) -> None:
        if self._stale and self.isVisible():
            self._stale = False
            self.refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._refresh_if_visible()

    def refresh(self) -> None:
        raise NotImplementedError

    def _set_color(self, color: QColor) -> None:
        self.canvas.color = color
        self.canvas.update(0, 0, self.canvas.width(), self.canvas.reach)
        self.color_changed(color)

    def color_changed(self, color: QColor) -> None:
        pass

    def set_tint(self, color: str | QColor, animate: bool = True, strength: float = 0.34) -> None:
        if not self.hub.settings["cover_tint"]:
            color = "#4a4a4a"
        target = tint(color, strength)
        if target == self._shade.endValue():
            return
        self._shade.stop()
        self._shade.setStartValue(self.canvas.color)
        self._shade.setEndValue(target)
        if animate and self.isVisible():
            self._shade.start()
        else:
            self._set_color(target)


class EmptyState(QWidget):
    def __init__(self, name: str, title: str, text: str, button: str = "", action=None, parent=None):
        super().__init__(parent)
        column = QVBoxLayout(self)
        column.setContentsMargins(20, 56, 20, 40)
        column.setSpacing(0)
        column.addWidget(Badge(name), 0, Align.AlignHCenter)
        column.addSpacing(20)
        self.title = Paragraph(title, 24, t.INK, t.HEAVY, Align.AlignHCenter, 1.3)
        self.text = Paragraph(text, 15, t.SOFT, align=Align.AlignHCenter)
        for block, width in ((self.title, 520), (self.text, 420)):
            block.setFixedWidth(width)
            column.addWidget(block, 0, Align.AlignHCenter)
            column.addSpacing(8)
        self.button: PillButton | None = None
        if button:
            column.addSpacing(14)
            self.button = PillButton(button, "light", height=44)
            self.button.clicked.connect(lambda: action())
            add_button(column, self.button, Align.AlignHCenter)

    def say(self, title: str, text: str, button: bool = True) -> None:
        self.title.set_text(title)
        self.text.set_text(text)
        if self.button:
            self.button.setVisible(button)


class Badge(QWidget):
    def __init__(self, name: str, size: int = 84, color: QColor | None = None, parent=None):
        super().__init__(parent)
        self.name, self.color = name, color
        self.setFixedSize(QSize(size, size))
        theme.changed.connect(self.update)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        color = self.color or theme.accent
        t.fill_round(painter, self.rect(), self.width() / 2, t.faded(color, 0.13))
        t.draw_centered(painter, QRectF(self.rect()).center(), icon(self.name, round(self.width() * 0.42), color, 2, ratio=self.devicePixelRatioF()))


class StickyBar(QWidget):
    HEIGHT = 62

    def __init__(self, page: Page, threshold: int = 210):
        super().__init__(page)
        self.page, self.threshold = page, threshold
        self.title = ""
        self.color = QColor(t.PANEL)
        self.play = PlayButton(40, self)
        self.play.move(22, 8)
        self.play.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.shown = Ease(self, 160, step=self._step)
        page.verticalScrollBar().valueChanged.connect(self._scrolled)
        self.hide()

    def _scrolled(self, value: int) -> None:
        if value > self.threshold:
            self.show()
            self.raise_()
            self.shown.to(1)
        else:
            self.shown.to(0)

    def _step(self) -> None:
        self.play.setVisible(self.shown.now > 0.6)
        if self.shown.now <= 0.01 and not self.shown.target:
            self.hide()
        self.update()

    def mousePressEvent(self, event) -> None:
        event.accept()

    def wheelEvent(self, event) -> None:
        self.page.wheelEvent(event)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        painter.setOpacity(self.shown.now)
        painter.fillRect(self.rect(), t.mix(self.color, t.PANEL, 0.35))
        painter.drawTiledPixmap(self.rect(), t.grain())
        t.draw_text(painter, QRectF(84, 0, self.width() - 110, self.HEIGHT), self.title, t.font(22, t.HEAVY, -1.5), t.INK)


def fitting_font(text: str, width: float, sizes=(84, 68, 54, 42, 32)):
    for size in sizes:
        face = t.font(size, t.HEAVY, -3)
        if t.text_width(text, face) <= width:
            return face
    return t.font(sizes[-1], t.HEAVY, -3)
