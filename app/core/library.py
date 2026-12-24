import logging
import os
import shutil
import sqlite3
import time
from dataclasses import dataclass, field, fields
from pathlib import Path

from PySide6.QtCore import QFile, QObject, Signal

from . import paths
from .files import claim_path, file_stem, write_tags

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id          INTEGER PRIMARY KEY,
    title       TEXT NOT NULL,
    artist      TEXT NOT NULL DEFAULT '',
    duration    REAL NOT NULL DEFAULT 0,
    path        TEXT NOT NULL,
    cover       TEXT NOT NULL DEFAULT '',
    color       TEXT NOT NULL DEFAULT '',
    platform    TEXT NOT NULL DEFAULT 'web',
    source      TEXT NOT NULL DEFAULT '',
    url         TEXT NOT NULL DEFAULT '',
    format      TEXT NOT NULL DEFAULT '',
    size        INTEGER NOT NULL DEFAULT 0,
    added       REAL NOT NULL,
    liked       REAL NOT NULL DEFAULT 0,
    plays       INTEGER NOT NULL DEFAULT 0,
    last_played REAL NOT NULL DEFAULT 0,
    outdated    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS playlists (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    cover       TEXT NOT NULL DEFAULT '',
    color       TEXT NOT NULL DEFAULT '',
    created     REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS playlist_tracks (
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    track_id    INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    position    INTEGER NOT NULL,
    PRIMARY KEY (playlist_id, track_id)
);
"""


@dataclass(slots=True)
class Track:
    id: int
    title: str
    artist: str = ""
    duration: float = 0.0  # seconds
    path: str = ""
    cover: str = ""
    color: str = ""
    platform: str = "web"
    source: str = ""  # to find duplicates
    url: str = ""
    format: str = ""
    size: int = 0
    added: float = 0.0
    liked: float = 0.0
    plays: int = 0
    last_played: float = 0.0
    outdated: int = 0  # file still has the old name or cover


@dataclass(slots=True)
class Playlist:
    id: int
    name: str
    description: str = ""
    cover: str = ""
    color: str = ""
    created: float = 0.0
    tracks: list[int] = field(default_factory=list)


_TRACK_FIELDS = tuple(f.name for f in fields(Track))
_PLAYLIST_FIELDS = tuple(f.name for f in fields(Playlist) if f.name != "tracks")

SORTS = {
    "added": (lambda t: t.added, True),
    "title": (lambda t: t.title.casefold(), False),
    "artist": (lambda t: (t.artist.casefold(), t.title.casefold()), False),
    "duration": (lambda t: t.duration, False),
    "plays": (lambda t: (t.plays, t.last_played), True),
}


class Library(QObject):
    tracksChanged = Signal()
    trackChanged = Signal(int)
    playlistsChanged = Signal()
    playlistChanged = Signal(int)

    def __init__(self, file=None):
        super().__init__()
        self._db = sqlite3.connect(file or paths.DB_FILE)
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)
        self.tracks: dict[int, Track] = {
            row[0]: Track(*row) for row in self._db.execute(f"SELECT {', '.join(_TRACK_FIELDS)} FROM tracks")
        }
        self.playlists: dict[int, Playlist] = {
            row[0]: Playlist(*row)
            for row in self._db.execute(f"SELECT {', '.join(_PLAYLIST_FIELDS)} FROM playlists ORDER BY created")
        }
        for playlist_id, track_id in self._db.execute("SELECT playlist_id, track_id FROM playlist_tracks ORDER BY position"):
            self.playlists[playlist_id].tracks.append(track_id)

    def close(self) -> None:
        self._db.close()

    def get(self, track_id: int | None) -> Track | None:
        return self.tracks.get(track_id)

    def ordered(self, sort: str = "added", reverse: bool = False) -> list[Track]:
        key, descending = SORTS.get(sort, SORTS["added"])
        return sorted(self.tracks.values(), key=key, reverse=descending != reverse)

    def liked(self) -> list[Track]:
        return sorted((t for t in self.tracks.values() if t.liked), key=lambda t: t.liked, reverse=True)

    def recently_played(self) -> list[Track]:
        return sorted((t for t in self.tracks.values() if t.last_played), key=lambda t: t.last_played, reverse=True)

    def search(self, text: str) -> list[Track]:
        words = text.casefold().split()
        if not words:
            return []
        found = []
        for track in self.tracks.values():
            title, artist = track.title.casefold(), track.artist.casefold()
            if all(word in title or word in artist for word in words):
                # best matches first
                rank = 0 if title.startswith(words[0]) else 1 if words[0] in title else 2
                found.append((rank, title, track))
        return [track for *_, track in sorted(found, key=lambda item: item[:2])]

    def by_source(self, source: str) -> Track | None:
        return next((t for t in self.tracks.values() if source and t.source == source), None)

    def add_track(self, **values) -> Track:
        values.setdefault("added", time.time())
        names = ", ".join(values)
        marks = ", ".join("?" * len(values))
        with self._db:
            cursor = self._db.execute(f"INSERT INTO tracks ({names}) VALUES ({marks})", tuple(values.values()))
        track = Track(id=cursor.lastrowid, **values)
        self.tracks[track.id] = track
        self.tracksChanged.emit()
        return track

    def update_track(self, track_id: int, quiet: bool = False, **values) -> None:
        track = self.tracks[track_id]
        for name, value in values.items():
            setattr(track, name, value)
        changes = ", ".join(f"{name} = ?" for name in values)
        with self._db:
            self._db.execute(f"UPDATE tracks SET {changes} WHERE id = ?", (*values.values(), track_id))
        if not quiet:
            self.trackChanged.emit(track_id)

    def edit_track(self, track_id: int, title: str, artist: str, cover: str, color: str) -> None:
        old_cover = self.tracks[track_id].cover
        self.update_track(track_id, title=title, artist=artist, cover=cover, color=color, outdated=1)
        if old_cover != cover:
            self.drop_cover(old_cover)

    def set_liked(self, track_ids: list[int], liked: bool) -> None:
        for track_id in track_ids:
            if bool(self.tracks[track_id].liked) != liked:
                self.update_track(track_id, liked=time.time() if liked else 0.0)

    def count_play(self, track_id: int) -> None:
        track = self.tracks.get(track_id)
        if track:
            self.update_track(track_id, plays=track.plays + 1, last_played=time.time())

    def remove_tracks(self, track_ids: list[int]) -> list[Track]:
        removed = [self.tracks.pop(i) for i in track_ids if i in self.tracks]
        with self._db:
            self._db.executemany("DELETE FROM tracks WHERE id = ?", [(t.id,) for t in removed])
        gone = {t.id for t in removed}
        touched = [p for p in self.playlists.values() if gone.intersection(p.tracks)]
        for playlist in touched:
            playlist.tracks = [i for i in playlist.tracks if i not in gone]
        for track in removed:
            if os.path.isfile(track.path) and not QFile.moveToTrash(track.path):
                log.warning("Could not move %s to the Recycle Bin", track.path)
            self.drop_cover(track.cover)
        self.tracksChanged.emit()
        for playlist in touched:
            self.playlistChanged.emit(playlist.id)
        return removed

    def refresh_files(self, busy_path: str = "") -> None:
        """Rename files after edits. Skips the song that's playing."""
        for track in list(self.tracks.values()):
            if not track.outdated or track.path == busy_path or not os.path.isfile(track.path):
                continue
            path = Path(track.path)
            try:
                write_tags(path, track.title, track.artist, track.url, paths.COVERS / track.cover if track.cover else None)
                stem = file_stem(track.title, track.artist)
                if path.stem != stem:
                    target = claim_path(path.parent, stem, path.suffix)
                    os.replace(path, target)
                    path = target
                self.update_track(track.id, quiet=True, path=str(path), outdated=0)
            except Exception:
                log.exception("Could not update the file of %s", track.title)

    def outside(self, folder: str) -> list[Track]:
        base = os.path.normcase(os.path.abspath(folder))
        return [
            t
            for t in self.tracks.values()
            if os.path.isfile(t.path) and os.path.normcase(os.path.dirname(os.path.abspath(t.path))) != base
        ]

    def move_file(self, track: Track, folder: str) -> bool:
        source = Path(track.path)
        target = None
        try:
            target = claim_path(Path(folder), source.stem, source.suffix)
            try:
                os.replace(source, target)
            except OSError:
                shutil.copy2(source, target)
            self.update_track(track.id, quiet=True, path=str(target))
        except OSError:
            log.exception("Could not move %s", source)
            if target:
                target.unlink(missing_ok=True)
            return False
        try:
            source.unlink(missing_ok=True)
        except OSError:
            log.warning("Copied, but the old file is still in use: %s", source)
        return True

    def drop_cover(self, name: str) -> None:
        if not name:
            return
        used = any(t.cover == name for t in self.tracks.values()) or any(p.cover == name for p in self.playlists.values())
        if not used:
            for file in (paths.COVERS / name, paths.COVERS / f"small-{name}"):
                file.unlink(missing_ok=True)

    def playlist_tracks(self, playlist_id: int) -> list[Track]:
        playlist = self.playlists.get(playlist_id)
        return [self.tracks[i] for i in playlist.tracks if i in self.tracks] if playlist else []

    def create_playlist(self, name: str, description: str = "", cover: str = "", color: str = "") -> Playlist:
        created = time.time()
        with self._db:
            cursor = self._db.execute(
                "INSERT INTO playlists (name, description, cover, color, created) VALUES (?, ?, ?, ?, ?)",
                (name, description, cover, color, created),
            )
        playlist = Playlist(cursor.lastrowid, name, description, cover, color, created)
        self.playlists[playlist.id] = playlist
        self.playlistsChanged.emit()
        return playlist

    def edit_playlist(self, playlist_id: int, **values) -> None:
        playlist = self.playlists[playlist_id]
        old_cover = playlist.cover
        for name, value in values.items():
            setattr(playlist, name, value)
        changes = ", ".join(f"{name} = ?" for name in values)
        with self._db:
            self._db.execute(f"UPDATE playlists SET {changes} WHERE id = ?", (*values.values(), playlist_id))
        if old_cover != playlist.cover:
            self.drop_cover(old_cover)
        self.playlistsChanged.emit()

    def delete_playlist(self, playlist_id: int) -> None:
        playlist = self.playlists.pop(playlist_id)
        with self._db:
            self._db.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))
        self.drop_cover(playlist.cover)
        self.playlistsChanged.emit()

    def add_to_playlist(self, playlist_id: int, track_ids: list[int], before: list[int] | None = None) -> int:
        songs = self.playlists[playlist_id].tracks
        fresh = [i for i in dict.fromkeys(track_ids) if i in self.tracks and i not in songs]
        if fresh:
            place = next((n for n, i in enumerate(songs) if i in (before or ())), len(songs))
            self.set_playlist_tracks(playlist_id, songs[:place] + fresh + songs[place:])
        return len(fresh)

    def remove_from_playlist(self, playlist_id: int, track_ids: list[int]) -> None:
        gone = set(track_ids)
        self.set_playlist_tracks(playlist_id, [i for i in self.playlists[playlist_id].tracks if i not in gone])

    def set_playlist_tracks(self, playlist_id: int, track_ids: list[int]) -> None:
        self.playlists[playlist_id].tracks = list(track_ids)
        with self._db:
            self._db.execute("DELETE FROM playlist_tracks WHERE playlist_id = ?", (playlist_id,))
            self._db.executemany(
                "INSERT INTO playlist_tracks (playlist_id, track_id, position) VALUES (?, ?, ?)",
                [(playlist_id, track_id, position) for position, track_id in enumerate(track_ids)],
            )
        self.playlistChanged.emit(playlist_id)
