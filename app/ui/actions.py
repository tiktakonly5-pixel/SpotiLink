import os
import subprocess
import sys

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication

from . import theme as t
from .hub import Hub, Question
from .kit import Menu
from .theme import theme


def show_in_folder(path: str) -> None:
    if sys.platform == "win32" and os.path.exists(path):
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))


def add_to_playlist(hub: Hub, playlist_id: int, track_ids: list[int]) -> None:
    playlist = hub.library.playlists[playlist_id]
    added = hub.library.add_to_playlist(playlist_id, track_ids)
    if added:
        what = hub.library.get(track_ids[0]).title if len(track_ids) == 1 else t.plural(added, "song")
        hub.toast(f"Added {what} to {playlist.name}", "Open", lambda: hub.go("playlist", playlist_id))
    else:
        hub.toast(f"Already in {playlist.name}")


def delete_tracks(hub: Hub, track_ids: list[int]) -> None:
    tracks = [hub.library.get(i) for i in track_ids if hub.library.get(i)]
    if not tracks:
        return

    def remove():
        hub.player.forget(track_ids)
        hub.library.remove_tracks(track_ids)
        hub.toast(f"Deleted {tracks[0].title}" if len(tracks) == 1 else f"Deleted {len(tracks)} songs")

    one = len(tracks) == 1
    hub.ask(
        Question(
            f"Delete “{tracks[0].title}”?" if one else f"Delete {len(tracks)} songs?",
            f"{'It leaves' if one else 'They leave'} your library and all playlists. The {'file moves' if one else 'files move'} to the Recycle Bin.",
            "Delete",
            remove,
            danger=True,
        )
    )


def delete_playlist(hub: Hub, playlist_id: int) -> None:
    playlist = hub.library.playlists.get(playlist_id)
    if playlist:
        hub.ask(
            Question(
                f"Delete “{playlist.name}”?",
                "Only the playlist goes away. Its songs stay in your library.",
                "Delete",
                lambda: hub.library.delete_playlist(playlist_id),
                danger=True,
            )
        )


def track_menu(hub: Hub, parent, track_ids: list[int], playlist_id: int = 0) -> Menu:
    library, player = hub.library, hub.player
    menu = Menu(parent)
    track = library.get(track_ids[0])
    single = len(track_ids) == 1

    def queue(first: bool):
        player.enqueue(track_ids, first)
        hub.toast("Plays next" if first else "Added to the queue")

    menu.add("Play next", "corner-down-left", lambda: queue(True))
    menu.add("Add to queue", "list-end", lambda: queue(False))
    submenu = menu.add_menu("Add to playlist", "list-plus")
    submenu.add("New playlist", "plus", lambda: hub.edit_playlist(0, track_ids))
    if library.playlists:
        submenu.addSeparator()
        for playlist in library.playlists.values():
            submenu.add(playlist.name, "list-music", lambda p=playlist.id: add_to_playlist(hub, p, track_ids))
    menu.addSeparator()

    all_liked = all(library.get(i).liked for i in track_ids)
    if all_liked:
        menu.add("Remove from Liked Songs", "heart", lambda: library.set_liked(track_ids, False), theme.accent, fill=True)
    else:
        menu.add("Add to Liked Songs", "heart", lambda: library.set_liked(track_ids, True))
    if single:
        menu.add("Edit name and cover", "pencil", lambda: hub.trackEditRequested.emit(track.id))
        menu.add("Show in folder", "folder-open", lambda: show_in_folder(track.path))
        if track.url:
            menu.add("Copy link", "link", lambda: (QGuiApplication.clipboard().setText(track.url), hub.toast("Link copied")))
            menu.add("Open original post", "external-link", lambda: QDesktopServices.openUrl(QUrl(track.url)))
    menu.addSeparator()
    if playlist_id:
        menu.add("Remove from this playlist", "list-x", lambda: library.remove_from_playlist(playlist_id, track_ids))
    menu.add("Delete" if single else f"Delete {len(track_ids)} songs", "trash-2", lambda: delete_tracks(hub, track_ids), t.DANGER)
    return menu


def playlist_menu(hub: Hub, parent, playlist_id: int) -> Menu:
    menu = Menu(parent)
    ids = list(hub.library.playlists[playlist_id].tracks)
    menu.add("Play", "play", lambda: hub.player.play_tracks(ids, context=("playlist", playlist_id)), enabled=bool(ids))
    menu.add("Shuffle", "shuffle", lambda: hub.player.play_tracks(ids, context=("playlist", playlist_id), shuffled=True), enabled=bool(ids))
    menu.add("Add to queue", "list-end", lambda: (hub.player.enqueue(ids), hub.toast("Added to the queue")), enabled=bool(ids))
    menu.addSeparator()
    menu.add("Edit name and cover", "pencil", lambda: hub.edit_playlist(playlist_id))
    menu.add("Delete playlist", "trash-2", lambda: delete_playlist(hub, playlist_id), t.DANGER)
    return menu
