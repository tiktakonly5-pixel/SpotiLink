from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QWidget

from ...core.artwork import covers, playlist_color, playlist_cover_key
from ...core.links import platform_by_key
from .. import theme as t
from ..actions import playlist_menu
from ..cards import CardGrid, draw_liked_cover, playlist_item, track_item
from ..hub import Hub
from ..icons import brand, icon
from ..kit import Chip, Clickable, Dropdown, IconButton, PlayButton, Text, clear_layout
from ..theme import theme
from ..tracklist import TrackList
from .base import EmptyState, Page, StickyBar, fitting_font

SORT_NAMES = [("added", "Newest first"), ("title", "Title"), ("artist", "Artist"), ("duration", "Length"), ("plays", "Most played")]


class BigHeader(Clickable):
    SIDE, LEFT, SHADOW = 208, Page.SIDE, 34

    def __init__(self, hub: Hub, kind: str, parent=None):
        super().__init__(parent)
        self.hub, self.kind, self.ident = hub, kind, 0
        self.name = self.detail = self.note = self.cover = ""
        self.setFixedHeight(4 + self.SIDE + self.SHADOW)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.focus_radius = 10
        if kind == "liked":
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        else:
            self.clicked.connect(lambda: hub.edit_playlist(self.ident))

    def paintEvent(self, _) -> None:
        painter = self.painter()
        ratio = self.devicePixelRatioF()
        side = self.SIDE if self.width() > 620 else 150
        cover = QRectF(self.LEFT, self.height() - self.SHADOW - side, side, side)
        t.draw_shadow(painter, cover, 8, 28, 0.5, 6)
        if self.kind == "liked":
            draw_liked_cover(painter, cover, 8, ratio)
        else:
            painter.drawPixmap(cover.topLeft(), covers.pixmap(self.cover, side, 8, ratio))
            if self.hover.now > 0:
                painter.setOpacity(self.hover.now)
                t.fill_round(painter, cover, 8, t.faded("#000000", 0.55))
                t.draw_centered(painter, cover.center() - QPointF(0, 12), icon("pencil", 38, t.INK, 1.7, ratio=ratio))
                t.draw_text(painter, QRectF(cover.left(), cover.center().y() + 20, side, 22), "Edit playlist", t.font(14, t.BOLD), t.INK, Qt.AlignmentFlag.AlignCenter)
                painter.setOpacity(1)
        x = cover.right() + 26
        room = self.width() - self.LEFT - x
        face = fitting_font(self.name, room)
        height = round(face.pixelSize() * 1.24)
        bottom = cover.bottom() - 2
        t.draw_text(painter, QRectF(x, bottom - 22, room, 22), self.detail, t.font(14, t.SEMI), t.faded(t.INK, 0.8))
        y = bottom - 30
        if self.note:
            y -= 24
            t.draw_text(painter, QRectF(x, y, room, 22), self.note, t.font(14, t.MEDIUM), t.faded(t.INK, 0.66))
        t.draw_text(painter, QRectF(x - 2, y - height - 2, room, height), self.name, face, t.INK)
        t.draw_text(painter, QRectF(x, y - height - 28, room, 22), "Playlist", t.font(14, t.SEMI), t.INK)


class SongsPage(Page):
    def __init__(self, hub: Hub, kind: str):
        super().__init__(hub, reach=430 if kind != "library" else 300)
        self.kind, self.ident = kind, 0
        self.filter = ""

        if kind == "library":
            self.heading = Text("Library", 44, t.HEAVY, spacing=-3)
            self.detail = Text("", 14, t.SEMI, t.faded(t.INK, 0.72))
            self.add(self.heading)
            self.column.addSpacing(2)
            self.add(self.detail)
            self.column.addSpacing(18)
        else:
            self.column.addSpacing(16)
            self.header = BigHeader(hub, kind)
            self.add(self.header, 0)

        self.tools = QWidget()
        row = QHBoxLayout(self.tools)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.play = PlayButton(54)
        self.shuffle = IconButton("shuffle", "Shuffle", 24, 42, dot=True)
        self.play.clicked.connect(self._play)
        self.shuffle.clicked.connect(lambda: hub.player.set_shuffle(not hub.player.shuffle))
        row.addWidget(self.play)
        row.addWidget(self.shuffle)
        if kind == "playlist":
            self.more = IconButton("ellipsis", "More", 24, 42)
            self.more.clicked.connect(self._open_menu)
            row.addWidget(self.more)
        row.addStretch()
        if kind == "library":
            self.sort = Dropdown(SORT_NAMES, hub.settings["library_sort"], plain=True)
            self.sort.chosen.connect(lambda key: hub.settings.__setitem__("library_sort", key))
            self.as_list = IconButton("list", "List", 20, 36)
            self.as_grid = IconButton("layout-grid", "Grid", 19, 36)
            self.as_list.clicked.connect(lambda: hub.settings.__setitem__("library_view", "list"))
            self.as_grid.clicked.connect(lambda: hub.settings.__setitem__("library_view", "grid"))
            row.addWidget(self.sort)
            row.addSpacing(4)
            row.addWidget(self.as_list)
            row.addWidget(self.as_grid)
        self.add(self.tools)
        self.column.addSpacing(14)

        if kind == "library":
            self.chips = QWidget()
            self.chip_row = QHBoxLayout(self.chips)
            self.chip_row.setContentsMargins(0, 0, 0, 0)
            self.chip_row.setSpacing(8)
            self.add(self.chips)
            self.column.addSpacing(16)
            self.grid = CardGrid(hub)
            self.add(self.grid, self.SIDE - CardGrid.PAD)

        self.list = TrackList(hub)
        self.list.sortRequested.connect(self._sort_by)
        self.add(self.list)
        self.empty = self._make_empty()
        self.add(self.empty)
        self.column.addStretch()

        self.sticky = StickyBar(self, 250 if kind != "library" else 150)
        self.sticky.play.clicked.connect(self._play)

        library, player = hub.library, hub.player
        for signal in (library.tracksChanged, library.playlistsChanged, library.playlistChanged):
            signal.connect(self.invalidate)
        library.trackChanged.connect(self._track_changed)
        hub.importer.tasksChanged.connect(self._imports_changed)
        player.playingChanged.connect(self._show_playing)
        player.trackChanged.connect(self._show_playing)
        player.modeChanged.connect(self._show_playing)
        hub.settings.changed.connect(self._setting_changed)
        theme.changed.connect(self.invalidate)
        self._show_playing()

    def _make_empty(self) -> EmptyState:
        if self.kind == "library":
            return EmptyState("music", "Your library is empty", "Paste a link at the top and your first song lands here.")
        if self.kind == "liked":
            return EmptyState("heart", "Songs you like show up here", "Press the heart next to any song to keep it close.", "Go to Library", lambda: self.hub.go("library"))
        return EmptyState("list-music", "This playlist is empty", "Drag songs onto it in the sidebar, or right-click a song and choose Add to playlist.", "Go to Library", lambda: self.hub.go("library"))

    def open(self, ident: int) -> None:
        if ident != self.ident or self.kind != "playlist":
            self.verticalScrollBar().setValue(0)
        self.ident = ident
        self.list.chosen.clear()
        self.invalidate()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.sticky.setGeometry(0, 0, self.width(), StickyBar.HEIGHT)
        self.handle.raise_()

    def _track_changed(self, _) -> None:
        if self.kind == "liked" or (self.kind == "library" and self.hub.settings["library_sort"] != "added") or self.kind == "playlist" or self.kind == "library" and self.hub.settings["library_view"] == "grid":
            self.invalidate()

    def _setting_changed(self, key: str, _) -> None:
        if key in ("library_sort", "library_view", "cover_tint"):
            self.invalidate()

    def _sort_by(self, key: str) -> None:
        if self.kind == "library":
            self.hub.settings["library_sort"] = key

    def _show_playing(self, *_) -> None:
        player = self.hub.player
        on = player.playing and player.is_context(self.kind, self.ident)
        self.play.set_playing(on)
        self.sticky.play.set_playing(on)
        self.shuffle.set_on(player.shuffle)

    def _play(self) -> None:
        if self.kind == "library" and self.filter and not self.hub.player.is_context("library"):
            self.hub.player.play_tracks([track.id for track in self.list.tracks], context=("library", 0))
        else:
            self.hub.toggle_context(self.kind, self.ident)

    def _open_menu(self) -> None:
        menu = playlist_menu(self.hub, self.more, self.ident)
        menu.exec(self.more.mapToGlobal(QPoint(0, self.more.height() + 4)))
        menu.deleteLater()

    def color_changed(self, color) -> None:
        self.sticky.color = color
        self.sticky.update()

    def refresh(self) -> None:
        library, settings = self.hub.library, self.hub.settings
        if self.kind == "playlist" and self.ident not in library.playlists:
            self.hub.go("home")
            return
        tracks = self.hub.context_tracks(self.kind, self.ident)
        length = sum(track.duration for track in tracks)
        summary = f"{t.plural(len(tracks), 'song')}, {t.spoken_time(length)}" if tracks else "No songs yet"

        if self.kind == "library":
            self._fill_chips(tracks)
            size = sum(track.size for track in tracks)
            self.detail.set_text(f"{summary}, {t.file_size(size)}" if tracks else "No songs yet")
            if self.filter:
                tracks = [track for track in tracks if track.platform == self.filter]
            self.sort.set_value(settings["library_sort"])
            self.list.sort = settings["library_sort"]
            as_grid = settings["library_view"] == "grid"
            self.as_grid.set_on(as_grid)
            self.as_list.set_on(not as_grid)
            self.grid.setVisible(as_grid and bool(tracks))
            self.list.setVisible(not as_grid and bool(tracks))
            self.grid.set_items([track_item(track) for track in tracks] if as_grid else [])
            self.sticky.title = "Library"
            newest = library.ordered("added")
            self.set_tint(newest[0].color if newest and newest[0].color else theme.accent, strength=0.26)
        else:
            header = self.header
            if self.kind == "liked":
                header.name, header.note, color = "Liked Songs", "", theme.accent
            else:
                playlist = library.playlists[self.ident]
                header.ident, header.name, header.note = playlist.id, playlist.name, playlist.description
                header.cover, color = playlist_cover_key(playlist, library), playlist_color(playlist, library)
                header.setAccessibleName(f"Edit {playlist.name}")
            header.detail = summary
            header.update()
            self.sticky.title = header.name
            self.set_tint(color, strength=0.36)
            self.list.setVisible(bool(tracks))

        self.tools.setVisible(bool(library.tracks) if self.kind == "library" else bool(tracks) or self.kind == "playlist")
        self.play.setEnabled(bool(tracks))
        self.list.set_tracks(tracks, (self.kind, self.ident), self.ident if self.kind == "playlist" else 0)
        self.empty.setVisible(not tracks)
        if self.kind == "playlist":
            coming = any(task.playlist_id == self.ident for task in self.hub.importer.running())
            if coming:
                self.empty.say("Your songs are on their way", "They show up here one by one.", button=False)
            else:
                self.empty.say("This playlist is empty", "Drag songs onto it in the sidebar, or right-click a song and choose Add to playlist.")
        self._show_playing()

    def _imports_changed(self) -> None:
        if self.kind == "playlist" and self.empty.isVisible():
            self.invalidate()

    def _fill_chips(self, tracks: list) -> None:
        counts: dict[str, int] = {}
        for track in tracks:
            counts[track.platform] = counts.get(track.platform, 0) + 1
        if self.filter not in counts:
            self.filter = ""
        clear_layout(self.chip_row)
        self.chips.setVisible(len(counts) > 1)
        for key in ["", *sorted(counts, key=counts.get, reverse=True)[:7]]:
            platform = platform_by_key(key)
            chip = Chip(platform.name if key else "All", pixmap=(lambda size, color, ratio, p=platform: brand(p, size, color, ratio)) if key else None)
            chip.setChecked(key == self.filter)
            chip.lit.jump(1.0 if key == self.filter else 0.0)
            chip.clicked.connect(lambda _=False, key=key: self._filter_by(key))
            self.chip_row.addWidget(chip)
        self.chip_row.addStretch()

    def _filter_by(self, key: str) -> None:
        self.filter = key
        self.invalidate()


class SearchPage(Page):
    def __init__(self, hub: Hub):
        super().__init__(hub, reach=240)
        self.text = ""
        self.heading = Text("", 30, t.HEAVY, spacing=-2)
        self.add(self.heading)
        self.column.addSpacing(18)
        self.list = TrackList(hub)
        self.add(self.list)
        self.lists_title = Text("Playlists", 22, t.HEAVY, spacing=-1.5)
        self.column.addSpacing(26)
        self.add(self.lists_title)
        self.column.addSpacing(6)
        self.playlists = CardGrid(hub, rows=1)
        self.add(self.playlists, self.SIDE - CardGrid.PAD)
        self.empty = EmptyState("search", "Nothing found", "Check the spelling, or paste a link at the top to add something new.")
        self.add(self.empty)
        self.column.addStretch()
        for signal in (hub.library.tracksChanged, hub.library.playlistsChanged, hub.library.trackChanged):
            signal.connect(self.invalidate)

    def search(self, text: str) -> None:
        self.text = text
        self.verticalScrollBar().setValue(0)
        self.invalidate()

    def refresh(self) -> None:
        library = self.hub.library
        tracks = library.search(self.text)
        words = self.text.casefold().split()
        lists = [p for p in library.playlists.values() if words and all(word in p.name.casefold() for word in words)]
        found = bool(tracks or lists)
        self.heading.set_text(f"Results for “{self.text}”")
        self.heading.setVisible(found)
        self.list.setVisible(bool(tracks))
        self.list.set_tracks(tracks, ("search", 0))
        self.lists_title.setVisible(bool(lists))
        self.playlists.setVisible(bool(lists))
        self.playlists.set_items([playlist_item(p, library) for p in lists])
        self.empty.setVisible(not found)
        self.empty.title.set_text(f"Nothing called “{self.text}”")
        self.set_tint("#4a4a4a", strength=0.2)
