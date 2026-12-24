import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QLinearGradient, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core.artwork import covers, playlist_color, playlist_cover_key
from . import theme as t
from .actions import playlist_menu, track_menu
from .hub import Hub
from .icons import icon
from .theme import theme


@dataclass
class Item:
    kind: str
    ident: int
    title: str
    subtitle: str
    cover: str
    color: str


def track_item(track) -> Item:
    return Item("track", track.id, track.title, track.artist or "Unknown artist", track.cover, track.color)


def playlist_item(playlist, library) -> Item:
    count = len(library.playlist_tracks(playlist.id))
    return Item("playlist", playlist.id, playlist.name, playlist.description or t.plural(count, "song"), playlist_cover_key(playlist, library), playlist_color(playlist, library))


def liked_item(library) -> Item:
    return Item("liked", 0, "Liked Songs", t.plural(len(library.liked()), "song"), "", theme.accent.name())


def draw_cover(painter: QPainter, item: Item, box: QRectF, radius: float, ratio: float) -> None:
    if item.kind == "liked":
        draw_liked_cover(painter, box, radius, ratio)
        return
    # steps of 8, so pictures can be reused
    size = math.ceil(box.width() / 8) * 8
    pixmap = covers.pixmap(item.cover, size, radius * size / max(box.width(), 1), ratio)
    painter.drawPixmap(box, pixmap, QRectF(pixmap.rect()))


def draw_liked_cover(painter: QPainter, box: QRectF, radius: float, ratio: float) -> None:
    shade = QLinearGradient(box.topLeft(), box.bottomRight())
    shade.setColorAt(0, t.mix(theme.accent, t.SHELL, 0.45))
    shade.setColorAt(1, t.mix(theme.accent, t.INK, 0.45))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(shade)
    painter.drawRoundedRect(box, radius, radius)
    t.draw_centered(painter, box.center(), icon("heart", round(box.width() * 0.42), t.INK, 2, True, ratio))


class ItemView(QWidget):
    hovered = Signal(object)

    def __init__(self, hub: Hub, parent=None, context: tuple[str, int] = ("library", 0)):
        super().__init__(parent)
        self.hub = hub
        self.context = context
        self.items: list[Item] = []
        self._under = -1
        self._on_play = False
        self._glow: dict[int, float] = {}
        self._fade = QTimer(self, interval=16)
        self._fade.timeout.connect(self._step)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        hub.player.playingChanged.connect(lambda *_: self.update())
        hub.player.trackChanged.connect(lambda *_: self.update())
        theme.changed.connect(self.update)

    def set_items(self, items: list[Item]) -> None:
        self.items = items
        self._glow.clear()
        self._under = -1
        self._layout()
        self.update()

    def shown(self) -> int:
        return len(self.items)

    def box(self, index: int) -> QRectF:
        raise NotImplementedError

    def play_spot(self, index: int) -> QRectF:
        raise NotImplementedError

    def _layout(self) -> None:
        raise NotImplementedError

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout()

    def is_playing(self, item: Item) -> bool:
        player = self.hub.player
        if not player.playing:
            return False
        if item.kind == "track":
            return player.track is not None and player.track.id == item.ident
        return player.is_context(item.kind, item.ident)

    def index_at(self, point: QPointF) -> int:
        return next((i for i in range(self.shown()) if self.box(i).contains(point)), -1)

    def _step(self) -> None:
        busy = False
        for index in {*self._glow, self._under} - {-1}:
            target = 1.0 if index == self._under else 0.0
            value = self._glow.get(index, 0.0)
            value += (target - value) * 0.26
            if abs(target - value) < 0.012:
                value = target
            else:
                busy = True
            if value:
                self._glow[index] = value
            else:
                self._glow.pop(index, None)
            self.update(self.box(index).toAlignedRect().adjusted(-2, -2, 2, 2))
        if not busy:
            self._fade.stop()

    def mouseMoveEvent(self, event) -> None:
        index = self.index_at(event.position())
        self._on_play = index >= 0 and self.play_spot(index).contains(event.position())
        if index != self._under:
            self._under = index
            self._fade.start()
            self.setCursor(Qt.CursorShape.PointingHandCursor if index >= 0 else Qt.CursorShape.ArrowCursor)
            self.hovered.emit(self.items[index] if index >= 0 else None)
        elif index >= 0:
            self.update(self.play_spot(index).toAlignedRect().adjusted(-4, -4, 4, 4))

    def leaveEvent(self, _) -> None:
        self._under, self._on_play = -1, False
        self._fade.start()
        self.hovered.emit(None)

    def mousePressEvent(self, event) -> None:
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        index = self.index_at(event.position())
        if index < 0 or event.button() != Qt.MouseButton.LeftButton:
            return
        item = self.items[index]
        if item.kind == "track":
            self.hub.play_track(item.ident, self._song_ids(), self.context)
        elif self.play_spot(index).contains(event.position()):
            self.hub.toggle_context(item.kind, item.ident)
        else:
            self.hub.go(item.kind, item.ident)

    def _song_ids(self) -> list[int]:
        return [item.ident for item in self.items if item.kind == "track"]

    def contextMenuEvent(self, event) -> None:
        index = self.index_at(QPointF(event.pos()))
        if index < 0:
            return
        item = self.items[index]
        if item.kind == "liked":
            return
        menu = track_menu(self.hub, self, [item.ident]) if item.kind == "track" else playlist_menu(self.hub, self, item.ident)
        menu.exec(event.globalPos())
        menu.deleteLater()

    def draw_play(self, painter: QPainter, spot: QRectF, shown: float, playing: bool, hot: bool) -> None:
        if shown <= 0.01:
            return
        painter.save()
        painter.setOpacity(painter.opacity() * shown)
        box = spot.translated(0, 8 * (1 - shown))
        if hot:
            box = box.adjusted(-1.5, -1.5, 1.5, 1.5)
        t.draw_shadow(painter, box, round(box.width() / 2), 9, 0.55, 5)
        t.fill_round(painter, box, box.width() / 2, theme.accent_light if hot else theme.accent)
        glyph = round(spot.width() * 0.44)
        t.draw_centered(painter, box.center(), icon("pause" if playing else "play", glyph, theme.on_accent, 2, True, self.devicePixelRatioF()))
        painter.restore()


class CardGrid(ItemView):
    MIN, GAP, PAD, TEXT = 172, 4, 12, 58

    def __init__(self, hub: Hub, parent=None, rows: int = 0, context=("library", 0)):
        super().__init__(hub, parent, context)
        self.rows = rows
        self._columns, self._card = 1, 172.0

    def shown(self) -> int:
        return min(len(self.items), self.rows * self._columns) if self.rows else len(self.items)

    @property
    def _height(self) -> float:
        return self._card + self.TEXT

    def _layout(self) -> None:
        self._columns = max(2, int((self.width() + self.GAP) // (self.MIN + self.GAP)))
        self._card = (self.width() - self.GAP * (self._columns - 1)) / self._columns
        lines = math.ceil(self.shown() / self._columns)
        self.setFixedHeight(round(lines * (self._height + self.GAP)))

    def box(self, index: int) -> QRectF:
        row, column = divmod(index, self._columns)
        return QRectF(column * (self._card + self.GAP), row * (self._height + self.GAP), self._card, self._height)

    def _cover_box(self, index: int) -> QRectF:
        box, side = self.box(index), self._card - self.PAD * 2
        return QRectF(box.left() + self.PAD, box.top() + self.PAD, side, side)

    def play_spot(self, index: int) -> QRectF:
        cover = self._cover_box(index)
        return QRectF(cover.right() - 56, cover.bottom() - 56, 48, 48)

    def index_at(self, point: QPointF) -> int:
        column, row = int(point.x() // (self._card + self.GAP)), int(point.y() // (self._height + self.GAP))
        index = row * self._columns + column
        return index if 0 <= column < self._columns and 0 <= index < self.shown() and self.box(index).contains(point) else -1

    def paintEvent(self, event) -> None:
        painter = t.smooth(QPainter(self))
        ratio = self.devicePixelRatioF()
        current = self.hub.player.track
        line = self._height + self.GAP
        first = max(0, int(event.rect().top() // line)) * self._columns
        last = min(self.shown(), (int(event.rect().bottom() // line) + 1) * self._columns)
        for index in range(first, last):
            item, box, glow = self.items[index], self.box(index), self._glow.get(index, 0.0)
            if not box.intersects(QRectF(event.rect())):
                continue
            if glow:
                t.fill_round(painter, box, 8, t.faded(t.INK, 0.075 * glow))
            cover = self._cover_box(index)
            t.draw_shadow(painter, cover, 7, 12, 0.45, 5)
            draw_cover(painter, item, cover, 7, ratio)
            is_current = item.kind == "track" and current is not None and current.id == item.ident
            left, width = cover.left(), cover.width()
            t.draw_text(painter, QRectF(left, cover.bottom() + 9, width, 21), item.title, t.font(15, t.BOLD), theme.accent if is_current else t.INK)
            t.draw_text(painter, QRectF(left, cover.bottom() + 30, width, 19), item.subtitle, t.font(13, t.MEDIUM), t.SOFT)
            playing = self.is_playing(item)
            self.draw_play(painter, self.play_spot(index), 1.0 if playing else glow, playing, index == self._under and self._on_play)


class TileGrid(ItemView):
    HEIGHT, GAP = 64, 10

    def __init__(self, hub: Hub, parent=None):
        super().__init__(hub, parent)
        self._columns, self._tile = 2, 200.0

    def shown(self) -> int:
        full = len(self.items) // self._columns * self._columns
        return min(full or len(self.items), self._columns * 2)

    def _layout(self) -> None:
        width = self.width()
        self._columns = 4 if width >= 1040 else 3 if width >= 720 else 2
        self._tile = (width - self.GAP * (self._columns - 1)) / self._columns
        lines = math.ceil(self.shown() / self._columns)
        self.setFixedHeight(max(0, lines * (self.HEIGHT + self.GAP) - self.GAP))

    def box(self, index: int) -> QRectF:
        row, column = divmod(index, self._columns)
        return QRectF(column * (self._tile + self.GAP), row * (self.HEIGHT + self.GAP), self._tile, self.HEIGHT)

    def play_spot(self, index: int) -> QRectF:
        box = self.box(index)
        return QRectF(box.right() - 50, box.center().y() - 19, 38, 38)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        ratio = self.devicePixelRatioF()
        current = self.hub.player.track
        for index in range(self.shown()):
            item, box, glow = self.items[index], self.box(index), self._glow.get(index, 0.0)
            shape = t.round_path(box, 6)
            painter.fillPath(shape, t.faded(t.INK, 0.09 + 0.10 * glow))
            cover = QRectF(box.left(), box.top(), self.HEIGHT, self.HEIGHT)
            painter.save()
            painter.setClipPath(shape)
            if item.kind == "liked":
                draw_liked_cover(painter, cover, 0, ratio)
            else:
                painter.drawPixmap(cover.topLeft(), covers.pixmap(item.cover, self.HEIGHT, 0, ratio))
            painter.restore()
            playing = self.is_playing(item)
            shown = 1.0 if playing else glow
            room = box.width() - self.HEIGHT - 26 - 46 * shown
            is_current = item.kind == "track" and current is not None and current.id == item.ident
            t.draw_text(painter, QRectF(cover.right() + 14, box.top(), room, self.HEIGHT), item.title, t.font(14, t.BOLD), theme.accent if is_current else t.INK)
            self.draw_play(painter, self.play_spot(index), shown, playing, index == self._under and self._on_play)
