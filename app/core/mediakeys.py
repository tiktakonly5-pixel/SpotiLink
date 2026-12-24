import logging
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Signal

from . import paths
from .library import Track

log = logging.getLogger(__name__)


class MediaKeys(QObject):
    playPressed = Signal()
    pausePressed = Signal()
    nextPressed = Signal()
    previousPressed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._controls = None
        # these calls are slow, so use a thread
        self._line = ThreadPoolExecutor(max_workers=1, thread_name_prefix="media-keys")
        self._line.submit(self._connect)

    def _connect(self) -> None:
        try:
            from winrt.windows.media import MediaPlaybackType
            from winrt.windows.media import SystemMediaTransportControlsButton as Button
            from winrt.windows.media.playback import MediaPlayer

            self._holder = MediaPlayer()  # never plays, we just need its controls
            self._holder.command_manager.is_enabled = False
            controls = self._holder.system_media_transport_controls
            controls.is_play_enabled = controls.is_pause_enabled = True
            controls.is_next_enabled = controls.is_previous_enabled = True
            signals = {
                Button.PLAY: self.playPressed,
                Button.PAUSE: self.pausePressed,
                Button.NEXT: self.nextPressed,
                Button.PREVIOUS: self.previousPressed,
            }

            def pressed(_, event):
                signal = signals.get(event.button)
                if signal:
                    signal.emit()

            controls.add_button_pressed(pressed)
            controls.display_updater.type = MediaPlaybackType.MUSIC
            controls.is_enabled = False
            self._controls = controls
        except Exception as error:
            log.info("Media keys are not available: %s", error)

    def show_track(self, track: Track | None) -> None:
        if track:
            self._line.submit(self._show_track, track.title, track.artist, track.cover)

    def show_playing(self, playing: bool) -> None:
        self._line.submit(self._show_playing, playing)

    def shut_down(self) -> None:
        self._line.submit(self._hide)
        self._line.shutdown(wait=True)

    def _show_track(self, title: str, artist: str, cover: str) -> None:
        if not self._controls:
            return
        try:
            from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream, RandomAccessStreamReference

            self._controls.is_enabled = True
            display = self._controls.display_updater
            display.music_properties.title = title
            display.music_properties.artist = artist
            file = paths.COVERS / f"small-{cover}"
            if cover and file.is_file():
                stream = InMemoryRandomAccessStream()
                writer = DataWriter(stream)
                writer.write_bytes(file.read_bytes())
                writer.store_async().get()
                writer.detach_stream()
                stream.seek(0)
                display.thumbnail = RandomAccessStreamReference.create_from_stream(stream)
            else:
                display.thumbnail = None
            display.update()
        except Exception as error:
            log.info("Could not update the media pop-up: %s", error)

    def _show_playing(self, playing: bool) -> None:
        if not self._controls:
            return
        from winrt.windows.media import MediaPlaybackStatus

        self._controls.playback_status = MediaPlaybackStatus.PLAYING if playing else MediaPlaybackStatus.PAUSED

    def _hide(self) -> None:
        if self._controls:
            self._controls.is_enabled = False
