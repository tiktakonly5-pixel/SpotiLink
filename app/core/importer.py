"""Turns links into songs. Each link gets its own process."""

import json
import logging
import shutil
import sys
import uuid
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, Signal
from PySide6.QtGui import QImage

from . import artwork, paths
from .library import Library, Track
from .links import locked_service, platform_by_key, platform_for
from .settings import Settings

log = logging.getLogger(__name__)

PROBLEMS = {
    "locked": ("{site} songs are locked", "Their audio is encrypted, so there's nothing to save. Try the same song on YouTube or SoundCloud."),
    "unsupported": ("No sound found at this link", "Check that it opens a video or a song, then paste it again."),
    "nosound": ("This post has no sound", "The video is silent, so there's nothing to save."),
    "novideo": ("No video in this post", "It looks like a photo or text post. Paste a link to a video or a song."),
    "age": ("This one is age-restricted", "Choose the browser you're logged in with under Settings, Links. Then try again."),
    "robot": ("{site} wants proof you're a person", "Choose the browser you're logged in with under Settings, Links. Then try again."),
    "login": ("{site} only shows this to members", "Choose the browser you're logged in with under Settings, Links. Then try again."),
    "cookies": ("Your browser login couldn't be read", "Close the browser completely and try again. Firefox works most reliably."),
    "geo": ("Not available in your country", "The owner has blocked this post in your region."),
    "tiktok": ("TikTok won't show this post", "It may be private, deleted or blocked in your region."),
    "private": ("This post is private", "Only people the owner approved can open it."),
    "gone": ("This post doesn't exist", "It was deleted, or the link has a typo."),
    "soon": ("This isn't out yet", "Try again once it has been released."),
    "live": ("This is still live", "Try again when the stream has ended."),
    "network": ("No connection", "Check your internet and try again."),
    "refused": ("{site} refused the download", "Wait a minute and try again. If it keeps happening, update the downloader in Settings."),
    "folder": ("Can't write to your music folder", "Check that the folder in Settings exists and has free space."),
    "unknown": ("That didn't work", "Try again. If it keeps happening, update the downloader in Settings."),
}
NEEDS_LOGIN = {"age", "robot", "login", "cookies"}
NEEDS_UPDATE = {"refused", "unknown"}


class LinkTask(QObject):
    changed = Signal()
    peeked = Signal()
    detailed = Signal()
    pictured = Signal()
    collected = Signal()
    ended = Signal()

    def __init__(self, url: str, parent=None):
        super().__init__(parent)
        self.id = uuid.uuid4().hex[:12]
        self.url = url
        self.item = 0
        self.platform = platform_for(url)
        self.state = "looking"  # looking, waiting, ready, saving, done, failed, cancelled
        self.automatic = False
        self.batch: list[LinkTask] = []
        self.title = ""
        self.artist = ""
        self.duration = 0.0
        self.source = ""
        self.picture = QImage()
        self.items: list[dict] = []
        self.stage = "fetch"
        self.share = 0.0
        self.fetched = False
        self.problem = ""
        self.detail = ""
        self.playlist_id = 0
        self.cover = ""
        self.color = ""
        self.order: dict | None = None
        self.track_id = 0
        self.process: QProcess | None = None
        self.buffer = b""

    @property
    def folder(self) -> Path:
        return paths.TEMP / self.id

    @property
    def progress(self) -> float:
        if self.state == "done":
            return 1.0
        return self.share * 0.8 if self.stage == "fetch" and not self.fetched else 0.8 + (self.share if self.stage == "convert" else 0) * 0.2

    @property
    def active(self) -> bool:
        return self.state in ("looking", "waiting", "ready", "saving")

    def explain(self) -> tuple[str, str]:
        title, text = PROBLEMS.get(self.problem, PROBLEMS["unknown"])
        site = locked_service(self.url) or (self.platform.name if self.platform.key != "web" else "This site")
        return title.format(site=site), text.format(site=site)


class Importer(QObject):
    tasksChanged = Signal()
    saved = Signal(object, object)
    failed = Signal(object)

    PARALLEL = 3

    def __init__(self, library: Library, settings: Settings, parent=None):
        super().__init__(parent)
        self.library = library
        self.settings = settings
        self.tasks: list[LinkTask] = []
        self._spare: QProcess | None = None
        shutil.rmtree(paths.TEMP, ignore_errors=True)
        paths.TEMP.mkdir(parents=True, exist_ok=True)

    def warm_up(self) -> None:
        """Start a worker early so links open faster."""
        if self._spare is None:
            self._spare = self._spawn()

    def open(self, url: str) -> LinkTask:
        task = LinkTask(url, self)
        self._start(task)
        return task

    def save(self, task: LinkTask, title: str, artist: str, picture: QImage, playlist_id: int = 0) -> None:
        task.title, task.artist, task.playlist_id = title, artist, playlist_id
        self._store_cover(task, picture)
        task.state = "saving"
        self.tasks.insert(0, task)
        self._send_order(task)
        self.tasksChanged.emit()
        task.changed.emit()

    def save_many(self, items: list[dict], playlist_id: int) -> None:
        batch: list[LinkTask] = []
        for item in items:
            task = LinkTask(item["url"], self)
            task.item, task.automatic, task.playlist_id = item.get("item", 0), True, playlist_id
            task.title, task.artist, task.duration = item["title"], item["artist"], item["duration"]
            task.state, task.batch = "waiting", batch
            batch.append(task)
            self.tasks.insert(0, task)
        self._next_waiting()

    def retry(self, task: LinkTask) -> None:
        task.id = uuid.uuid4().hex[:12]
        task.setParent(self)
        task.automatic = task.order is None
        task.state = "looking" if task.order is None else "saving"
        task.problem = task.detail = ""
        task.stage, task.share, task.fetched, task.buffer = "fetch", 0.0, False, b""
        self._start(task)
        self.tasksChanged.emit()
        task.changed.emit()

    def cancel(self, task: LinkTask) -> None:
        if not task.active:
            return
        task.state = "cancelled"
        self._finish(task)
        if task in self.tasks:
            self.tasks.remove(task)
            self.library.drop_cover(task.cover)
            self.tasksChanged.emit()
        self._next_waiting()

    def clear_finished(self) -> None:
        self.tasks = [t for t in self.tasks if t.active]
        self.tasksChanged.emit()

    def dismiss(self, task: LinkTask) -> None:
        if task in self.tasks and not task.active:
            self.tasks.remove(task)
            self.library.drop_cover(task.cover)
            self.tasksChanged.emit()

    def running(self) -> list[LinkTask]:
        return [t for t in self.tasks if t.active]

    def shut_down(self) -> None:
        for task in [t for t in self.children() if isinstance(t, LinkTask) and t.process]:
            self._let_go(task)
        if self._spare:
            self._spare.closeWriteChannel()
            if not self._spare.waitForFinished(800):
                self._spare.kill()
            self._spare = None

    def _spawn(self) -> QProcess:
        process = QProcess(self)
        python = Path(sys.executable)
        # pythonw has no real stdin/stdout
        if python.name.lower() == "pythonw.exe":
            python = python.with_name("python.exe")
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert("PYTHONUNBUFFERED", "1")
        environment.insert("PYTHONDONTWRITEBYTECODE", "0")
        process.setProcessEnvironment(environment)
        process.setWorkingDirectory(str(paths.ROOT))
        process.setProgram(str(python))
        process.setArguments(["-X", "utf8", "-m", "app.core.worker"])
        process.start()
        return process

    def _start(self, task: LinkTask) -> None:
        if locked_service(task.url):
            QTimer.singleShot(0, lambda: self._fail(task, "locked", ""))
            return
        process, self._spare = self._spare or self._spawn(), None
        if process.state() == QProcess.ProcessState.NotRunning:
            process = self._spawn()
        task.process = process
        process.readyReadStandardOutput.connect(lambda: self._read(task))
        process.finished.connect(lambda *_: self._exited(task))
        request = {
            "op": "open",
            "url": task.url,
            "item": task.item,
            "temp": str(task.folder),
            "cache": str(paths.CACHE),
            "browser": self.settings["browser_login"],
        }
        process.write(json.dumps(request).encode("ascii") + b"\n")
        if task.order:
            process.write(json.dumps(task.order).encode("ascii") + b"\n")
        QTimer.singleShot(1500, self.warm_up)

    def _read(self, task: LinkTask) -> None:
        if not task.process:
            return
        task.buffer += bytes(task.process.readAllStandardOutput())
        *lines, task.buffer = task.buffer.split(b"\n")
        for line in lines:
            if task.active and line.strip():
                try:
                    self._handle(task, json.loads(line))
                except ValueError:
                    log.warning("Unexpected worker output: %r", line[:200])

    def _handle(self, task: LinkTask, event: dict) -> None:
        kind = event.pop("type")
        if kind == "peek":
            task.title, task.artist = event["title"], event["artist"]
            task.peeked.emit()
        elif kind == "info":
            if not task.order:
                task.title, task.artist = event["title"], event["artist"]
            task.duration, task.source, task.url = event["duration"], event["source"], event["url"]
            task.platform = platform_by_key(event["platform"])
            if task.state == "looking":
                task.state = "saving" if task.automatic else "ready"
            task.detailed.emit()
        elif kind == "collection":
            task.title, task.artist, task.items = event["title"], event["artist"], event["items"]
            task.platform = platform_by_key(event["platform"])
            task.state = "ready"
            task.collected.emit()
        elif kind == "thumb":
            picture = artwork.trim_bars(artwork.load_image(event["path"]))
            if not picture.isNull():
                task.picture = picture
                task.pictured.emit()
        elif kind == "progress":
            task.stage, task.share = event["stage"], event["share"]
        elif kind == "fetched":
            task.fetched, task.stage, task.share = True, "convert", 0.0
            if task.automatic and not task.order:
                self._store_cover(task, task.picture)
                self._send_order(task)
        elif kind == "done":
            self._done(task, event)
            return
        elif kind == "error":
            self._fail(task, event["code"], event["detail"])
            return
        task.changed.emit()

    def _exited(self, task: LinkTask) -> None:
        self._read(task)
        log_text = bytes(task.process.readAllStandardError()).decode("utf-8", "replace").strip() if task.process else ""
        if log_text:
            log.info("Worker for %s said:\n%s", task.platform.name, log_text[-4000:])
        if task.items and task.state == "ready":
            self._let_go(task)
        elif task.active:
            self._fail(task, "unknown", "The downloader stopped unexpectedly")

    def _store_cover(self, task: LinkTask, picture: QImage) -> None:
        if picture.isNull():
            picture = artwork.generate(uuid.UUID(hex=task.id.ljust(32, "0")).int & 0xFFFFFFFF)
        task.cover, task.color = artwork.store(picture)

    def _send_order(self, task: LinkTask) -> None:
        task.order = {
            "op": "save",
            "title": task.title,
            "artist": task.artist,
            "source_url": task.url,
            "folder": self.settings["music_folder"],
            "format": self.settings["format"],
            "quality": self.settings["quality"],
            "even_loudness": self.settings["even_loudness"],
            "cover": str(paths.COVERS / task.cover),
        }
        if task.process:
            task.process.write(json.dumps(task.order).encode("ascii") + b"\n")

    def _done(self, task: LinkTask, result: dict) -> None:
        track: Track = self.library.add_track(
            title=task.title,
            artist=task.artist,
            duration=float(result["duration"]),
            path=result["path"],
            cover=task.cover,
            color=task.color,
            platform=task.platform.key,
            source=task.source,
            url=task.url,
            format=result["format"],
            size=int(result["size"]),
        )
        task.state, task.track_id, task.picture = "done", track.id, QImage()
        if task.playlist_id in self.library.playlists:
            # songs finish in any order, so put it in the right spot
            later = task.batch[task.batch.index(task) + 1 :] if task.batch else []
            self.library.add_to_playlist(task.playlist_id, [track.id], before=[t.track_id for t in later])
        self._finish(task)
        self.saved.emit(task, track)
        self.tasksChanged.emit()
        self._next_waiting()

    def _fail(self, task: LinkTask, code: str, detail: str) -> None:
        if not task.active:
            return
        log.warning("Link failed (%s): %s", code, detail)
        task.state, task.problem, task.detail = "failed", code, detail
        self._finish(task)
        self.failed.emit(task)
        self.tasksChanged.emit()
        self._next_waiting()

    def _finish(self, task: LinkTask) -> None:
        self._let_go(task)
        if task not in self.tasks:
            task.setParent(None)
        task.changed.emit()
        task.ended.emit()

    def _let_go(self, task: LinkTask) -> None:
        process, task.process = task.process, None
        if process:
            process.readyReadStandardOutput.disconnect()
            process.finished.disconnect()
            process.finished.connect(process.deleteLater)
            # closing stdin stops the worker and ffmpeg
            process.closeWriteChannel()
            QTimer.singleShot(1500, process, process.kill)
        QTimer.singleShot(2500, lambda folder=task.folder: shutil.rmtree(folder, ignore_errors=True))

    def _next_waiting(self) -> None:
        busy = sum(1 for t in self.tasks if t.automatic and t.process)
        for task in reversed(self.tasks):
            if busy >= self.PARALLEL:
                break
            if task.state == "waiting":
                task.state = "looking"
                self._start(task)
                busy += 1
        self.tasksChanged.emit()
