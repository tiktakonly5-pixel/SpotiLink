from datetime import datetime

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ...core.artwork import generate, round_off
from ...core.links import PLATFORMS
from .. import theme as t
from ..cards import CardGrid, TileGrid, liked_item, playlist_item, track_item
from ..hub import Hub
from ..icons import brand
from ..kit import Ease, Paragraph, PillButton, Text, add_button
from ..theme import theme
from .base import Page


def greeting() -> str:
    hour = datetime.now().hour
    return "Good morning" if 5 <= hour < 12 else "Good afternoon" if 12 <= hour < 18 else "Good evening"


class Shelf(QWidget):
    def __init__(self, hub: Hub, title: str, page: str = "", context=("library", 0)):
        super().__init__()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 26, 0, 0)
        column.setSpacing(6)
        head = QHBoxLayout()
        head.setContentsMargins(CardGrid.PAD, 0, CardGrid.PAD, 0)  # line up with the covers
        head.addWidget(Text(title, 23, t.HEAVY, spacing=-1.5))
        head.addStretch()
        if page:
            more = Text("Show all", 13, t.BOLD, t.SOFT, link=True)
            more.clicked.connect(lambda: hub.go(page))
            head.addWidget(more)
        column.addLayout(head)
        self.grid = CardGrid(hub, rows=1, context=context)
        column.addWidget(self.grid)

    def set_items(self, items: list) -> None:
        self.setVisible(bool(items))
        self.grid.set_items(items)


class CoverFan(QWidget):
    SEEDS = (31, 12, 143)
    WIDE, TALL = 480, 352  # space for tilt and shadow

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scale = 1.0
        self.setFixedSize(self.WIDE, self.TALL)
        self._pictures = []
        self._spread = Ease(self, 900, 0.0, curve=QEasingCurve.Type.OutBack)
        self._lift = Ease(self, 300)

    def fit(self, room: int) -> None:
        self._scale = min(room / self.WIDE, 1.0)
        self.setFixedSize(round(self.WIDE * self._scale), round(self.TALL * self._scale))

    def showEvent(self, _) -> None:
        if not self._pictures:
            self._pictures = [round_off(generate(seed), 190, 16, self.devicePixelRatioF()) for seed in self.SEEDS]
        self._spread.jump(0.0)
        self._spread.to(1.0)

    def enterEvent(self, _) -> None:
        self._lift.to(1)

    def leaveEvent(self, _) -> None:
        self._lift.to(0)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        painter.scale(self._scale, self._scale)
        spread = self._spread.now * (1 + 0.16 * self._lift.now)
        for picture, side in zip((self._pictures[0], self._pictures[2], self._pictures[1]), (-1, 1, 0), strict=True):
            painter.save()
            painter.translate(self.WIDE / 2 + side * 76 * spread, 172 + abs(side) * 20 * spread - (8 * self._lift.now if side == 0 else 0))
            painter.rotate(side * 13 * spread)
            box = QRectF(-95, -95, 190, 190)
            t.draw_shadow(painter, box, 16, 26, 0.55, 12)
            painter.drawPixmap(QPointF(-95, -95), picture)
            painter.restore()


class PlatformStrip(QWidget):
    KEYS = ("youtube", "tiktok", "instagram", "soundcloud", "x", "facebook", "reddit", "twitch", "vimeo")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.platforms = [p for key in self.KEYS for p in PLATFORMS if p.key == key]
        self.setFixedHeight(56)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        x = 0
        for platform in self.platforms:
            if x + 52 > self.width() - 120:
                break
            t.fill_round(painter, QRectF(x, 2, 52, 52), 14, t.faded(t.INK, 0.07))
            t.draw_centered(painter, QPointF(x + 26, 28), brand(platform, 24, ratio=self.devicePixelRatioF()))
            x += 62
        t.draw_text(painter, QRectF(x + 6, 0, self.width() - x - 6, 56), "and 1,000+ more", t.font(14, t.SEMI), t.SOFT)


class Welcome(QWidget):
    pasteRequested = Signal()

    def __init__(self):
        super().__init__()
        column = QVBoxLayout(self)
        column.setContentsMargins(8, 10, 8, 0)
        column.setSpacing(0)
        row = QHBoxLayout()
        row.setSpacing(20)
        words = QVBoxLayout()
        words.setSpacing(0)
        words.addStretch()
        self.title = Paragraph("Any link.\nYour music.", 62, t.INK, t.HEAVY, leading=1.12)
        self.title.face = t.font(62, t.HEAVY, -3.5)
        words.addWidget(self.title)
        words.addSpacing(18)
        text = Paragraph("Paste a YouTube, TikTok or Instagram link at the top. Give it a name, pick a cover, and the song is saved on this PC.", 17, t.SOFT, leading=1.5)
        text.setMaximumWidth(460)
        words.addWidget(text)
        words.addSpacing(28)
        buttons = QHBoxLayout()
        paste = PillButton("Paste a link", "accent", "clipboard-paste", 50, size=16)
        paste.clicked.connect(self.pasteRequested)
        add_button(buttons, paste)
        buttons.addSpacing(16)
        buttons.addWidget(Text("or press Ctrl+V", 14, t.SEMI, t.SOFT))
        buttons.addStretch()
        words.addLayout(buttons)
        words.addStretch()
        row.addLayout(words, 1)
        self.fan = CoverFan()
        row.addWidget(self.fan, 0, Qt.AlignmentFlag.AlignVCenter)
        column.addLayout(row)
        column.addSpacing(32)
        column.addWidget(Text("Works with", 14, t.BOLD, t.SOFT))
        column.addSpacing(10)
        column.addWidget(PlatformStrip())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        room = self.width() - 410
        self.fan.setVisible(room > 300)
        self.fan.fit(max(room, 300))


class HomePage(Page):
    pasteRequested = Signal()

    def __init__(self, hub: Hub):
        super().__init__(hub, reach=400)
        self.greeting = Text(greeting(), 34, t.HEAVY, spacing=-2.5)
        self.add(self.greeting)
        self.column.addSpacing(18)
        self.tiles = TileGrid(hub)
        self.tiles.hovered.connect(self._tile_hovered)
        self.add(self.tiles)
        self.shelves = {
            "added": Shelf(hub, "Recently added", "library"),
            "played": Shelf(hub, "Recently played", context=("recent", 0)),
            "playlists": Shelf(hub, "Your playlists"),
            "loved": Shelf(hub, "On repeat"),
        }
        for shelf in self.shelves.values():
            self.add(shelf, self.SIDE - CardGrid.PAD)
        self.welcome = Welcome()
        self.welcome.pasteRequested.connect(self.pasteRequested)
        self.add(self.welcome)
        self.column.addStretch()
        self._base = theme.accent
        library = hub.library
        for signal in (library.tracksChanged, library.trackChanged, library.playlistsChanged, library.playlistChanged):
            signal.connect(self.invalidate)
        theme.changed.connect(self.invalidate)

    def refresh(self) -> None:
        library = self.hub.library
        songs = library.ordered("added")
        empty = not songs and not library.playlists
        self.greeting.set_text(greeting())
        self.greeting.setVisible(not empty)
        self.tiles.setVisible(not empty)
        self.welcome.setVisible(empty)

        recent = library.recently_played()
        playlists = [playlist_item(p, library) for p in reversed(library.playlists.values())]
        tiles = [liked_item(library)] + playlists[:3]
        seen = set()
        for track in recent + songs:
            if track.id not in seen:
                seen.add(track.id)
                tiles.append(track_item(track))
        self.tiles.set_items([] if empty else tiles[:8])
        self.shelves["added"].set_items([track_item(x) for x in songs[:12]])
        self.shelves["played"].set_items([track_item(x) for x in recent[:12]] if len(recent) >= 3 else [])
        self.shelves["playlists"].set_items(playlists[:12])
        loved = [x for x in library.ordered("plays") if x.plays >= 3]
        self.shelves["loved"].set_items([track_item(x) for x in loved[:12]] if len(loved) >= 3 else [])

        self._base = recent[0].color if recent and recent[0].color else songs[0].color if songs and songs[0].color else theme.accent
        self.set_tint(self._base, strength=0.30)

    def _tile_hovered(self, item) -> None:
        self.set_tint(item.color if item and item.color else self._base, strength=0.30)
