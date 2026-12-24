import ctypes
import hashlib
import logging
import logging.handlers
import os
import signal
import sys

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from . import APP_NAME, __version__
from .core import paths


def set_up_logging() -> None:
    handler = logging.handlers.RotatingFileHandler(paths.LOG_FILE, maxBytes=500_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    def crashed(kind, error, trace):
        logging.getLogger("crash").critical("Unhandled error", exc_info=(kind, error, trace))
        if sys.stderr:
            sys.__excepthook__(kind, error, trace)

    sys.excepthook = crashed


class SingleInstance(QObject):
    def __init__(self):
        super().__init__()
        self.name = f"{APP_NAME}-{hashlib.sha1(os.path.normcase(str(paths.DATA)).encode()).hexdigest()[:12]}"
        self.server: QLocalServer | None = None

    def already_running(self) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(self.name)
        if socket.waitForConnected(300):
            socket.write(b"show")
            socket.waitForBytesWritten(300)
            return True
        return False

    def listen(self, show) -> None:
        QLocalServer.removeServer(self.name)
        self.server = QLocalServer(self)
        self.server.newConnection.connect(lambda: (self.server.nextPendingConnection().close(), show()))
        self.server.listen(self.name)


def build(app: QApplication):
    from .core.importer import Importer
    from .core.library import Library
    from .core.player import Player
    from .core.settings import Settings
    from .ui import theme as t
    from .ui.hub import Hub
    from .ui.main_window import MainWindow

    app.setStyle("Fusion")
    t.load_fonts()
    app.setFont(t.font(14))
    settings = Settings()
    t.theme.set_accent(settings["accent"])
    library = Library()
    player = Player(library, settings)
    importer = Importer(library, settings)
    if settings["resume"]:
        player.restore(settings["session"])
    return MainWindow(Hub(library, settings, player, importer))


def run() -> int:
    paths.ensure_folders()
    set_up_logging()
    if sys.platform == "win32":
        # use our icon in the taskbar
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SpotiLink.Player")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    app.setAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings)

    instance = SingleInstance()
    if instance.already_running():
        return 0
    window = build(app)
    instance.listen(window.bring_back)
    window.show()
    signal.signal(signal.SIGINT, lambda *_: window.quit())  # Ctrl+C in a terminal
    QTimer.singleShot(1200, window.hub.importer.warm_up)
    QTimer.singleShot(1500, window.release.check)
    code = app.exec()
    window.hub.library.close()
    return code
