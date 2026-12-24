import json

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..core.artwork import covers, playlist_cover_key
from . import theme as t
from .actions import add_to_playlist, playlist_menu
from .cards import draw_liked_cover
from .hub import Hub
from .icons import icon
from .kit import Clickable, Ease, IconButton, Panel, SmoothScroll, Text, clear_layout
from .theme import theme
from .tracklist import TRACKS_MIME

WIDE, SLIM = 272, 76


class NavItem(Clickable):
    def __init__(self, name: str, text: str, parent=None):
        super().__init__(parent)
        self.name = name
        self.setText(text)
        self.setAccessibleName(text)
        self.active = Ease(self, 180)
        self.slim = False
        self.setFixedHeight(46)

    def set_active(self, active: bool) -> None:
        self.active.to(1 if active else 0)

    def set_slim(self, slim: bool) -> None:
        self.slim = slim
        self.setToolTip(self.text() if slim else "")
        self.update()

    def paintEvent(self, _) -> None:
        painter = self.painter()
        box, active, hover = QRectF(self.rect()), self.active.now, self.hover.now
        t.fill_round(painter, box, 8, t.faded(t.INK, 0.10 * active + 0.05 * hover * (1 - active)))
        ink = t.mix(t.SOFT, t.INK, max(active, hover))
        x = box.center().x() if self.slim else 26
        glyph_tone = t.mix(ink, theme.accent, active)
        t.draw_centered(painter, QPointF(x, box.center().y()), icon(self.name, 22, glyph_tone, 2.1, ratio=self.devicePixelRatioF()))
        if not self.slim:
            t.draw_text(painter, box.adjusted(52, 0, -10, 0), self.text(), t.font(15, t.BOLD), ink)
        self.draw_focus(painter)


class PlaylistRow(Clickable):
    def __init__(self, hub: Hub, kind: str, ident: int, parent=None):
        super().__init__(parent)
        self.hub, self.kind, self.ident = hub, kind, ident
        self.slim = False
        self.active = Ease(self, 180)
        self.drop = Ease(self, 120)
        self.setFixedHeight(60)
        self.setAcceptDrops(True)
        self.clicked.connect(lambda: hub.go(kind, ident))
        self.refresh()

    def refresh(self) -> None:
        library = self.hub.library
        if self.kind == "liked":
            self.name, count, self.cover = "Liked Songs", len(library.liked()), ""
        else:
            playlist = library.playlists[self.ident]
            self.name, count, self.cover = playlist.name, len(library.playlist_tracks(self.ident)), playlist_cover_key(playlist, library)
        self.detail = t.plural(count, "song")
        self.setAccessibleName(f"{self.name}, {self.detail}")
        self.setToolTip(self.name if self.slim else "")
        self.update()

    def set_slim(self, slim: bool) -> None:
        self.slim = slim
        self.refresh()

    def paintEvent(self, _) -> None:
        painter = self.painter()
        ratio = self.devicePixelRatioF()
        box, hover = QRectF(self.rect()), self.hover.now
        t.fill_round(painter, box, 7, t.faded(t.INK, 0.10 * self.active.now + 0.06 * hover))
        cover = QRectF((box.width() - 44) / 2 if self.slim else 8, 8, 44, 44)
        if self.kind == "liked":
            draw_liked_cover(painter, cover, 5, ratio)
        else:
            painter.drawPixmap(cover.topLeft(), covers.pixmap(self.cover, 44, 5, ratio))
        player = self.hub.player
        current = player.is_context(self.kind, self.ident)
        if not self.slim:
            room = box.width() - 64 - (34 if current and player.playing else 10)
            t.draw_text(painter, QRectF(64, 9, room, 22), self.name, t.font(15, t.SEMI), theme.accent if current else t.INK)
            t.draw_text(painter, QRectF(64, 31, room, 19), self.detail, t.font(13, t.MEDIUM), t.SOFT)
            if current and player.playing:
                t.draw_centered(painter, QPointF(box.right() - 20, box.center().y()), icon("volume-2", 16, theme.accent, ratio=ratio))
        if self.drop.now > 0:
            painter.setBrush(t.faded(theme.accent, 0.14 * self.drop.now))
            painter.setPen(QPen(t.faded(theme.accent, self.drop.now), 2))
            painter.drawRoundedRect(box.adjusted(1, 1, -1, -1), 7, 7)
        self.draw_focus(painter)

    def contextMenuEvent(self, event) -> None:
        if self.kind == "playlist":
            menu = playlist_menu(self.hub, self, self.ident)
            menu.exec(event.globalPos())
            menu.deleteLater()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(TRACKS_MIME):
            event.acceptProposedAction()
            self.drop.to(1)

    def dragLeaveEvent(self, _) -> None:
        self.drop.to(0)

    def dropEvent(self, event) -> None:
        self.drop.to(0)
        ids = json.loads(bytes(event.mimeData().data(TRACKS_MIME)))
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        if self.kind == "liked":
            self.hub.library.set_liked(ids, True)
            self.hub.toast("Added to Liked Songs")
        else:
            add_to_playlist(self.hub, self.ident, ids)


class Sidebar(QWidget):
    def __init__(self, hub: Hub, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.slim = False
        self.setFixedWidth(WIDE)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(t.GAP)

        menu = Panel()
        rows = QVBoxLayout(menu)
        rows.setContentsMargins(8, 8, 8, 8)
        rows.setSpacing(2)
        self.nav = {
            "home": NavItem("house", "Home"),
            "library": NavItem("library", "Library"),
            "settings": NavItem("settings", "Settings"),
        }
        for page, item in self.nav.items():
            item.clicked.connect(lambda _=False, page=page: hub.go(page))
            rows.addWidget(item)
        column.addWidget(menu)

        self.panel = Panel()
        inner = QVBoxLayout(self.panel)
        inner.setContentsMargins(8, 10, 4, 8)
        inner.setSpacing(6)
        self.head = QHBoxLayout()
        self.head.setContentsMargins(12, 0, 6, 0)
        self.title = Text("Playlists", 15, t.BOLD, t.SOFT)
        self.new = IconButton("plus", "New playlist", 20, 34)
        self.new.clicked.connect(lambda: hub.edit_playlist())
        self.head.addWidget(self.title)
        self.head.addStretch()
        self.head.addWidget(self.new)
        inner.addLayout(self.head)
        self.scroll = SmoothScroll()
        holder = QWidget()
        self.rows = QVBoxLayout(holder)
        self.rows.setContentsMargins(0, 0, 4, 0)
        self.rows.setSpacing(0)
        self.scroll.setWidget(holder)
        inner.addWidget(self.scroll, 1)
        column.addWidget(self.panel, 1)

        self.items: dict[tuple[str, int], PlaylistRow] = {}
        self._page = ("home", 0)
        self.rebuild()
        hub.library.playlistsChanged.connect(self.rebuild)
        hub.library.playlistChanged.connect(lambda _: self.refresh())
        hub.library.trackChanged.connect(lambda _: self.refresh())
        hub.library.tracksChanged.connect(self.refresh)
        hub.player.playingChanged.connect(lambda _: self.refresh())
        hub.player.trackChanged.connect(lambda _: self.refresh())

    def rebuild(self) -> None:
        clear_layout(self.rows)
        self.items.clear()
        for kind, ident in [("liked", 0), *(("playlist", ident) for ident in self.hub.library.playlists)]:
            row = PlaylistRow(self.hub, kind, ident)
            row.set_slim(self.slim)
            row.active.jump(1 if self._page == (kind, ident) else 0)
            self.items[kind, ident] = row
            self.rows.addWidget(row)
        self.rows.addStretch()

    def refresh(self) -> None:
        for (kind, ident), row in self.items.items():
            if kind == "liked" or ident in self.hub.library.playlists:
                row.refresh()

    def show_page(self, page: str, ident: int) -> None:
        self._page = (page, ident)
        for name, item in self.nav.items():
            item.set_active(name == page)
        for key, row in self.items.items():
            row.active.to(1 if key == (page, ident) else 0)

    def set_slim(self, slim: bool) -> None:
        if slim == self.slim:
            return
        self.slim = slim
        self.setFixedWidth(SLIM if slim else WIDE)
        self.title.setVisible(not slim)
        self.head.setContentsMargins(*((13, 0, 17, 0) if slim else (12, 0, 6, 0)))
        for item in (*self.nav.values(), *self.items.values()):
            item.set_slim(slim)
