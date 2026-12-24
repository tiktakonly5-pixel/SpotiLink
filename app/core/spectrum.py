"""Bars for the visualizer. Reads the file itself, because listening to the player can freeze the app."""

import subprocess
import threading
from itertools import pairwise

import numpy as np
from PySide6.QtCore import QElapsedTimer, QObject

from .files import ffmpeg_path


class _Decoding(threading.Thread):
    """Runs on the side, ffmpeg is slow to start."""

    def __init__(self, path: str, begins: float, seconds: int, rate: int):
        super().__init__(daemon=True)
        self.path, self.begins = path, begins
        self.sound = np.zeros(0, np.int16)
        self._command = ["-v", "quiet", "-ss", f"{begins:.3f}", "-t", str(seconds), "-i", path, "-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
        self._process: subprocess.Popen | None = None
        self._unwanted = False
        self._lock = threading.Lock()

    def run(self) -> None:
        pipes = {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.DEVNULL}
        with subprocess.Popen([ffmpeg_path(), *self._command], creationflags=subprocess.CREATE_NO_WINDOW, **pipes) as process:
            with self._lock:
                self._process = process
                if self._unwanted:
                    process.kill()
            raw = process.stdout.read()
        self.sound = np.frombuffer(raw, np.int16, len(raw) // 2)

    def abandon(self) -> None:
        with self._lock:
            self._unwanted = True
            if self._process:
                self._process.kill()


class Spectrum(QObject):
    BARS = 64
    WINDOW = 2048
    RATE = 24000
    CHUNK = 180  # seconds per chunk, saves memory

    def __init__(self, player):
        super().__init__(player)
        self._player = player
        self._decoding: _Decoding | None = None
        self._ready = ("", 0.0)
        self._sound = np.zeros(0, np.int16)
        self._ends = True
        self._position = 0
        self._since = QElapsedTimer()
        self._since.start()
        self._hann = np.hanning(self.WINDOW).astype(np.float32)
        edges = np.geomspace(45, 11000, self.BARS + 1) * self.WINDOW / self.RATE
        self._bins = [(int(low), max(int(high), int(low) + 1)) for low, high in pairwise(edges)]
        self._lift = np.linspace(0, 16, self.BARS)  # boost the highs a bit
        player.positionChanged.connect(self._sync)

    def _sync(self, position: int) -> None:
        self._position = position
        self._since.restart()

    def levels(self) -> np.ndarray:
        silence = np.zeros(self.BARS, np.float32)
        track = self._player.track
        if not track or not self._player.playing:
            return silence
        # position updates are slow, so guess in between
        now = (self._position + min(self._since.elapsed(), 600)) / 1000
        self._collect()
        path, start = self._ready
        end = start + len(self._sound) / self.RATE
        inside = path == track.path and start <= now
        if not inside or (now > end - 8 and not self._ends):
            self._decode(track.path, max(now - 0.5, 0.0), now)
        if not inside or now >= end:
            return silence
        here = int((now - start) * self.RATE)
        window = self._sound[max(here - self.WINDOW, 0) : here]
        if len(window) < self.WINDOW:
            return silence
        power = np.abs(np.fft.rfft(window.astype(np.float32) / 32768 * self._hann)) / (self.WINDOW / 4)
        bars = np.array([power[low:high].max() for low, high in self._bins])
        return np.clip((20 * np.log10(bars + 1e-6) + self._lift + 58) / 52, 0, 1).astype(np.float32)

    def _decode(self, path: str, start: float, now: float) -> None:
        if self._decoding:
            begins = self._decoding.begins
            if self._decoding.path == path and begins <= now < begins + self.CHUNK:
                return
            self._decoding.abandon()
        self._decoding = _Decoding(path, start, self.CHUNK, self.RATE)
        self._decoding.start()

    def _collect(self) -> None:
        done = self._decoding
        if done and not done.is_alive():
            self._decoding = None
            self._sound = done.sound
            self._ready = (done.path, done.begins)
            self._ends = len(self._sound) < (self.CHUNK - 1) * self.RATE

    def reset(self, wait: bool = False) -> None:
        decoding, self._decoding = self._decoding, None
        if decoding:
            decoding.abandon()
            if wait:
                decoding.join(3)
        self._sound = np.zeros(0, np.int16)
        self._ready, self._ends = ("", 0.0), True
