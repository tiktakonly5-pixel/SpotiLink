from PySide6.QtCore import QPoint, QPointF, QRectF, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..core.artwork import covers
from . import theme as t
from .actions import track_menu
from .hub import Hub
from .icons import icon
from .kit import Align, Clickable, IconButton, LikeButton, PlayButton, Slider, Text


class CoverButton(Clickable):
    def __init__(self, size: int = 58, radius: int = 6, parent=None):
        super().__init__(parent, "Open full view")
        self.side, self.radius, self.cover = size, radius, ""
        self.setFixedSize(size, size)

    def set_cover(self, cover: str) -> None:
        self.cover = cover
        self.update()

    def paintEvent(self, _) -> None:
        painter = self.painter()
        painter.drawPixmap(0, 0, covers.pixmap(self.cover, self.side, self.radius, self.devicePixelRatioF()))
        if self.hover.now > 0:
            t.fill_round(painter, self.rect(), self.radius, t.faded("#000000", 0.5 * self.hover.now))
            painter.setOpacity(self.hover.now)
            t.draw_centered(painter, QRectF(self.rect()).center(), icon("maximize-2", 20, t.INK, ratio=self.devicePixelRatioF()))
        self.draw_focus(painter)


class Controls(QWidget):
    def __init__(self, hub: Hub, parent=None, large: bool = False):
        super().__init__(parent)
        self.hub, player = hub, hub.player
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6 if large else 2)

        buttons = QHBoxLayout()
        buttons.setSpacing(16 if large else 8)
        size, box = (24, 46) if large else (18, 34)
        self.shuffle = IconButton("shuffle", "Shuffle", size - (3 if large else 0), box, dot=True)
        self.previous = IconButton("skip-back", "Previous", size + 2, box, fill=True)
        self.play = PlayButton(62 if large else 38, light=True)
        self.next = IconButton("skip-forward", "Next", size + 2, box, fill=True)
        self.repeat = IconButton("repeat", "Repeat", size - (3 if large else 0), box, dot=True)
        buttons.addStretch()
        for button in (self.shuffle, self.previous, self.play, self.next, self.repeat):
            buttons.addWidget(button)
        buttons.addStretch()
        column.addLayout(buttons)

        line = QHBoxLayout()
        line.setSpacing(4)
        self.now = Text("0:00", 12, t.MEDIUM, t.SOFT, align=Align.AlignRight)
        self.total = Text("0:00", 12, t.MEDIUM, t.SOFT)
        self.now.setFixedWidth(46)
        self.total.setFixedWidth(46)
        self.bar = Slider(tip=lambda share: t.clock(share * player.duration / 1000), step=0.02)
        self.bar.setAccessibleName("Song position")
        line.addWidget(self.now)
        line.addWidget(self.bar, 1)
        line.addWidget(self.total)
        column.addLayout(line)

        self.shuffle.clicked.connect(lambda: player.set_shuffle(not player.shuffle))
        self.previous.clicked.connect(player.previous)
        self.play.clicked.connect(player.toggle)
        self.next.clicked.connect(player.next)
        self.repeat.clicked.connect(player.cycle_repeat)
        self.bar.moved.connect(lambda share: self.now.set_text(t.clock(share * player.duration / 1000)))
        self.bar.released.connect(lambda share: player.seek(round(share * player.duration)))
        player.playingChanged.connect(self.play.set_playing)
        player.positionChanged.connect(self._moved)
        player.durationChanged.connect(lambda _: self._moved(player.position))
        player.trackChanged.connect(lambda _: self._moved(player.position))
        player.modeChanged.connect(self._modes)
        self._modes()
        self._moved(player.position)
        self.play.set_playing(player.playing)

    def _moved(self, position: int) -> None:
        player = self.hub.player
        length = player.duration
        self.bar.setEnabled(player.track is not None)
        if not self.bar.dragging:
            self.bar.set_value(position / length if length else 0)
            self.now.set_text(t.clock(position / 1000))
        self.total.set_text(t.clock(length / 1000))

    def _modes(self) -> None:
        player = self.hub.player
        self.shuffle.set_on(player.shuffle)
        self.shuffle.set_tip("Turn off shuffle" if player.shuffle else "Shuffle")
        self.repeat.set_on(player.repeat != "off")
        self.repeat.set_icon("repeat-1" if player.repeat == "one" else "repeat")
        self.repeat.set_tip({"off": "Repeat all", "all": "Repeat this song", "one": "Turn off repeat"}[player.repeat])


class VolumeControl(QWidget):
    def __init__(self, hub: Hub, parent=None, width: int = 124):
        super().__init__(parent)
        self.player = hub.player
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        self.button = IconButton("volume-2", "Mute", 19, 34)
        self.bar = Slider(tip=lambda share: f"{round(share * 100)}%", step=0.05)
        self.bar.setAccessibleName("Volume")
        self.bar.setFixedWidth(width)
        row.addWidget(self.button)
        row.addWidget(self.bar)
        self.button.clicked.connect(lambda: self.player.set_muted(not self.player.muted))
        self.bar.moved.connect(self.player.set_volume)
        self.player.volumeChanged.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        level = 0.0 if self.player.muted else self.player.volume
        self.bar.set_value(level)
        self.button.set_icon("volume-x" if level == 0 else "volume" if level < 0.2 else "volume-1" if level < 0.6 else "volume-2")
        self.button.set_tip("Unmute" if level == 0 else "Mute")


class PlayerBar(QWidget):
    expandRequested = Signal()
    panelToggled = Signal()

    HEIGHT = 88

    def __init__(self, hub: Hub, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.setFixedHeight(self.HEIGHT)
        self.cover = CoverButton(parent=self)
        self.title = Text("", 15, t.SEMI, link=True, parent=self)
        self.artist = Text("", 13, t.MEDIUM, t.SOFT, parent=self)
        self.like = LikeButton(parent=self)
        self.controls = Controls(hub, self)
        self.panel_button = IconButton("panel-right", "Now playing", 19, 34, self, dot=True)
        self.expand = IconButton("maximize-2", "Full view", 18, 34, self)
        self.volume = VolumeControl(hub, self)

        self.cover.clicked.connect(self.expandRequested)
        self.expand.clicked.connect(self.expandRequested)
        self.panel_button.clicked.connect(self.panelToggled)
        self.title.clicked.connect(lambda: hub.go(*hub.player.context))
        self.like.clicked.connect(self._like)
        hub.player.trackChanged.connect(self.show_track)
        hub.library.trackChanged.connect(lambda ident: self.show_track(hub.player.track) if hub.player.track and hub.player.track.id == ident else None)
        self.show_track(hub.player.track)

    def show_track(self, track) -> None:
        for widget in (self.cover, self.title, self.artist, self.like):
            widget.setVisible(track is not None)
        self.expand.setEnabled(track is not None)
        if track:
            self.cover.set_cover(track.cover)
            self.title.set_text(track.title)
            self.artist.set_text(track.artist or "Unknown artist")
            self.like.show_liked(bool(track.liked))
            self._arrange()

    def _like(self) -> None:
        track = self.hub.player.track
        if track:
            self.like.show_liked(not track.liked, animate=True)
            self.hub.library.set_liked([track.id], not track.liked)

    def resizeEvent(self, _) -> None:
        self._arrange()

    def _arrange(self) -> None:
        width, middle = self.width(), self.HEIGHT // 2
        center = min(max(round(width * 0.42), 380), 720)
        left = (width - center) // 2
        self.controls.setGeometry(left, middle - 37, center, 74)

        room = left - 20 - 58 - 14 - 44
        self.cover.move(16, middle - 29)
        text = max(min(self.title.sizeHint().width(), room), 20)
        self.title.setGeometry(88, middle - 22, text, 22)
        self.artist.setGeometry(88, middle + 1, max(room, 20), 20)
        self.like.move(88 + max(text, min(self.artist.sizeHint().width(), room)) + 8, middle - 17)

        x = width - 14
        self.expand.move(x - 34, middle - 17)
        side = width - (left + center)
        self.volume.bar.setFixedWidth(min(max(side - 160, 60), 130))
        self.volume.setFixedSize(self.volume.bar.width() + 38, 34)
        self.volume.move(x - 40 - self.volume.width(), middle - 17)
        self.panel_button.move(self.volume.x() - 38, middle - 17)

    def contextMenuEvent(self, event) -> None:
        track = self.hub.player.track
        if track and event.pos().x() < self.controls.x():
            menu = track_menu(self.hub, self, [track.id])
            size = menu.sizeHint()
            menu.exec(self.mapToGlobal(QPoint(event.pos().x(), -size.height() - 4)))
            menu.deleteLater()

    def paintEvent(self, _) -> None:
        if self.hub.player.track is None:
            painter = t.smooth(QPainter(self))
            middle = self.HEIGHT / 2
            t.fill_round(painter, QRectF(16, middle - 29, 58, 58), 6, t.RAISED)
            t.draw_centered(painter, QPointF(45, middle), icon("music", 22, t.FAINT, ratio=self.devicePixelRatioF()))
            t.draw_text(painter, QRectF(88, middle - 11, self.controls.x() - 100, 22), "Nothing playing", t.font(14, t.SEMI), t.FAINT)
