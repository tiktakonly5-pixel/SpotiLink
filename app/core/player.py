import logging
import os
import random

from PySide6.QtCore import QEasingCurve, QObject, QTimer, QUrl, QVariantAnimation, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer

from .library import Library, Track
from .settings import Settings
from .spectrum import Spectrum

log = logging.getLogger(__name__)

REPEAT_MODES = ("off", "all", "one")


class Player(QObject):
    trackChanged = Signal(object)
    playingChanged = Signal(bool)
    positionChanged = Signal(int)  # ms
    durationChanged = Signal(int)
    queueChanged = Signal()
    modeChanged = Signal()
    volumeChanged = Signal()
    problem = Signal(str)

    def __init__(self, library: Library, settings: Settings):
        super().__init__()
        self.library = library
        self.settings = settings

        self.context = ("library", 0)
        self._order: list[int] = []
        self._original: list[int] = []  # order before shuffle
        self._index = -1
        self._queued: list[int] = []  # added with 'play next'
        self._current: int | None = None
        self._playing = False
        self._counted = False
        self._misses = 0
        self._resume_at = 0

        self._output = QAudioOutput(self)
        self._media = QMediaPlayer(self)
        self._media.setAudioOutput(self._output)
        self._media.positionChanged.connect(self._on_position)
        self._media.durationChanged.connect(lambda length: self.durationChanged.emit(int(length)))
        self._media.mediaStatusChanged.connect(self._on_status)
        self._media.errorOccurred.connect(self._on_error)

        # short fade, no clicking sound
        self._gain = 1.0
        self._fade = QVariantAnimation(self, duration=160, easingCurve=QEasingCurve.Type.InOutSine)
        self._fade.valueChanged.connect(self._set_gain)
        self._fade.finished.connect(self._fade_done)

        self._devices = QMediaDevices(self)
        self._devices.audioOutputsChanged.connect(self.apply_device)
        self.apply_device()
        self._apply_volume()

        self.spectrum = Spectrum(self)

    @property
    def track(self) -> Track | None:
        return self.library.get(self._current)

    @property
    def playing(self) -> bool:
        return self._playing

    @property
    def position(self) -> int:
        return self._resume_at or self._media.position()

    @property
    def duration(self) -> int:
        track = self.track
        return self._media.duration() or (int(track.duration * 1000) if track else 0)

    @property
    def shuffle(self) -> bool:
        return self.settings["shuffle"]

    @property
    def repeat(self) -> str:
        return self.settings["repeat"]

    @property
    def volume(self) -> float:
        return self.settings["volume"]

    @property
    def muted(self) -> bool:
        return self.settings["muted"]

    def is_context(self, kind: str, ident: int = 0) -> bool:
        return self._current is not None and self.context == (kind, ident)

    def upcoming(self, limit: int = 50) -> list[tuple[str, int, Track]]:
        rows = [("queued", i, self.library.get(t)) for i, t in enumerate(self._queued)]
        ahead = [("order", i, self.library.get(self._order[i])) for i in range(self._index + 1, len(self._order))]
        if self.repeat == "all" and len(ahead) < limit:
            ahead += [("order", i, self.library.get(self._order[i])) for i in range(0, max(self._index, 0))]
        return [row for row in rows + ahead if row[2]][:limit]

    def play_tracks(self, track_ids: list[int], start: int | None = None, context=("library", 0), shuffled: bool | None = None) -> None:
        ids = [i for i in track_ids if i in self.library.tracks]
        if not ids:
            return
        if shuffled is not None and shuffled != self.shuffle:
            self.settings["shuffle"] = shuffled
            self.modeChanged.emit()
        self.context = context
        self._original = ids
        self._misses = 0
        if self.shuffle:
            first = start if start in ids else random.choice(ids)
            rest = [i for i in ids if i != first]
            random.shuffle(rest)
            self._order, self._index = [first, *rest], 0
        else:
            self._order = list(ids)
            self._index = ids.index(start) if start in ids else 0
        self._load(self._order[self._index])

    def toggle(self) -> None:
        self.pause() if self._playing else self.play()

    def play(self) -> None:
        if self._current is None:
            songs = [t.id for t in self.library.ordered("added")]
            self.play_tracks(songs)
            return
        if self._media.source().isEmpty():
            self._load(self._current, position=self._resume_at)
            return
        self._set_playing(True)
        self._media.play()
        self._fade_to(1.0)

    def pause(self) -> None:
        if self._playing:
            self._set_playing(False)
            self._fade_to(0.0)

    def next(self) -> None:
        self._advance(by_hand=True)

    def previous(self) -> None:
        if self._current is None:
            return
        if self.position > 3000 or not self._order:
            self.seek(0)
            return
        if self._order[self._index] == self._current:
            if self._index <= 0 and self.repeat != "all":
                self.seek(0)
                return
            self._index = (self._index - 1) % len(self._order)
        self._load(self._order[self._index])

    def jump(self, kind: str, place: int) -> None:
        if kind == "queued" and place < len(self._queued):
            track_id = self._queued[place]
            del self._queued[: place + 1]
            self._load(track_id)
        elif kind == "order" and place < len(self._order):
            self._index = place
            self._load(self._order[place])

    def seek(self, position: int) -> None:
        if self._media.source().isEmpty():
            self._resume_at = position
        else:
            self._media.setPosition(position)
        self.positionChanged.emit(position)

    def enqueue(self, track_ids: list[int], first: bool = False) -> None:
        ids = [i for i in track_ids if i in self.library.tracks]
        self._queued = ids + self._queued if first else self._queued + ids
        self.queueChanged.emit()

    def drop_upcoming(self, kind: str, place: int) -> None:
        if kind == "queued":
            del self._queued[place]
        else:
            del self._order[place]
            self._index -= place < self._index
        self.queueChanged.emit()

    def forget(self, track_ids: list[int]) -> None:
        gone = set(track_ids)
        was_playing = self._playing
        lost_current = self._current in gone
        before = sum(1 for i in self._order[: self._index] if i in gone)
        self._order = [i for i in self._order if i not in gone]
        self._original = [i for i in self._original if i not in gone]
        self._queued = [i for i in self._queued if i not in gone]
        self._index -= before
        if lost_current:
            self._stop()
            if self._index < len(self._order) and self._order:
                self._index = max(self._index, 0)
                self._load(self._order[self._index], autoplay=was_playing)
            else:
                self._current, self._index = None, -1
                self.trackChanged.emit(None)
        self.queueChanged.emit()

    def release(self) -> int:
        """Close the file so it can be moved."""
        position = self.position
        playing = self._playing
        self._stop()
        self._resume_at = position
        return position if playing else -1

    def set_shuffle(self, on: bool) -> None:
        if on == self.shuffle:
            return
        self.settings["shuffle"] = on
        if self._order and self._current is not None:
            if on:
                rest = [i for i in self._original if i != self._current]
                random.shuffle(rest)
                self._order, self._index = [self._current, *rest], 0
            else:
                self._order = list(self._original)
                self._index = self._order.index(self._current) if self._current in self._order else 0
        self.modeChanged.emit()
        self.queueChanged.emit()

    def cycle_repeat(self) -> None:
        self.settings["repeat"] = REPEAT_MODES[(REPEAT_MODES.index(self.repeat) + 1) % 3]
        self.modeChanged.emit()
        self.queueChanged.emit()

    def set_volume(self, volume: float) -> None:
        self.settings["volume"] = round(min(max(volume, 0.0), 1.0), 3)
        if self.muted and volume > 0:
            self.settings["muted"] = False
        self._apply_volume()
        self.volumeChanged.emit()

    def set_muted(self, muted: bool) -> None:
        self.settings["muted"] = muted
        if not muted and self.volume < 0.02:
            self.settings["volume"] = 0.3
        self._apply_volume()
        self.volumeChanged.emit()

    def session(self) -> dict:
        if self._current is None:
            return {}
        return {
            "context": list(self.context),
            "order": self._order[:2000],
            "original": self._original[:2000],
            "queued": self._queued[:500],
            "index": self._index,
            "track": self._current,
            "position": self.position,
        }

    def restore(self, state: dict) -> None:
        try:
            known = self.library.tracks
            if state.get("track") not in known:
                return
            current = state["track"]
            self._order = [i for i in state["order"] if i in known]
            self._original = [i for i in state["original"] if i in known]
            self._queued = [i for i in state["queued"] if i in known]
            self._index = self._order.index(current) if current in self._order else -1
            self.context = (str(state["context"][0]), int(state["context"][1]))
            self._current = current
            self._resume_at = int(state["position"])
        except (KeyError, TypeError, ValueError, IndexError):
            log.warning("The last session could not be restored")
            return
        self.trackChanged.emit(self.track)
        self.durationChanged.emit(self.duration)
        self.positionChanged.emit(self.position)
        self.queueChanged.emit()

    def _load(self, track_id: int, autoplay: bool = True, position: int = 0) -> None:
        self._fade.stop()
        self._current = track_id
        self._counted = False
        track = self.track
        self._resume_at = position
        self._set_gain(1.0)
        if not track or not os.path.isfile(track.path):
            self._missing(track, autoplay)
            return
        self._media.setSource(QUrl.fromLocalFile(track.path))
        self.trackChanged.emit(track)
        self.durationChanged.emit(self.duration)
        self.queueChanged.emit()
        if autoplay:
            self._media.play()
        self._set_playing(autoplay)

    def _missing(self, track: Track | None, autoplay: bool) -> None:
        self._stop()
        self.trackChanged.emit(track)
        self._skip(f"“{track.title}” is missing from your music folder" if track else "That song is gone", autoplay)

    def _skip(self, reason: str, autoplay: bool = True) -> None:
        """Skip a broken song, but don't loop forever."""
        self._misses += 1
        self.problem.emit(reason)
        if autoplay and self._misses < min(len(self._order), 5):
            QTimer.singleShot(900, lambda: self._advance(by_hand=False) if not self._playing else None)

    def _stop(self) -> None:
        self._fade.stop()
        self._media.stop()
        self._media.setSource(QUrl())
        self.spectrum.reset(wait=True)
        self._set_playing(False)

    def _advance(self, by_hand: bool) -> None:
        if self._queued:
            track_id = self._queued.pop(0)
            self._load(track_id)
            return
        if not self._order:
            return
        if self._index + 1 < len(self._order):
            self._index += 1
        elif self.repeat == "all" or by_hand:
            if self.shuffle and len(self._order) > 2:
                last = self._order[-1]
                random.shuffle(self._order)
                if self._order[0] == last:
                    self._order.append(self._order.pop(0))
            self._index = 0
        else:
            self._media.pause()
            self._media.setPosition(0)
            self._set_playing(False)
            self.positionChanged.emit(0)
            return
        self._load(self._order[self._index])

    def _set_playing(self, playing: bool) -> None:
        if playing != self._playing:
            self._playing = playing
            self.playingChanged.emit(playing)

    def _on_position(self, position: int) -> None:
        if self._resume_at:
            return
        self.positionChanged.emit(position)
        length = self.duration
        if position > 500:
            self._misses = 0
        if not self._counted and self._playing and position > min(30_000, max(length // 2, 1000)):
            self._counted = True
            self.library.count_play(self._current)

    def _on_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia) and self._resume_at:
            position, self._resume_at = self._resume_at, 0
            self._media.setPosition(position)
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            # changing songs right here can freeze the app
            QTimer.singleShot(0, self._ended)

    def _ended(self) -> None:
        if self._media.mediaStatus() != QMediaPlayer.MediaStatus.EndOfMedia:
            return
        if self.repeat == "one":
            self._counted = False
            self._media.setPosition(0)
            self._media.play()
        else:
            self._advance(by_hand=False)

    def _on_error(self, error, text: str) -> None:
        log.error("Playback error %s: %s", error, text)
        track, was_playing = self.track, self._playing
        self._set_playing(False)
        self._skip(f"“{track.title}” can't be played" if track else "That song can't be played", was_playing)

    def _fade_to(self, target: float) -> None:
        self._fade.stop()
        self._fade.setStartValue(self._gain)
        self._fade.setEndValue(target)
        self._fade.start()

    def _fade_done(self) -> None:
        if not self._playing:
            self._media.pause()

    def _set_gain(self, gain: float) -> None:
        self._gain = float(gain)
        self._apply_volume()

    def _apply_volume(self) -> None:
        # makes the volume slider feel even
        loudness = 0.0 if self.muted else self.volume**2
        self._output.setVolume(loudness * self._gain)

    def apply_device(self) -> None:
        wanted = self.settings["output_device"]
        outputs = QMediaDevices.audioOutputs()
        chosen = next((d for d in outputs if bytes(d.id()).decode("utf-8", "replace") == wanted), None)
        self._output.setDevice(chosen or QMediaDevices.defaultAudioOutput())
