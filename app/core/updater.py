import importlib.metadata
import logging

from PySide6.QtCore import QObject, QProcess, Signal

from . import fresh, paths

log = logging.getLogger(__name__)

PACKAGES = ("yt-dlp[default,curl-cffi]", "deno")


def downloader_version() -> str:
    if paths.EXE:
        return fresh.version()
    importlib.invalidate_caches()
    try:
        return importlib.metadata.version("yt-dlp")
    except importlib.metadata.PackageNotFoundError:
        return "missing"


class Updater(QObject):
    finished = Signal(bool, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._process: QProcess | None = None
        self._before = ""

    @property
    def running(self) -> bool:
        return self._process is not None

    def start(self) -> None:
        if self.running:
            return
        self._before = downloader_version()
        if paths.EXE:
            command = paths.helper("", "--update")
        else:
            command = paths.helper("pip", "install", "--upgrade", "--disable-pip-version-check", *PACKAGES)
        self._process = QProcess(self)
        self._process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._process.setWorkingDirectory(str(paths.ROOT))
        self._process.finished.connect(self._done)
        self._process.start(*command)

    def _done(self, code: int, _status) -> None:
        output = bytes(self._process.readAll()).decode("utf-8", "replace")
        self._process.deleteLater()
        self._process = None
        if code:
            log.error("Updating the downloader failed:\n%s", output[-3000:])
            self.finished.emit(False, "The update didn't go through. Check your internet and try again.")
            return
        version = downloader_version()
        self.finished.emit(True, "The downloader is already up to date" if version == self._before else f"Downloader updated to {version}")
