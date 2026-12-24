from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from ..core.importer import Importer
from ..core.library import Library, Track
from ..core.player import Player
from ..core.settings import Settings


@dataclass
class Question:
    title: str
    text: str
    confirm: str
    action: Callable
    danger: bool = False
    decline: str = "Cancel"


class Hub(QObject):
    goRequested = Signal(str, int)
    toastRequested = Signal(str, str, object)
    linkRequested = Signal(str)
    trackEditRequested = Signal(int)
    playlistEditRequested = Signal(int, object)
    questionRequested = Signal(object)

    def __init__(self, library: Library, settings: Settings, player: Player, importer: Importer):
        super().__init__()
        self.library, self.settings, self.player, self.importer = library, settings, player, importer

    def go(self, page: str, ident: int = 0) -> None:
        self.goRequested.emit(page, ident)

    def toast(self, text: str, button: str = "", action: Callable | None = None) -> None:
        self.toastRequested.emit(text, button, action)

    def open_link(self, url: str) -> None:
        self.linkRequested.emit(url)

    def ask(self, question: Question) -> None:
        self.questionRequested.emit(question)

    def edit_playlist(self, ident: int = 0, track_ids: list[int] | None = None) -> None:
        self.playlistEditRequested.emit(ident, track_ids or [])

    def context_tracks(self, kind: str, ident: int = 0) -> list[Track]:
        if kind == "liked":
            return self.library.liked()
        if kind == "playlist":
            return self.library.playlist_tracks(ident)
        if kind == "recent":
            return self.library.recently_played()
        return self.library.ordered(self.settings["library_sort"])

    def context_name(self, kind: str, ident: int = 0) -> str:
        if kind == "playlist":
            playlist = self.library.playlists.get(ident)
            return playlist.name if playlist else "Playlist"
        return {"liked": "Liked Songs", "recent": "Recently played", "search": "Search"}.get(kind, "Library")

    def toggle_context(self, kind: str, ident: int = 0) -> None:
        if self.player.is_context(kind, ident):
            self.player.toggle()
        else:
            self.player.play_tracks([t.id for t in self.context_tracks(kind, ident)], context=(kind, ident))

    def play_track(self, track_id: int, ids: list[int] | None = None, context=("library", 0)) -> None:
        if track_id == (self.player.track.id if self.player.track else None) and self.player.context == tuple(context):
            self.player.toggle()
            return
        self.player.play_tracks(ids or [t.id for t in self.context_tracks(*context)], start=track_id, context=tuple(context))
