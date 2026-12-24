import numpy as np
from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..core.artwork import blurred, covers, tint
from . import theme as t
from .hub import Hub
from .icons import icon
from .kit import Clickable, Corners, Ease, IconButton, LikeButton, SmoothScroll, Text, clear_layout
from .playerbar import Controls, VolumeControl
from .theme import theme


class UpNextRow(Clickable):
    removed = Signal()

    def __init__(self, track, parent=None):
        super().__init__(parent)
        self.track = track
        self.setAccessibleName(f"{track.title}, {track.artist}")
        self.setFixedHeight(56)
        self.setMouseTracking(True)
        self._on_x = False

    def _x_box(self) -> QRectF:
        return QRectF(self.width() - 38, 10, 34, 36)

    def mouseMoveEvent(self, event) -> None:
        on_x = self._x_box().contains(event.position())
        if on_x != self._on_x:
            self._on_x = on_x
            self.setToolTip("Remove from queue" if on_x else "")
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._x_box().contains(event.position()) and event.button() == Qt.MouseButton.LeftButton:
            self.setDown(False)
            self.press.to(0)
            self.removed.emit()
        else:
            super().mouseReleaseEvent(event)

    def paintEvent(self, _) -> None:
        painter = self.painter()
        ratio = self.devicePixelRatioF()
        t.fill_round(painter, self.rect(), 6, t.faded(t.INK, 0.08 * self.hover.now))
        painter.drawPixmap(QPointF(8, 7), covers.pixmap(self.track.cover, 42, 5, ratio))
        room = self.width() - 62 - (40 if self.hover.now > 0.4 else 8)
        t.draw_text(painter, QRectF(62, 8, room, 21), self.track.title, t.font(14, t.SEMI), t.INK)
        t.draw_text(painter, QRectF(62, 28, room, 19), self.track.artist or "Unknown artist", t.font(13, t.MEDIUM), t.SOFT)
        if self.hover.now > 0:
            painter.setOpacity(self.hover.now)
            t.draw_centered(painter, self._x_box().center(), icon("x", 17, t.INK if self._on_x else t.SOFT, ratio=ratio))
        self.draw_focus(painter)


class CoverView(QWidget):
    clicked = Signal()

    def __init__(self, radius: int = 10, parent=None):
        super().__init__(parent)
        self.radius = radius
        self.cover, self._old = "", ""
        self._mix = Ease(self, 260, 1.0)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_cover(self, cover: str) -> None:
        if cover != self.cover:
            self._old, self.cover = self.cover, cover
            self._mix.jump(0.0)
            self._mix.to(1.0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return width

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def mousePressEvent(self, event) -> None:
        event.accept()

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        side, ratio = min(self.width(), self.height()), self.devicePixelRatioF()
        if self._mix.now < 1 and self._old:
            painter.drawPixmap(0, 0, covers.pixmap(self._old, side, self.radius, ratio))
        painter.setOpacity(self._mix.now if self._old else 1.0)
        painter.drawPixmap(0, 0, covers.pixmap(self.cover, side, self.radius, ratio))


class SideCanvas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.color = QColor(t.PANEL)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(event.rect(), t.PANEL)
        height = 430
        if event.rect().top() < height:
            shade = QLinearGradient(0, 0, 0, height)
            shade.setColorAt(0, self.color)
            shade.setColorAt(1, t.PANEL)
            painter.fillRect(0, 0, self.width(), height, shade)
            painter.drawTiledPixmap(0, 0, self.width(), height, t.grain())


class SidePanel(QWidget):
    expandRequested = Signal()
    closed = Signal()

    WIDTH = 316

    def __init__(self, hub: Hub, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.setFixedWidth(self.WIDTH)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = SmoothScroll()
        outer.addWidget(self.scroll)
        self.canvas = SideCanvas()
        self.scroll.setWidget(self.canvas)
        self._shade = QVariantAnimation(self, duration=420)
        self._shade.valueChanged.connect(self._set_color)

        whole = QVBoxLayout(self.canvas)
        whole.setContentsMargins(8, 12, 8, 16)
        whole.setSpacing(0)
        column = QVBoxLayout()
        column.setContentsMargins(8, 0, 8, 0)
        column.setSpacing(0)
        whole.addLayout(column)
        head = QHBoxLayout()
        self.source = Text("", 14, t.BOLD, link=True)
        self.source.clicked.connect(lambda: hub.go(*hub.player.context))
        hide = IconButton("x", "Hide", 18, 32)
        hide.clicked.connect(self.closed)
        head.addWidget(self.source, 1)
        head.addWidget(hide)
        column.addLayout(head)
        column.addSpacing(12)
        self.cover = CoverView(10)
        self.cover.setFixedSize(self.WIDTH - 32, self.WIDTH - 32)
        self.cover.clicked.connect(self.expandRequested)
        column.addWidget(self.cover)
        column.addSpacing(16)
        line = QHBoxLayout()
        line.setSpacing(8)
        names = QVBoxLayout()
        names.setSpacing(1)
        self.title = Text("", 22, t.HEAVY, spacing=-1.5)
        self.artist = Text("", 15, t.MEDIUM, t.SOFT)
        names.addWidget(self.title)
        names.addWidget(self.artist)
        self.like = LikeButton(20, 38)
        self.like.clicked.connect(self._like)
        line.addLayout(names, 1)
        line.addWidget(self.like)
        column.addLayout(line)
        column.addSpacing(22)
        self.next_title = Text("Up next", 15, t.BOLD)
        column.addWidget(self.next_title)
        whole.addSpacing(6)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        whole.addLayout(self.rows)
        whole.addStretch()
        self.corners = Corners(self)

        self._rebuild = QTimer(self, singleShot=True, interval=0)
        self._rebuild.timeout.connect(self._fill_queue)
        hub.player.trackChanged.connect(lambda _: self.refresh())
        hub.player.queueChanged.connect(self._rebuild.start)
        hub.library.trackChanged.connect(lambda _: self.refresh())
        hub.library.tracksChanged.connect(self._rebuild.start)
        self.refresh()

    def _set_color(self, color: QColor) -> None:
        self.canvas.color = color
        self.canvas.update()

    def refresh(self) -> None:
        track = self.hub.player.track
        if track:
            self.source.set_text(self.hub.context_name(*self.hub.player.context))
            self.cover.set_cover(track.cover)
            self.title.set_text(track.title)
            self.artist.set_text(track.artist or "Unknown artist")
            self.like.show_liked(bool(track.liked))
            color = tint(track.color or "#444444", 0.36) if self.hub.settings["cover_tint"] else QColor("#262626")
            if color != self._shade.endValue():
                self._shade.stop()
                self._shade.setStartValue(self.canvas.color)
                self._shade.setEndValue(color)
                self._shade.start()
        self._rebuild.start()

    def _fill_queue(self) -> None:
        if not self.isVisible():
            return
        clear_layout(self.rows)
        coming = self.hub.player.upcoming(20)
        self.next_title.setVisible(bool(coming))
        for kind, place, track in coming:
            row = UpNextRow(track)
            row.clicked.connect(lambda _=False, kind=kind, place=place: self.hub.player.jump(kind, place))
            row.removed.connect(lambda kind=kind, place=place: self.hub.player.drop_upcoming(kind, place))
            self.rows.addWidget(row)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._rebuild.start()

    def _like(self) -> None:
        track = self.hub.player.track
        if track:
            self.like.show_liked(not track.liked, animate=True)
            self.hub.library.set_liked([track.id], not track.liked)


class Visualizer(QWidget):
    def __init__(self, hub: Hub, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.spectrum = hub.player.spectrum
        self.heights = np.zeros(self.spectrum.BARS, np.float32)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._timer = QTimer(self, interval=16)
        self._timer.timeout.connect(self._step)

    def showEvent(self, _) -> None:
        self._timer.start()

    def hideEvent(self, _) -> None:
        self._timer.stop()
        self.spectrum.reset()

    def _step(self) -> None:
        target = self.spectrum.levels()
        rising = target > self.heights
        # up fast, down slow
        self.heights += (target - self.heights) * np.where(rising, 0.5, 0.11)
        self.update()

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        painter.setPen(Qt.PenStyle.NoPen)
        count, height = len(self.heights), self.height()
        step = self.width() / count
        width = max(step - 5, 2)
        shade = QLinearGradient(0, 0, 0, height)
        shade.setColorAt(0, t.mix(theme.accent, t.INK, 0.35))
        shade.setColorAt(1, t.faded(theme.accent, 0.35))
        painter.setBrush(shade)
        for number, level in enumerate(self.heights):
            tall = max(float(level) * height, 3)
            painter.drawRoundedRect(QRectF(number * step + (step - width) / 2, height - tall, width, tall), min(width / 2, 3), min(width / 2, 3))


class Curtain(QWidget):
    """Slides pictures, smoother than the real thing."""

    def __init__(self, window, parent: QWidget):
        super().__init__(parent)
        self.frame = window
        self.under, self.sheet = QPixmap(), QPixmap()
        self._up = 0.0
        self._run = QVariantAnimation(self, duration=360, easingCurve=QEasingCurve.Type.OutCubic)
        self._run.valueChanged.connect(self._tick)
        self._run.finished.connect(self.finish)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)  # don't paint what's below
        self.hide()

    def slide(self, up: bool) -> None:
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self._run.stop()
        self._run.setStartValue(self._up)
        self._run.setEndValue(float(up))
        self._run.start()

    def finish(self) -> None:
        self._run.stop()
        self._up = float(self._run.endValue() or 0)
        self.hide()
        self.under, self.sheet = QPixmap(), QPixmap()

    def _tick(self, up: float) -> None:
        self._up = up
        self.update()

    def mousePressEvent(self, event) -> None:
        event.accept()

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        radius = self.frame.corner_radius
        if radius:
            painter.setClipPath(t.round_path(self.rect(), radius))
        edge = round((1 - self._up) * self.height())
        painter.drawPixmap(0, 0, self.under)
        painter.fillRect(self.rect(), QColor(0, 0, 0, round(130 * self._up)))
        painter.drawPixmap(0, edge, self.sheet)


class FullView(QWidget):
    def __init__(self, hub: Hub, window, parent=None):
        super().__init__(parent)
        self.hub, self.frame = hub, window
        self._back = QPixmap()
        self._back_key = None
        self._scene = QPixmap()
        self._scene_key = None
        self.curtain = Curtain(window, parent)
        self._open = False

        self.close_button = IconButton("chevron-down", "Back to SpotiLink", 26, 46, self, back=QColor(255, 255, 255, 28))
        self.close_button.idle = t.INK
        self.source = Text("", 14, t.BOLD, parent=self, align=Qt.AlignmentFlag.AlignHCenter)
        self.cover = CoverView(16, self)
        self.cover.setCursor(Qt.CursorShape.ArrowCursor)
        self.title = Text("", 52, t.HEAVY, spacing=-3, parent=self)
        self.artist = Text("", 22, t.SEMI, t.faded(t.INK, 0.75), parent=self)
        self.like = LikeButton(26, 50, self)
        self.visualizer = Visualizer(hub, self)
        self.controls = Controls(hub, self, large=True)
        self.volume = VolumeControl(hub, self, 140)
        self.close_button.clicked.connect(self.dismiss)
        self.like.clicked.connect(self._like)
        hub.player.trackChanged.connect(lambda _: self.refresh())
        hub.library.trackChanged.connect(lambda _: self.refresh())
        self.hide()

    @property
    def is_open(self) -> bool:
        return self._open

    def present(self) -> None:
        if self._open or not self.hub.player.track:
            return
        self._open = True
        window = self.parentWidget()
        if not self.curtain.isVisible():
            self.curtain.under = window.grab()
            self.setGeometry(window.rect())
            self.refresh(force=True)
            self.curtain.sheet = self.grab()
        self.show()
        self.raise_()
        self.setFocus()
        self.curtain.slide(up=True)

    def dismiss(self, slide: bool = True) -> None:
        if not self._open:
            return
        self._open = False
        if not slide:
            self.curtain.finish()
            self.hide()
            return
        caught = self.curtain.isVisible()
        if not caught:
            self.curtain.sheet = self.grab()
        self.hide()
        self._scene, self._scene_key = QPixmap(), None
        if not caught:
            self.curtain.under = self.parentWidget().grab()
        self.frame.setFocus()
        self.curtain.slide(up=False)

    def fit(self) -> None:
        whole = self.parentWidget().rect()
        if self.curtain.isVisible() and self.curtain.geometry() != whole:
            self.curtain.finish()
        if self._open:
            self.setGeometry(whole)

    def keyPressEvent(self, event) -> None:
        self.dismiss() if event.key() == Qt.Key.Key_Escape else super().keyPressEvent(event)

    def refresh(self, force: bool = False) -> None:
        track = self.hub.player.track
        if not track:
            self.dismiss()
            return
        if not (self.isVisible() or force):
            return
        self.source.set_text(f"Playing from {self.hub.context_name(*self.hub.player.context)}")
        self.cover.set_cover(track.cover)
        self.title.set_text(track.title)
        self.artist.set_text(track.artist or "Unknown artist")
        self.like.show_liked(bool(track.liked))
        self._make_back()
        self._arrange()
        self.update()

    def _like(self) -> None:
        track = self.hub.player.track
        if track:
            self.like.show_liked(not track.liked, animate=True)
            self.hub.library.set_liked([track.id], not track.liked)

    def _make_back(self) -> None:
        track = self.hub.player.track
        key = track.cover if track else None
        if key == self._back_key and not self._back.isNull():
            return
        image = covers.image(key) if key else covers.pixmap("", 64, 0).toImage()
        self._back = QPixmap.fromImage(blurred(image, QSize(480, 480), 10))
        self._back_key = key

    def resizeEvent(self, _) -> None:
        self._arrange()

    def _arrange(self) -> None:
        width, height = self.width(), self.height()
        self.close_button.put(24, 20)
        self.source.setGeometry(120, 32, width - 240, 22)
        bottom = height - 128
        side = round(min(max(min(width * 0.36, bottom - 190), 220), 520))
        gap = 56
        text_room = width - side - gap - 160
        top = max(92, round((bottom - side) / 2) + 14)
        left = 80 if width > 1000 else 56
        self.cover.setGeometry(left, top, side, side)
        x = left + side + gap
        size = 60 if text_room > 640 else 46 if text_room > 420 else 34
        self.title.face = t.font(size, t.HEAVY, -3)
        self.title.setFixedHeight(round(size * 1.32))
        room = width - x - 60
        middle = top + side - 6
        bars = min(round(side * 0.42), 190)
        self.visualizer.setGeometry(x, middle - bars, room, bars)
        self.artist.setGeometry(x, middle - bars - 62, room - 60, 33)
        self.title.setGeometry(x, middle - bars - 66 - self.title.height(), room, self.title.height())
        self.like.move(x + min(self.artist.sizeHint().width(), room - 60) + 10, middle - bars - 71)
        controls = min(760, width - 420)
        self.controls.setGeometry((width - controls) // 2, bottom, controls, 104)
        self.volume.setGeometry(width - 40 - 178, bottom + 16, 178, 36)
        self.volume.setVisible(width > 1040)

    def mousePressEvent(self, event) -> None:
        if event.position().y() < 70 and event.button() == Qt.MouseButton.LeftButton:
            handle = self.frame.windowHandle()
            if handle:
                handle.startSystemMove()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.position().y() < 70:
            self.frame.toggle_maximized()

    def paintEvent(self, _) -> None:
        ratio = self.devicePixelRatioF()
        key = (self._back.cacheKey(), self.width(), self.height(), ratio, self.frame.corner_radius, self.cover.geometry().getRect())
        if key != self._scene_key:
            self._scene = QPixmap(self.size() * ratio)
            self._scene.setDevicePixelRatio(ratio)
            self._scene.fill(Qt.GlobalColor.transparent)
            self._paint_scene(t.smooth(QPainter(self._scene)))
            self._scene_key = key
        QPainter(self).drawPixmap(0, 0, self._scene)

    def _paint_scene(self, painter: QPainter) -> None:
        box = QRectF(self.rect())
        radius = self.frame.corner_radius
        if radius:
            painter.setClipPath(t.round_path(box, radius))
        painter.fillRect(box, t.SHELL)
        if not self._back.isNull():
            side = max(box.width(), box.height())
            painter.drawPixmap(QRectF((box.width() - side) / 2, (box.height() - side) / 2, side, side), self._back, QRectF(self._back.rect()))
        shade = QLinearGradient(0, 0, 0, box.height())
        shade.setColorAt(0, QColor(0, 0, 0, 96))
        shade.setColorAt(0.55, QColor(0, 0, 0, 128))
        shade.setColorAt(1, QColor(0, 0, 0, 222))
        painter.fillRect(box, shade)
        painter.drawTiledPixmap(self.rect(), t.grain())
        t.draw_shadow(painter, QRectF(self.cover.geometry()), 16, 40, 0.6, 18)
