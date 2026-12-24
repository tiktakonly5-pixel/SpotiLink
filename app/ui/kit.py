from collections.abc import Callable

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QFont, QGuiApplication, QIcon, QKeySequence, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QBoxLayout,
    QFrame,
    QLineEdit,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QWidget,
    QWidgetItem,
)

from . import theme as t
from .icons import icon
from .theme import theme

Align = Qt.AlignmentFlag


class Ease(QVariantAnimation):
    """A number that moves smoothly."""

    def __init__(self, widget: QWidget, duration: int = 150, value: float = 0.0, step: Callable | None = None, curve=QEasingCurve.Type.OutCubic):
        super().__init__(widget)
        self.now = value
        self._widget = widget
        self.target = value
        self._step = step or widget.update
        self.setDuration(duration)
        self.setEasingCurve(curve)
        self.valueChanged.connect(self._tick)

    def _tick(self, value) -> None:
        self.now = value
        self._step()

    def to(self, target: float) -> None:
        if target == self.target:
            return
        self.target = target
        self.stop()
        if not self._widget.isVisible():
            self._tick(target)
            return
        self.setStartValue(float(self.now))
        self.setEndValue(float(target))
        self.start()

    def jump(self, value: float) -> None:
        self.stop()
        self.target = value
        self._tick(value)


class Clickable(QAbstractButton):
    focus_radius = 8.0
    room = 0  # extra space so buttons don't get cut off when they grow

    def __init__(self, parent=None, tip: str = ""):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.hover = Ease(self, 140)
        self.press = Ease(self, 90)
        self._focus_ring = False
        self.set_tip(tip)
        theme.changed.connect(self.update)

    def event(self, event) -> bool:
        return tips.handle(self, event) or super().event(event)

    def set_tip(self, tip: str) -> None:
        self.setToolTip(tip)
        if tip:
            self.setAccessibleName(tip)

    def enterEvent(self, event) -> None:
        self.hover.to(1)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.hover.to(0)
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:
        self.hover.jump(0)
        self.press.jump(0)
        super().hideEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.press.to(1)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self.press.to(0)
        super().mouseReleaseEvent(event)

    def focusInEvent(self, event) -> None:
        self._focus_ring = event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._focus_ring = False
        super().focusOutEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def seen(self) -> QRectF:
        return QRectF(self.rect()).adjusted(self.room, self.room, -self.room, -self.room)

    def put(self, x: int, y: int) -> None:
        self.move(x - self.room, y - self.room)

    def painter(self, grow: float = 0.0) -> QPainter:
        painter = t.smooth(QPainter(self))
        if not self.isEnabled():
            painter.setOpacity(0.4)
        scale = 1 + grow * self.hover.now - (grow + 0.03) * self.press.now if grow else 1.0
        if scale != 1.0:
            center = QRectF(self.rect()).center()
            painter.translate(center)
            painter.scale(scale, scale)
            painter.translate(-center)
        return painter

    def draw_focus(self, painter: QPainter, box: QRectF | None = None) -> None:
        if self._focus_ring:
            out = 2 if self.room else -1
            painter.resetTransform()
            painter.setOpacity(1)
            painter.setPen(QPen(t.INK, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect((box or self.seen()).adjusted(-out, -out, out, out), self.focus_radius, self.focus_radius)


class ButtonItem(QWidgetItem):
    """Layout item that ignores the extra space."""

    def __init__(self, button: Clickable):
        super().__init__(button)
        self.room = button.room

    def _visible(self, size: QSize) -> QSize:
        return (size - QSize(2, 2) * self.room).expandedTo(QSize(0, 0))

    def sizeHint(self) -> QSize:
        return self._visible(super().sizeHint())

    def minimumSize(self) -> QSize:
        return self._visible(super().minimumSize())

    def maximumSize(self) -> QSize:
        return self._visible(super().maximumSize())

    def setGeometry(self, cell: QRect) -> None:
        room, self.room = self.room, 0  # Qt asks for the size again
        super().setGeometry(cell.adjusted(-room, -room, room, room))
        self.room = room


def add_button(layout: QBoxLayout, button: Clickable, align: Qt.AlignmentFlag = Align(0)) -> None:
    """Use this for buttons that grow."""
    layout.addChildWidget(button)
    item = ButtonItem(button)
    item.setAlignment(align)
    layout.addItem(item)


class IconButton(Clickable):
    def __init__(self, name: str, tip: str = "", size: float = 20, box: int = 36, parent=None, fill=False, stroke=2.0, back: QColor | None = None, dot=False):
        super().__init__(parent, tip)
        self.name, self.size_, self.fill, self.stroke = name, size, fill, stroke
        self.back = back
        self.dot = dot
        self.on = False
        self.idle, self.lit = t.SOFT, t.INK
        self.room = 4 if back else 0
        self.focus_radius = box / 2 + 2
        self.setFixedSize(box + 2 * self.room, box + 2 * self.room)

    def set_icon(self, name: str, fill: bool | None = None) -> None:
        self.name = name
        if fill is not None:
            self.fill = fill
        self.update()

    def set_on(self, on: bool) -> None:
        self.on = on
        self.update()

    def paintEvent(self, _) -> None:
        painter = self.painter(0.06)
        box = self.seen()
        if self.back:
            t.fill_round(painter, box, box.height() / 2, t.mix(self.back, t.INK, 0.10 * self.hover.now))
        color = t.mix(theme.accent, theme.accent_light, self.hover.now) if self.on else t.mix(self.idle, self.lit, self.hover.now)
        t.draw_centered(painter, box.center(), icon(self.name, self.size_, color, self.stroke, self.fill, self.devicePixelRatioF()))
        self.draw_focus(painter)
        if self.on and self.dot:
            painter.resetTransform()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(box.center().x(), box.center().y() + self.size_ / 2 + 5), 2, 2)


class LikeButton(IconButton):
    def __init__(self, size: float = 18, box: int = 34, parent=None):
        super().__init__("heart", "Like", size, box, parent)
        self._pop = Ease(self, 320, 1.0, curve=QEasingCurve.Type.OutBack)

    def show_liked(self, liked: bool, animate: bool = False) -> None:
        if liked and not self.on and animate:
            self._pop.jump(0.55)
            self._pop.to(1.0)
        self.on = self.fill = liked
        self.set_tip("Remove from Liked Songs" if liked else "Add to Liked Songs")
        self.update()

    def paintEvent(self, _) -> None:
        painter = self.painter(0.06)
        center = QRectF(self.rect()).center()
        painter.translate(center)
        painter.scale(self._pop.now, self._pop.now)
        painter.translate(-center)
        color = t.mix(theme.accent, theme.accent_light, self.hover.now) if self.on else t.mix(self.idle, self.lit, self.hover.now)
        t.draw_centered(painter, center, icon("heart", self.size_, color, 2.0, self.on, self.devicePixelRatioF()))
        self.draw_focus(painter)


class PlayButton(Clickable):
    def __init__(self, size: int = 48, parent=None, light: bool = False, shadow: bool = False):
        super().__init__(parent, "Play")
        self.diameter, self.light, self.shadow = size, light, shadow
        self.playing = False
        margin = 14 if shadow else 3
        self.margin = margin
        self.focus_radius = size / 2 + margin
        self.setFixedSize(size + margin * 2, size + margin * 2)

    def set_playing(self, playing: bool) -> None:
        if playing != self.playing:
            self.playing = playing
            self.set_tip("Pause" if playing else "Play")
            self.update()

    def paintEvent(self, _) -> None:
        painter = self.painter(0.05)
        disc = QRectF(self.rect()).adjusted(self.margin, self.margin, -self.margin, -self.margin)
        if self.shadow:
            t.draw_shadow(painter, disc, round(self.diameter / 2), 10, 0.5, 4)
        back = t.INK if self.light else t.mix(theme.accent, theme.accent_light, self.hover.now)
        ink = QColor("#000000") if self.light else theme.on_accent
        t.fill_round(painter, disc, self.diameter / 2, back)
        glyph = round(self.diameter * 0.44)
        t.draw_centered(painter, disc.center(), icon("pause" if self.playing else "play", glyph, ink, 2, True, self.devicePixelRatioF()))
        self.draw_focus(painter)


class PillButton(Clickable):
    def __init__(self, text: str, kind: str = "accent", icon_name: str = "", height: int = 40, parent=None, size: float = 14):
        super().__init__(parent)
        self.setText(text)
        self.kind, self.icon_name, self.busy = kind, icon_name, False
        self.face = t.font(size, t.BOLD)
        self.focus_radius = height / 2 + 2
        self.tall, self.room = height, 4
        self.setFixedHeight(height + 2 * self.room)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._turn = QTimer(self, interval=16)
        self._turn.timeout.connect(self._spin)
        self._angle = 0

    def set_content(self, text: str, icon_name: str = "", busy: bool = False) -> None:
        self.setText(text)
        self.icon_name, self.busy = icon_name, busy
        self._turn.start() if busy else self._turn.stop()
        self.updateGeometry()
        self.update()

    def _spin(self) -> None:
        self._angle = (self._angle + 6) % 360
        self.update()

    def sizeHint(self) -> QSize:
        glyph = 26 if self.icon_name or self.busy else 0
        side = 0 if self.kind == "quiet" else self.tall * 0.9
        return QSize(round(t.text_width(self.text(), self.face) + glyph + side) + 2 + 2 * self.room, self.height())

    def paintEvent(self, _) -> None:
        painter = self.painter(0.025 if self.kind != "quiet" else 0.0)
        box, radius, hover = self.seen().adjusted(1, 1, -1, -1), self.tall / 2 - 1, self.hover.now
        ink = t.INK
        if self.kind == "accent":
            t.fill_round(painter, box, radius, t.mix(theme.accent, theme.accent_light, hover))
            ink = theme.on_accent
        elif self.kind == "light":
            t.fill_round(painter, box, radius, t.mix(QColor("#ededed"), t.INK, hover))
            ink = QColor("#000000")
        elif self.kind in ("danger", "update"):
            t.fill_round(painter, box, radius, t.mix(t.YELLOW if self.kind == "update" else t.DANGER, t.INK, hover * 0.14))
            ink = QColor("#000000")
        elif self.kind == "outline":
            t.fill_round(painter, box, radius, t.faded(t.INK, 0.05 * hover), t.faded(t.INK, 0.28 + 0.42 * hover))
        else:
            ink = t.mix(t.SOFT, t.INK, hover)
        glyph = 26 if self.icon_name or self.busy else 0
        width = t.text_width(self.text(), self.face) + glyph
        x = box.center().x() - width / 2
        if glyph:
            center = QPointF(x + 9, box.center().y())
            pixmap = icon("loader-circle" if self.busy else self.icon_name, 18, ink, 2.3, ratio=self.devicePixelRatioF())
            painter.save()
            painter.translate(center)
            painter.rotate(self._angle if self.busy else 0)
            t.draw_centered(painter, QPointF(0, 0), pixmap)
            painter.restore()
        t.draw_text(painter, QRectF(x + glyph, box.top(), box.right() - x - glyph, box.height()), self.text(), self.face, ink)
        self.draw_focus(painter)


class Chip(Clickable):
    def __init__(self, text: str, parent=None, pixmap: Callable | None = None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.pixmap = pixmap
        self.face = t.font(13, t.SEMI)
        self.focus_radius = 16
        self.lit = Ease(self, 160)
        self.toggled.connect(lambda on: self.lit.to(1 if on else 0))
        self.setFixedSize(self.sizeHint())

    def sizeHint(self) -> QSize:
        return QSize(round(t.text_width(self.text(), self.face)) + 26 + (22 if self.pixmap else 0), 32)

    def paintEvent(self, _) -> None:
        painter = self.painter()
        back = t.mix(t.mix(t.FIELD, QColor("#333333"), self.hover.now), t.INK, self.lit.now)
        ink = t.mix(t.INK, QColor("#000000"), self.lit.now)
        t.fill_round(painter, self.rect(), 16, back)
        x = 13
        if self.pixmap:
            t.draw_centered(painter, QPointF(x + 7, 16), self.pixmap(14, ink, self.devicePixelRatioF()))
            x += 22
        t.draw_text(painter, QRectF(x, 0, self.width() - x, 32), self.text(), self.face, ink)
        self.draw_focus(painter)


class Switch(Clickable):
    def __init__(self, on: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(on)
        self.focus_radius = 14
        self.slide = Ease(self, 170, 1.0 if on else 0.0)
        self.toggled.connect(lambda value: self.slide.to(1 if value else 0))
        self.setFixedSize(46, 28)

    def paintEvent(self, _) -> None:
        painter, share = self.painter(), self.slide.now
        track = QRectF(2, 3, 42, 22)
        off = t.mix(QColor("#535353"), QColor("#6a6a6a"), self.hover.now)
        t.fill_round(painter, track, 11, t.mix(off, t.mix(theme.accent, theme.accent_light, self.hover.now), share))
        painter.setBrush(t.INK)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(track.left() + 11 + 20 * share, track.center().y()), 8, 8)
        self.draw_focus(painter, track.adjusted(-2, -2, 2, 2))


class Slider(QWidget):
    moved = Signal(float)
    released = Signal(float)

    def __init__(self, parent=None, tip: Callable[[float], str] | None = None, step: float = 0.02):
        super().__init__(parent)
        self.value = 0.0
        self.dragging = False
        self.tip = tip
        self.step = step
        self.hover = Ease(self, 120)
        self.setFixedHeight(20)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        theme.changed.connect(self.update)

    def set_value(self, value: float) -> None:
        value = min(max(value, 0.0), 1.0)
        if self.dragging or abs(value - self.value) * max(self.width(), 1) < 0.2 and value not in (0.0, 1.0):
            return
        self.value = value
        self.update()

    def _share(self, x: float) -> float:
        return min(max((x - 6) / max(self.width() - 12, 1), 0.0), 1.0)

    def _show_tip(self, x: float) -> None:
        if self.tip:
            tips.show_at(self.mapToGlobal(QPoint(round(min(max(x, 6), self.width() - 6)), 0)), self.tip(self._share(x)))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self.dragging = True
            self._drag(event.position().x())

    def mouseMoveEvent(self, event) -> None:
        if self.dragging:
            self._drag(event.position().x())
        elif self.isEnabled():
            self._show_tip(event.position().x())

    def mouseReleaseEvent(self, event) -> None:
        if self.dragging:
            self.dragging = False
            self.released.emit(self.value)
            self.hover.to(1 if self.underMouse() else 0)
            self.update()

    def _drag(self, x: float) -> None:
        self.value = self._share(x)
        self._show_tip(x)
        self.moved.emit(self.value)
        self.update()

    def wheelEvent(self, event) -> None:
        self._nudge(self.step if event.angleDelta().y() > 0 else -self.step)
        event.accept()

    def keyPressEvent(self, event) -> None:
        change = {Qt.Key.Key_Right: 1, Qt.Key.Key_Up: 1, Qt.Key.Key_Left: -1, Qt.Key.Key_Down: -1}.get(event.key())
        if change and event.modifiers() in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.KeypadModifier):
            self._nudge(change * self.step)
        else:
            super().keyPressEvent(event)

    def _nudge(self, change: float) -> None:
        if self.isEnabled():
            self.value = min(max(self.value + change, 0.0), 1.0)
            self.moved.emit(self.value)
            self.released.emit(self.value)
            self.update()

    def enterEvent(self, _) -> None:
        self.hover.to(1)

    def leaveEvent(self, _) -> None:
        if not self.dragging:
            self.hover.to(0)
        tips.hide()

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        lit = 1.0 if self.dragging else self.hover.now if self.isEnabled() else 0.0
        if self.hasFocus() and not self.dragging and not self.underMouse():
            lit = 1.0
        middle, left, width = self.height() / 2, 6.0, self.width() - 12.0
        t.fill_round(painter, QRectF(left, middle - 2, width, 4), 2, QColor("#4d4d4d"))
        if self.value > 0:
            t.fill_round(painter, QRectF(left, middle - 2, max(width * self.value, 4), 4), 2, t.mix(t.INK, theme.accent, lit))
        if lit > 0:
            painter.setOpacity(lit)
            painter.setBrush(t.INK)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(left + width * self.value, middle), 4 + 2 * lit, 4 + 2 * lit)


class Text(QWidget):
    clicked = Signal()

    def __init__(self, text: str = "", size: float = 14, weight: QFont.Weight = t.MEDIUM, color: QColor = t.INK, link: bool = False, align=Align.AlignLeft, spacing: float = 0.0, parent=None):
        super().__init__(parent)
        self._text, self.color, self.link = text, color, link
        self.face = t.font(size, weight, spacing)
        self.align = align
        self._hot = False
        self.setFixedHeight(round(size * 1.5))
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        if link:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            self.setToolTip(self._text if t.text_width(self._text, self.face) > self.width() else "")
        return tips.handle(self, event) or super().event(event)

    def text(self) -> str:
        return self._text

    def set_text(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.setAccessibleName(text)
            self.updateGeometry()
            self.update()

    def set_color(self, color: QColor) -> None:
        self.color = color
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(round(t.text_width(self._text, self.face)) + 2, self.height())

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self.height())

    def enterEvent(self, _) -> None:
        self._hot = True
        self.update()

    def leaveEvent(self, _) -> None:
        self._hot = False
        self.update()

    def mousePressEvent(self, event) -> None:
        if not self.link:
            event.ignore()

    def mouseReleaseEvent(self, event) -> None:
        if self.link and event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        else:
            event.ignore()

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        hot = self.link and self._hot and self._text
        color = t.mix(self.color, t.INK, 1.0) if hot else self.color
        width = t.draw_text(painter, self.rect(), self._text, self.face, color, self.align | Align.AlignVCenter)
        if hot:
            y = round(self.height() / 2 + self.face.pixelSize() * 0.52) + 0.5
            painter.setPen(QPen(color, 1))
            painter.drawLine(QPointF(0, y), QPointF(width, y))


class Paragraph(QWidget):
    def __init__(self, text: str = "", size: float = 14, color: QColor = t.SOFT, weight: QFont.Weight = t.MEDIUM, align=Align.AlignLeft, leading: float = 1.45, parent=None):
        super().__init__(parent)
        self._text, self.color, self.align, self.leading = text, color, align, leading
        self.face = t.font(size, weight)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def set_text(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self.updateGeometry()
            self.update()

    def _lines(self, width: int) -> list[str]:
        lines = []
        for block in self._text.split("\n"):
            line = ""
            for word in block.split(" "):
                attempt = f"{line} {word}" if line else word
                if line and t.text_width(attempt, self.face) > width:
                    lines.append(line)
                    line = word
                else:
                    line = attempt
            lines.append(line)
        return lines

    @property
    def _line_height(self) -> int:
        return round(self.face.pixelSize() * self.leading)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return len(self._lines(max(width, 40))) * self._line_height

    def sizeHint(self) -> QSize:
        width = min(max(round(t.text_width(line, self.face)) for line in self._text.split("\n")) + 2, 420)
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:
        return QSize(40, self._line_height)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        needed = self.heightForWidth(self.width())
        if needed != self.height():
            self.setFixedHeight(needed)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        for number, line in enumerate(self._lines(self.width())):
            box = QRectF(0, number * self._line_height, self.width(), self._line_height)
            t.draw_text(painter, box, line, self.face, self.color, self.align | Align.AlignVCenter)


class Field(QLineEdit):
    def __init__(self, label: str, placeholder: str = "", parent=None):
        super().__init__(parent)
        self.label = label
        self.setPlaceholderText(placeholder)
        self.setAccessibleName(label)
        self.setFont(t.font(15, t.SEMI))
        self.setFixedHeight(64)
        self.setFrame(False)
        self.setTextMargins(12, 24, 12, 6)  # QLineEdit adds 2 px
        self.focus = Ease(self, 140)
        colors = self.palette()
        colors.setColor(QPalette.ColorRole.Base, Qt.GlobalColor.transparent)
        colors.setColor(QPalette.ColorRole.Text, t.INK)
        colors.setColor(QPalette.ColorRole.PlaceholderText, QColor("#6d6d6d"))
        self.setPalette(colors)
        self._use_accent()
        theme.changed.connect(self._use_accent)

    def _use_accent(self) -> None:
        colors = self.palette()
        colors.setColor(QPalette.ColorRole.Highlight, theme.accent)
        colors.setColor(QPalette.ColorRole.HighlightedText, theme.on_accent)
        self.setPalette(colors)

    def focusInEvent(self, event) -> None:
        self.focus.to(1)
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self.focus.to(0)
        super().focusOutEvent(event)

    def contextMenuEvent(self, event) -> None:
        text_menu(self).exec(event.globalPos())

    def paintEvent(self, event) -> None:
        painter = t.smooth(QPainter(self))
        t.fill_round(painter, self.rect(), 8, t.mix(t.FIELD, QColor("#2e2e2e"), self.focus.now), t.mix(QColor("#343434"), t.INK, self.focus.now * 0.75))
        t.draw_text(painter, QRectF(14, 9, self.width() - 28, 18), self.label, t.font(12, t.SEMI), t.mix(QColor("#9a9a9a"), t.INK, self.focus.now * 0.8))
        painter.end()
        super().paintEvent(event)


MENU_STYLE = """
QMenu { background: transparent; padding: 5px; }
QMenu::item { background: transparent; border-radius: 4px; padding: 10px 28px 10px 10px; color: #ffffff; }
QMenu::item:selected { background: rgba(255, 255, 255, 26); }
QMenu::item:disabled { color: #7c7c7c; }
QMenu::icon { padding-left: 10px; }
QMenu::separator { height: 1px; background: rgba(255, 255, 255, 26); margin: 5px 6px; }
QMenu::right-arrow { width: 0; height: 0; }
"""


class Menu(QMenu):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(MENU_STYLE)
        self.setFont(t.font(14, t.MEDIUM))
        self.setToolTipsVisible(False)

    def add(self, text: str, name: str = "", action: Callable | None = None, color: QColor = t.SOFT, fill: bool = False, enabled: bool = True) -> QAction:
        entry = QAction(text.replace("&", "&&"), self)
        if name:
            entry.setIcon(QIcon(icon(name, 18, color, 2, fill, self.devicePixelRatioF())))
        if action:
            entry.triggered.connect(lambda *_: action())
        entry.setEnabled(enabled)
        self.addAction(entry)
        return entry

    def add_menu(self, text: str, name: str) -> "Menu":
        menu = Menu(self)
        menu.setTitle(text)
        menu.setIcon(QIcon(icon(name, 18, t.SOFT, ratio=self.devicePixelRatioF())))
        self.addMenu(menu)
        return menu

    def paintEvent(self, event) -> None:
        painter = t.smooth(QPainter(self))
        t.fill_round(painter, self.rect(), 8, t.FLOATING, t.faded(t.INK, 0.10))
        for action in self.actions():
            if action.menu():
                box = self.actionGeometry(action)
                t.draw_centered(painter, QPointF(box.right() - 14, box.center().y() + 0.5), icon("chevron-right", 16, t.SOFT, ratio=self.devicePixelRatioF()))
        painter.end()
        super().paintEvent(event)


def text_menu(field: QLineEdit) -> Menu:
    menu = Menu(field)
    selected, clip = field.hasSelectedText(), QGuiApplication.clipboard().text()
    if not field.isReadOnly():
        menu.add("Cut", "minus", field.cut, enabled=selected)
    menu.add("Copy", "copy", field.copy, enabled=selected)
    if not field.isReadOnly():
        menu.add("Paste", "clipboard-paste", field.paste, enabled=bool(clip))
    menu.addSeparator()
    menu.add("Select all", "check", field.selectAll, enabled=bool(field.text()))
    return menu


class Dropdown(Clickable):
    chosen = Signal(object)

    def __init__(self, options: list[tuple[object, str]], value, parent=None, width: int = 0, plain: bool = False):
        super().__init__(parent)
        self.options, self.value, self.plain = options, value, plain
        self.face = t.font(14, t.SEMI)
        self.fixed_width = width
        self.setFixedHeight(32 if plain else 38)
        self.clicked.connect(self._open)
        self._resize()

    def set_options(self, options: list[tuple[object, str]], value=None) -> None:
        self.options = options
        if value is not None:
            self.value = value
        self._resize()

    def set_value(self, value) -> None:
        self.value = value
        self._resize()

    def label(self) -> str:
        return next((text for key, text in self.options if key == self.value), self.options[0][1] if self.options else "")

    def _resize(self) -> None:
        self.setFixedWidth(self.fixed_width or round(t.text_width(self.label(), self.face)) + (40 if self.plain else 54))
        self.update()

    def _open(self) -> None:
        menu = Menu(self)
        menu.setMinimumWidth(max(self.width(), 170))
        for key, text in self.options:
            current = key == self.value
            menu.add(text, "check" if current else "", lambda key=key: self._choose(key), theme.accent)
        size = menu.sizeHint()
        below = self.mapToGlobal(QPoint(self.width() - size.width(), self.height() + 4))
        screen = self.screen().availableGeometry()
        if below.y() + size.height() > screen.bottom():
            below = self.mapToGlobal(QPoint(self.width() - size.width(), -size.height() - 4))
        menu.exec(below)
        menu.deleteLater()

    def _choose(self, key) -> None:
        if key != self.value:
            self.value = key
            self._resize()
            self.chosen.emit(key)

    def paintEvent(self, _) -> None:
        painter = self.painter()
        box = QRectF(self.rect())
        ink = t.mix(t.SOFT, t.INK, self.hover.now) if self.plain else t.INK
        if not self.plain:
            t.fill_round(painter, box, 8, t.mix(t.FIELD, QColor("#333333"), self.hover.now), QColor("#3a3a3a"))
        left = 4 if self.plain else 14
        t.draw_text(painter, box.adjusted(left, 0, -30, 0), self.label(), self.face, ink)
        t.draw_centered(painter, QPointF(box.right() - (10 if self.plain else 19), box.center().y() + 0.5), icon("chevron-down", 16, ink, ratio=self.devicePixelRatioF()))
        self.draw_focus(painter)


class Tips(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.text = ""
        self.face = t.font(13, t.SEMI)

    def show_at(self, anchor: QPoint, text: str, below: bool = False) -> None:
        if not text:
            self.hide()
            return
        self.text = text
        width = min(round(t.text_width(text, self.face)) + 20, 760)
        x, y = anchor.x() - width // 2, anchor.y() + 8 if below else anchor.y() - 36
        screen = (QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()).availableGeometry()
        self.setGeometry(min(max(x, screen.left() + 4), screen.right() - width - 4), max(y, screen.top() + 4), width, 30)
        self.update()
        if not self.isVisible():
            self.show()

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        t.fill_round(painter, self.rect(), 6, QColor("#2f2f2f"), t.faded(t.INK, 0.10))
        t.draw_text(painter, self.rect().adjusted(9, 0, -9, 0), self.text, self.face, t.INK, Align.AlignCenter)


_TIP_ENDS = {QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.MouseButtonPress, QEvent.Type.Wheel, QEvent.Type.WindowDeactivate}


class _LazyTips:
    def __init__(self):
        self._window: Tips | None = None
        self.owner: QWidget | None = None

    def show_at(self, anchor: QPoint, text: str, below: bool = False) -> None:
        self._window = self._window or Tips()
        self._window.show_at(anchor, text, below)

    def hide(self) -> None:
        self.owner = None
        if self._window:
            self._window.hide()

    def handle(self, widget: QWidget, event) -> bool:
        kind = event.type()
        if kind == QEvent.Type.ToolTip:
            if widget.toolTip():
                box = widget.seen() if isinstance(widget, Clickable) else QRectF(widget.rect())
                below = widget.mapTo(widget.window(), box.topLeft()).y() < 90
                self.owner = widget
                self.show_at(widget.mapToGlobal(QPoint(int(box.center().x()), int(box.bottom() if below else box.top()))), widget.toolTip(), below)
            return True
        if widget is self.owner and kind in _TIP_ENDS:
            self.hide()
        return False


tips = _LazyTips()


class ScrollHandle(QWidget):
    def __init__(self, area: "SmoothScroll"):
        super().__init__(area)
        self.area, self.bar = area, area.verticalScrollBar()
        self.show_ease = Ease(self, 220)
        self.grip = Ease(self, 120)
        self._offset: float | None = None
        self._rest = QTimer(self, singleShot=True, interval=900)
        self._rest.timeout.connect(lambda: self.show_ease.to(0) if self._offset is None and not self.underMouse() else None)
        self.bar.valueChanged.connect(self.wake)
        self.bar.rangeChanged.connect(self._fit)
        self._fit()

    def _fit(self, *_) -> None:
        self.setVisible(self.bar.maximum() > 0)
        self.update()

    def wake(self, *_) -> None:
        self.show_ease.to(1)
        self._rest.start()
        self.update()

    def _handle(self) -> QRectF:
        total = self.bar.maximum() + self.bar.pageStep()
        length = max(self.height() * self.bar.pageStep() / max(total, 1), 44)
        top = (self.height() - length) * self.bar.value() / max(self.bar.maximum(), 1)
        width = 6 + 2 * self.grip.now
        return QRectF(self.width() - width - 3, top + 2, width, length - 4)

    def enterEvent(self, _) -> None:
        self.show_ease.to(1)
        self.grip.to(1)

    def leaveEvent(self, _) -> None:
        if self._offset is None:
            self.grip.to(0)
            self._rest.start()

    def mousePressEvent(self, event) -> None:
        handle, y = self._handle(), event.position().y()
        self._offset = y - handle.top() if handle.top() <= y <= handle.bottom() else handle.height() / 2
        self.mouseMoveEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._offset is not None:
            room = max(self.height() - self._handle().height() - 4, 1)
            self.area.stop()
            self.bar.setValue(round((event.position().y() - self._offset) / room * self.bar.maximum()))

    def mouseReleaseEvent(self, _) -> None:
        self._offset = None
        if not self.underMouse():
            self.grip.to(0)
        self._rest.start()

    def wheelEvent(self, event) -> None:
        self.area.wheelEvent(event)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        strength = (0.34 + 0.26 * self.grip.now) * self.show_ease.now
        handle = self._handle()
        t.fill_round(painter, handle, handle.width() / 2, t.faded(t.INK, strength))


class SmoothScroll(QScrollArea):
    def __init__(self, parent=None, back: QColor = t.PANEL):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        # solid background scrolls faster
        colors = self.palette()
        colors.setColor(QPalette.ColorRole.Window, back)
        self.setPalette(colors)
        self.viewport().setAutoFillBackground(True)
        self._target = 0.0
        self._glide = QVariantAnimation(self, duration=260, easingCurve=QEasingCurve.Type.OutCubic)
        self._glide.valueChanged.connect(lambda value: self.verticalScrollBar().setValue(round(value)))
        self.handle = ScrollHandle(self)

    def stop(self) -> None:
        self._glide.stop()

    def glide_to(self, value: float) -> None:
        bar = self.verticalScrollBar()
        self._target = min(max(value, 0), bar.maximum())
        self._glide.stop()
        self._glide.setStartValue(float(bar.value()))
        self._glide.setEndValue(float(self._target))
        self._glide.start()

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            return
        bar = self.verticalScrollBar()
        if bar.maximum() <= 0:
            event.ignore()
            return
        if not event.pixelDelta().isNull():  # touchpads are smooth already
            bar.setValue(bar.value() - event.pixelDelta().y())
            return
        moving = self._glide.state() == QVariantAnimation.State.Running
        self.glide_to((self._target if moving else bar.value()) - event.angleDelta().y() * 0.95)
        event.accept()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.handle.setGeometry(self.width() - 14, 4, 14, self.height() - 8)
        self.handle.raise_()


class Corners(QWidget):
    """Draws round corners over the content."""

    def __init__(self, panel: QWidget, radius: int = t.PANEL_RADIUS, color: QColor = t.SHELL):
        super().__init__(panel)
        self.radius, self.color = radius, color
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        panel.installEventFilter(self)
        self.setGeometry(panel.rect())

    def eventFilter(self, panel, event) -> bool:
        if event.type() == QEvent.Type.Resize:
            self.setGeometry(panel.rect())
            self.raise_()
        elif event.type() == QEvent.Type.ChildAdded:
            QTimer.singleShot(0, self, self.raise_)
        return False

    def paintEvent(self, event) -> None:
        box, radius = QRectF(self.rect()), self.radius
        spots = [QRectF(x, y, radius, radius) for x in (0, box.right() - radius) for y in (0, box.bottom() - radius)]
        if not any(spot.intersects(QRectF(event.rect())) for spot in spots):
            return
        painter = t.smooth(QPainter(self))
        outside = t.round_path(box.adjusted(-2, -2, 2, 2), 0).subtracted(t.round_path(box, radius))
        painter.fillPath(outside, self.color)


class Panel(QWidget):
    def __init__(self, parent=None, color: QColor = t.PANEL):
        super().__init__(parent)
        self.color = color

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        t.fill_round(painter, self.rect(), t.PANEL_RADIUS, self.color)


class Spinner(QWidget):
    def __init__(self, size: int = 28, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._turn)

    def showEvent(self, _) -> None:
        self._timer.start()

    def hideEvent(self, _) -> None:
        self._timer.stop()

    def _turn(self) -> None:
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        painter.translate(QRectF(self.rect()).center())
        painter.rotate(self._angle)
        t.draw_centered(painter, QPointF(0, 0), icon("loader-circle", self.width(), theme.accent, 2.4, ratio=self.devicePixelRatioF()))


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


def is_typing() -> bool:
    """So Space doesn't pause while typing."""
    return isinstance(QApplication.focusWidget(), QLineEdit)


def shortcut_text(sequence: str) -> str:
    return QKeySequence(sequence).toString(QKeySequence.SequenceFormat.NativeText)


def cursor_inside(widget: QWidget) -> bool:
    return QRect(widget.mapToGlobal(QPoint(0, 0)), widget.size()).contains(QCursor.pos())
