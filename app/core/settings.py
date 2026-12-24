import json
import logging
import os

from PySide6.QtCore import QObject, QStandardPaths, QTimer, Signal

from . import paths

log = logging.getLogger(__name__)


def default_music_folder() -> str:
    music = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.MusicLocation)
    return os.path.normpath(os.path.join(music or os.path.expanduser("~"), "SpotiLink"))


DEFAULTS = {
    "music_folder": "",
    "format": "mp3",
    "quality": "high",
    "even_loudness": False,
    "watch_clipboard": True,
    "browser_login": "",
    "output_device": "",
    "resume": True,
    "close_to_tray": False,
    "accent": "#1ED760",
    "cover_tint": True,
    "volume": 0.7,
    "muted": False,
    "shuffle": False,
    "repeat": "off",
    "session": {},
    "window": {},
    "side_panel": True,
    "library_sort": "added",
    "library_view": "list",
}


class Settings(QObject):
    changed = Signal(str, object)

    def __init__(self, file=None):
        super().__init__()
        self._file = file or paths.SETTINGS_FILE
        self._values = dict(DEFAULTS, music_folder=default_music_folder())
        self._load()
        # sliders change a lot, so don't save every time
        self._timer = QTimer(self, singleShot=True, interval=400)
        self._timer.timeout.connect(self.save)

    def _load(self) -> None:
        try:
            stored = json.loads(self._file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            log.exception("Settings file could not be read, using defaults")
            return
        for key, value in stored.items():
            if key in DEFAULTS and isinstance(value, type(self._values[key])):
                self._values[key] = value

    def __getitem__(self, key):
        return self._values[key]

    def __setitem__(self, key, value) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        if self._values[key] == value:
            return
        self._values[key] = value
        self._timer.start()
        self.changed.emit(key, value)

    def save(self) -> None:
        self._timer.stop()
        spare = self._file.with_suffix(".tmp")
        try:
            spare.write_text(json.dumps(self._values, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(spare, self._file)
        except OSError:
            log.exception("Settings could not be saved")
