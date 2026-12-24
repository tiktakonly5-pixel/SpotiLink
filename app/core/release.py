import json
import logging

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .. import APP_NAME, __version__
from .fresh import number

log = logging.getLogger(__name__)

REPO = "tiktakonly5-pixel/SpotiLink"
PAGE = f"https://github.com/{REPO}/releases/latest"


class ReleaseCheck(QObject):
    """Asks GitHub if there's a newer SpotiLink."""

    found = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._web = QNetworkAccessManager(self)
        self._web.finished.connect(self._answered)
        self._again = QTimer(self, interval=3 * 60 * 60 * 1000)
        self._again.timeout.connect(self.check)

    def check(self) -> None:
        self._again.start()
        request = QNetworkRequest(QUrl(f"https://api.github.com/repos/{REPO}/releases/latest"))
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, APP_NAME)
        request.setTransferTimeout(15000)
        self._web.get(request)

    def _answered(self, reply: QNetworkReply) -> None:
        reply.deleteLater()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            log.info("No release info: %s", reply.errorString())
            return
        try:
            newest = json.loads(bytes(reply.readAll()))["tag_name"].lstrip("v")
        except (ValueError, KeyError):
            return
        if number(newest) > number(__version__):
            self.found.emit(newest)
