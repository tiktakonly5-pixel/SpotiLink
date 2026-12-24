import logging

from PySide6.QtCore import QEvent, QRect, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import QApplication, QMenu, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget

from ..core.links import OTHER, find_link, platform_for
from ..core.mediakeys import MediaKeys
from ..core.release import ReleaseCheck
from . import theme as t
from .dialogs.add import AddCard
from .dialogs.edit import EditTrackCard, PlaylistCard
from .downloads import DownloadsPopup
from .frame import FramelessWindow
from .hub import Hub, Question
from .kit import Clickable, Corners, Ease, Menu, Panel, is_typing
from .logo import app_icon
from .nowplaying import FullView, SidePanel
from .overlay import ModalLayer, QuestionCard, Toast
from .pages.home import HomePage
from .pages.settings import SettingsPage
from .pages.songs import SearchPage, SongsPage
from .playerbar import PlayerBar
from .sidebar import SLIM, WIDE, Sidebar
from .topbar import TopBar

log = logging.getLogger(__name__)


class PageFade(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._picture = QPixmap()
        self._left = Ease(self, 170, 0.0, step=self._step)
        self.hide()

    def start(self, picture: QPixmap) -> None:
        self._picture = picture
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self._left.jump(1.0)
        self._left.to(0.0)

    def _step(self) -> None:
        if self._left.now <= 0.01:
            self.hide()
            self._picture = QPixmap()
        self.update()

    def paintEvent(self, _) -> None:
        painter = QPainter(self)
        painter.setOpacity(self._left.now)
        painter.drawPixmap(0, 0, self._picture)


class MainWindow(FramelessWindow):
    def __init__(self, hub: Hub):
        super().__init__()
        self.hub = hub
        self.setWindowTitle("SpotiLink")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(960 + self.SHADOW * 2, 620 + self.SHADOW * 2)

        self.top = TopBar(hub, self, self.shell)
        self.release = ReleaseCheck(self)
        self.release.found.connect(self.top.show_update)
        self.side = Sidebar(hub, self.shell)
        self.center = Panel(self.shell)
        self.panel = SidePanel(hub, self.shell)
        self.bar = PlayerBar(hub, self.shell)

        inner = QVBoxLayout(self.center)
        inner.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        inner.addWidget(self.stack)
        self.pages = {
            "home": HomePage(hub),
            "library": SongsPage(hub, "library"),
            "liked": SongsPage(hub, "liked"),
            "playlist": SongsPage(hub, "playlist"),
            "search": SearchPage(hub),
            "settings": SettingsPage(hub),
        }
        for page in self.pages.values():
            self.stack.addWidget(page)
        self.fade = PageFade(self.center)
        self.corners = Corners(self.center)

        self.full = FullView(hub, self, self.shell)
        self.popup = DownloadsPopup(hub, self.top.downloads, self.shell)
        self.modal = ModalLayer(self, self.shell)
        self.toast = Toast(self.shell)
        self.toast.bottom = PlayerBar.HEIGHT

        self.history: list[tuple[str, int]] = [("home", 0)]
        self.place = 0
        self._panel_wanted = hub.settings["side_panel"]
        self._seen_link = ""
        self._batch = [0, 0]
        self._quitting = False
        self.tray: QSystemTrayIcon | None = None

        self._connect()
        self._add_shortcuts()
        self._restore_geometry()
        self._show_page("home", 0, animate=False)

    def _connect(self) -> None:
        hub, top, player, importer = self.hub, self.top, self.hub.player, self.hub.importer
        hub.goRequested.connect(self.go)
        hub.toastRequested.connect(self.toast.say)
        hub.linkRequested.connect(self.open_link)
        hub.trackEditRequested.connect(lambda ident: self.modal.open(EditTrackCard(hub, ident)))
        hub.playlistEditRequested.connect(lambda ident, ids: self.modal.open(PlaylistCard(hub, ident, ids)))
        hub.questionRequested.connect(lambda question: self.modal.open(QuestionCard(question)))

        top.box.linkEntered.connect(self.open_link)
        top.box.searched.connect(self._search)
        top.back.clicked.connect(lambda: self._travel(-1))
        top.forward.clicked.connect(lambda: self._travel(1))
        top.downloads.clicked.connect(self.popup.toggle)
        self.pages["home"].pasteRequested.connect(self._paste)

        self.bar.expandRequested.connect(self.full.present)
        self.bar.panelToggled.connect(self._toggle_panel)
        self.panel.expandRequested.connect(self.full.present)
        self.panel.closed.connect(self._toggle_panel)
        player.trackChanged.connect(self._track_changed)
        player.problem.connect(lambda text: hub.toast(text))
        importer.saved.connect(self._saved)
        importer.failed.connect(self._failed)
        importer.tasksChanged.connect(self._batch_check)
        hub.library.playlistsChanged.connect(self._drop_dead_pages)

        # rename files once the song stops
        self._tidy = QTimer(self, singleShot=True, interval=1500)
        self._tidy.timeout.connect(self._tidy_files)
        player.trackChanged.connect(self._tidy.start)
        hub.library.trackChanged.connect(self._tidy.start)

        self.keys = MediaKeys(self)
        self.keys.playPressed.connect(lambda: player.playing or player.play())
        self.keys.pausePressed.connect(player.pause)
        self.keys.nextPressed.connect(player.next)
        self.keys.previousPressed.connect(player.previous)
        player.trackChanged.connect(self.keys.show_track)
        player.playingChanged.connect(self.keys.show_playing)
        QGuiApplication.clipboard().dataChanged.connect(self._check_clipboard)

    def _add_shortcuts(self) -> None:
        player = self.hub.player
        for keys, action in (
            ("Space", self._space),
            ("Ctrl+Right", player.next),
            ("Ctrl+Left", player.previous),
            ("Ctrl+Up", lambda: player.set_volume(player.volume + 0.05)),
            ("Ctrl+Down", lambda: player.set_volume(player.volume - 0.05)),
            ("Ctrl+Return", lambda: self.full.dismiss() if self.full.is_open else self.full.present()),
            ("Ctrl+F", self._focus_box),
            ("Ctrl+L", self._focus_box),
            ("Ctrl+K", self._focus_box),
            ("Ctrl+V", self._paste),
            ("Ctrl+N", lambda: self.hub.edit_playlist()),
            ("Ctrl+,", lambda: self.go("settings")),
            ("Alt+Left", lambda: self._travel(-1)),
            ("Alt+Right", lambda: self._travel(1)),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(lambda action=action, keys=keys: action() if keys == "Space" or not self.modal.is_open else None)

    def focusNextPrevChild(self, forward: bool) -> bool:
        """Keep Tab inside open dialogs."""
        focused = QApplication.focusWidget() or self
        if not focused.isVisible():
            self.setFocus()
            return True
        scope = self.modal.card if self.modal.is_open else self.full if self.full.is_open else self
        widget = focused
        while True:
            widget = widget.nextInFocusChain() if forward else widget.previousInFocusChain()
            if widget is focused:
                return True
            if scope.isAncestorOf(widget) and widget.isVisible() and widget.isEnabled() and widget.focusPolicy() & Qt.FocusPolicy.TabFocus:
                widget.setFocus(Qt.FocusReason.TabFocusReason if forward else Qt.FocusReason.BacktabFocusReason)
                return True

    def _space(self) -> None:
        """Space = play/pause, unless Tab picked a button."""
        button = QApplication.focusWidget()
        if isinstance(button, Clickable):
            button.click()
        elif not self.modal.is_open:
            self.hub.player.toggle()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._arrange()

    def _update_shape(self) -> None:
        super()._update_shape()
        if hasattr(self, "toast"):
            self._arrange()

    def _arrange(self) -> None:
        width, height, gap = self.shell.width(), self.shell.height(), t.GAP
        self.top.setGeometry(0, 0, width, TopBar.HEIGHT)
        self.bar.setGeometry(0, height - PlayerBar.HEIGHT, width, PlayerBar.HEIGHT)
        top, tall = TopBar.HEIGHT, height - TopBar.HEIGHT - PlayerBar.HEIGHT

        # page first, the rest gets what's left
        roomy = width >= 1120
        panel = self._panel_wanted and self.hub.player.track is not None and roomy
        slim = width < 1240 if panel else width < 1000
        self.side.set_slim(slim)
        left = gap + (SLIM if slim else WIDE) + gap
        right = width - gap - (SidePanel.WIDTH + gap if panel else 0)
        self.side.setGeometry(gap, top, SLIM if slim else WIDE, tall)
        self.panel.setVisible(panel)
        self.panel.setGeometry(width - gap - SidePanel.WIDTH, top, SidePanel.WIDTH, tall)
        self.center.setGeometry(left, top, right - left, tall)
        self.bar.panel_button.set_on(panel)
        self.bar.panel_button.setVisible(roomy)

        whole = QRect(0, 0, width, height)
        self.modal.setGeometry(whole)
        self.full.fit()
        self.toast.follow_parent()
        if self.popup.is_open:
            self.popup._place()

    def shape_changed(self, flat: bool) -> None:
        self.top.show_maximized(self.isMaximized())

    def _toggle_panel(self) -> None:
        self._panel_wanted = not (self._panel_wanted and self.panel.isVisible())
        self.hub.settings["side_panel"] = self._panel_wanted
        self._arrange()

    def _restore_geometry(self) -> None:
        saved, edge = self.hub.settings["window"], self.SHADOW * 2
        screen = QGuiApplication.primaryScreen().availableGeometry()
        width, height = min(1440, round(screen.width() * 0.86)), min(900, round(screen.height() * 0.88))
        box = QRect(0, 0, width + edge, height + edge)
        box.moveCenter(screen.center())
        try:
            wanted = QRect(saved["x"], saved["y"], saved["w"], saved["h"])
            if any(s.availableGeometry().intersected(wanted).width() > 200 for s in QGuiApplication.screens()):
                box = wanted
        except KeyError:
            pass
        self.setGeometry(box)
        if saved.get("maximized"):
            self.setWindowState(Qt.WindowState.WindowMaximized)

    def go(self, page: str, ident: int = 0) -> None:
        if page == "recent":
            page = "home"
        if page == "search":
            return
        self._leave_search()
        if self.history[self.place] != (page, ident):
            self.history = [*self.history[: self.place + 1], (page, ident)][-60:]
            self.place = len(self.history) - 1
        self._show_page(page, ident)
        self.full.dismiss()

    def _travel(self, step: int) -> None:
        if self.stack.currentWidget() is self.pages["search"] and step < 0:
            self._leave_search()
            self._show_page(*self.history[self.place])
            return
        if 0 <= self.place + step < len(self.history):
            self._leave_search()
            self.place += step
            self._show_page(*self.history[self.place])

    def _show_page(self, name: str, ident: int, animate: bool = True) -> None:
        page = self.pages[name]
        same = self.stack.currentWidget() is page and name != "playlist"
        if animate and self.isVisible() and not same:
            self.fade.start(self.center.grab())
        if isinstance(page, SongsPage):
            page.open(ident)
        self.stack.setCurrentWidget(page)
        self.side.show_page(name, ident)
        self.top.home.set_icon("house")
        self.top.home.lit = t.INK
        self.top.home.idle = t.INK if name == "home" else t.SOFT
        self.top.set_history(self.place > 0 or name == "search", self.place < len(self.history) - 1)
        self.corners.raise_()

    def _drop_dead_pages(self) -> None:
        alive = self.hub.library.playlists
        current = self.history[self.place]
        kept = [entry for entry in self.history if entry[0] != "playlist" or entry[1] in alive]
        if len(kept) != len(self.history):
            self.history = kept or [("home", 0)]
            self.place = min(self.place, len(self.history) - 1)
            if current not in self.history:
                self._show_page(*self.history[self.place])
            self.top.set_history(self.place > 0, self.place < len(self.history) - 1)

    def _search(self, text: str) -> None:
        searching = self.stack.currentWidget() is self.pages["search"]
        if text:
            self.pages["search"].search(text)
            if not searching:
                self._show_page("search", 0)
        elif searching:
            self._show_page(*self.history[self.place])

    def _leave_search(self) -> None:
        if self.top.box.field.text():
            self.top.box.field.blockSignals(True)
            self.top.box.field.clear()
            self.top.box.field.blockSignals(False)
            self.top.box._changed("")

    def _focus_box(self) -> None:
        self.full.dismiss()
        self.top.box.take_focus()

    def open_link(self, url: str) -> None:
        if self.modal.is_open:
            return
        self._seen_link = url
        self.full.dismiss(slide=False)
        self.modal.open(AddCard(self.hub, url))
        QTimer.singleShot(0, self._leave_search)

    def _paste(self) -> None:
        link = find_link(QGuiApplication.clipboard().text())
        if link:
            self.open_link(link)
        else:
            self._focus_box()
            self.hub.toast("Copy a link first, then paste it here")

    def _check_clipboard(self) -> None:
        if not (self.hub.settings["watch_clipboard"] and self.isActiveWindow()) or self.modal.is_open or is_typing():
            return
        link = find_link(QGuiApplication.clipboard().text())
        if not link or link == self._seen_link:
            return
        self._seen_link = link
        platform = platform_for(link)
        if platform is OTHER or any(track.url == link for track in self.hub.library.tracks.values()):
            return
        self.hub.toast(f"You copied a {platform.name} link", "Save it", lambda: self.open_link(link))

    def _saved(self, task, track) -> None:
        if task.automatic:
            self._batch[0] += 1
            return
        self.hub.toast(f"Saved “{track.title}”", "Play", lambda: self.hub.play_track(track.id))

    def _failed(self, task) -> None:
        if task.automatic:
            self._batch[1] += 1
        elif task in self.hub.importer.tasks:
            self.hub.toast(f"“{task.title}” couldn't be saved", "Details", self.popup.present)

    def _batch_check(self) -> None:
        if not any(self._batch) or any(task.automatic for task in self.hub.importer.running()):
            return
        (saved, failed), self._batch = self._batch, [0, 0]
        if not failed:
            self.hub.toast(f"Saved {t.plural(saved, 'song')}")
        else:
            text = f"Saved {t.plural(saved, 'song')}, {failed} didn't work" if saved else f"{t.plural(failed, 'song')} couldn't be saved"
            self.hub.toast(text, "Details", self.popup.present)

    def _track_changed(self, track) -> None:
        self.setWindowTitle(f"{track.title} · {track.artist}" if track and track.artist else track.title if track else "SpotiLink")
        self._arrange()

    def _tidy_files(self) -> None:
        track = self.hub.player.track
        self.hub.library.refresh_files(track.path if track else "")

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            QTimer.singleShot(150, self._check_clipboard)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.BackButton:
            self._travel(-1)
        elif event.button() == Qt.MouseButton.ForwardButton:
            self._travel(1)
        else:
            self.setFocus()

    def bring_back(self) -> None:
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    def _make_tray(self) -> None:
        if self.tray:
            return
        player = self.hub.player
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip("SpotiLink")
        menu: QMenu = Menu()
        menu.add("Open SpotiLink", "maximize-2", self.bring_back)
        menu.addSeparator()
        menu.add("Play or pause", "play", player.toggle)
        menu.add("Next song", "skip-forward", player.next)
        menu.addSeparator()
        menu.add("Quit", "power", self.quit)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.bring_back() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()

    def quit(self) -> None:
        self._quitting = True
        self.close()

    def closeEvent(self, event) -> None:
        if self.hub.settings["close_to_tray"] and not self._quitting and QSystemTrayIcon.isSystemTrayAvailable():
            event.ignore()
            self._make_tray()
            self.hide()
            return
        running = self.hub.importer.running()
        if running and not self._quitting:
            event.ignore()
            self.bring_back()
            self.hub.ask(Question("Quit while saving?", f"{t.plural(len(running), 'song')} would not be finished.", "Quit anyway", self.quit, danger=True, decline="Keep going"))
            return
        self._remember()
        self.hide()
        self.hub.importer.shut_down()
        self.hub.player.release()
        self.hub.library.refresh_files()
        self.keys.shut_down()
        if self.tray:
            self.tray.hide()
        event.accept()
        QGuiApplication.quit()

    def _remember(self) -> None:
        settings, box = self.hub.settings, self.normalGeometry() if self.isMaximized() else self.geometry()
        if not self.flat or self.isMaximized():
            settings["window"] = {"x": box.x(), "y": box.y(), "w": box.width(), "h": box.height(), "maximized": self.isMaximized()}
        settings["session"] = self.hub.player.session()
        settings.save()
