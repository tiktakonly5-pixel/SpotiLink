from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QPainter, QPalette, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

from ..core.links import OTHER, find_link, platform_for
from ..core.release import PAGE
from . import theme as t
from .hub import Hub
from .icons import brand, icon
from .kit import Clickable, Ease, IconButton, PillButton, text_menu
from .logo import Logo
from .theme import theme


class LinkBox(QWidget):
    linkEntered = Signal(str)
    searched = Signal(str)

    HEIGHT = 48

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self.HEIGHT)
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.link: str | None = None
        self._last = ""
        self._hover = Ease(self, 140)
        self._focus = Ease(self, 140)
        self._pop = Ease(self, 260, 1.0, curve=QEasingCurve.Type.OutBack)

        self.field = QLineEdit(self)
        self.field.setFrame(False)
        self.field.setFont(t.font(15, t.MEDIUM))
        self.field.setPlaceholderText("Paste a link here, or search your songs")
        self.field.setAccessibleName("Paste a link or search")
        self.field.installEventFilter(self)
        colors = self.field.palette()
        colors.setColor(QPalette.ColorRole.Base, Qt.GlobalColor.transparent)
        colors.setColor(QPalette.ColorRole.Text, t.INK)
        colors.setColor(QPalette.ColorRole.PlaceholderText, QColor("#9b9b9b"))
        self.field.setPalette(colors)
        self.field.textChanged.connect(self._changed)
        self.field.returnPressed.connect(self._entered)
        self.field.contextMenuEvent = lambda event: text_menu(self.field).exec(event.globalPos())

        self.paste = PasteChip(self)
        self.paste.clicked.connect(self.paste_clipboard)
        self.clear = IconButton("x", "Clear", 18, 32, self)
        self.clear.clicked.connect(self.reset)
        self.add = PillButton("Add", "accent", "plus", 34, self)
        self.add.clicked.connect(self._entered)
        self._show_buttons()
        theme.changed.connect(self._use_accent)
        self._use_accent()

    def _use_accent(self) -> None:
        colors = self.field.palette()
        colors.setColor(QPalette.ColorRole.Highlight, theme.accent)
        colors.setColor(QPalette.ColorRole.HighlightedText, theme.on_accent)
        self.field.setPalette(colors)
        self.update()

    def paste_clipboard(self) -> None:
        text = QGuiApplication.clipboard().text().strip()
        self.field.setFocus()
        if text:
            self.field.setText(text)
            self.field.selectAll()

    def reset(self) -> None:
        self.field.clear()
        self.field.setFocus()

    def take_focus(self) -> None:
        self.field.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.field.selectAll()

    def _changed(self, text: str) -> None:
        grown = len(text) - len(self._last)
        self._last = text
        link = find_link(text)
        if platform_for(link or "") is not platform_for(self.link or "") or bool(link) != bool(self.link):
            self._pop.jump(0.4)
            self._pop.to(1.0)
        self.link = link
        self._show_buttons()
        self.searched.emit("" if link else text.strip())
        # whole link at once = pasted
        if link and grown > 8:
            self.linkEntered.emit(link)

    def _entered(self) -> None:
        if self.link:
            self.linkEntered.emit(self.link)

    def _show_buttons(self) -> None:
        text = bool(self.field.text())
        self.paste.setVisible(not text)
        self.clear.setVisible(text)
        self.add.setVisible(bool(self.link))
        self._arrange()

    def _arrange(self) -> None:
        right = self.width() - 7
        if not self.add.isHidden():
            self.add.resize(self.add.sizeHint())
            right -= self.add.width() - 2 * self.add.room
            self.add.put(right, 7)
            right -= 2
        if not self.clear.isHidden():
            right -= 34
            self.clear.move(right, 8)
        if not self.paste.isHidden():
            right -= self.paste.width() + 1
            self.paste.move(right, 8)
        self.field.setGeometry(50, 4, max(right - 58, 40), self.HEIGHT - 8)

    def resizeEvent(self, _) -> None:
        self._arrange()

    def eventFilter(self, _, event) -> bool:
        if event.type() == event.Type.FocusIn:
            self._focus.to(1)
        elif event.type() == event.Type.FocusOut:
            self._focus.to(0)
        elif event.type() == event.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.field.clear() if self.field.text() else self.field.clearFocus()
            return True
        return False

    def enterEvent(self, _) -> None:
        self._hover.to(1)

    def leaveEvent(self, _) -> None:
        self._hover.to(0)

    def mousePressEvent(self, _) -> None:
        self.field.setFocus()

    def dragEnterEvent(self, event) -> None:
        data = event.mimeData()
        if data.hasUrls() or find_link(data.text()):
            event.acceptProposedAction()
            self._focus.to(1)

    def dragLeaveEvent(self, _) -> None:
        self._focus.to(1 if self.field.hasFocus() else 0)

    def dropEvent(self, event) -> None:
        data = event.mimeData()
        link = find_link(data.urls()[0].toString() if data.hasUrls() else data.text())
        event.acceptProposedAction()
        self._focus.to(0)
        if link:
            self.field.clear()
            self.field.setText(link)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        box, radius = QRectF(self.rect()), self.HEIGHT / 2
        t.fill_round(painter, box, radius, t.mix(QColor("#1f1f1f"), QColor("#2a2a2a"), max(self._hover.now, self._focus.now * 0.5)))
        edge = t.faded(t.INK, 0.16 * self._hover.now * (1 - self._focus.now))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(edge, 1))
        painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), radius - 0.5, radius - 0.5)
        if self._focus.now > 0:
            painter.setPen(QPen(t.faded(theme.accent if self.link else t.INK, self._focus.now), 2))
            painter.drawRoundedRect(box.adjusted(1, 1, -1, -1), radius - 1, radius - 1)

        ratio = self.devicePixelRatioF()
        center = QPointF(28, self.HEIGHT / 2)
        painter.translate(center)
        painter.scale(self._pop.now, self._pop.now)
        if self.link:
            platform = platform_for(self.link)
            glyph = brand(platform, 22, None if platform is not OTHER else t.INK, ratio)
        else:
            searching = bool(self.field.text())
            tone = t.mix(t.SOFT, t.INK, max(self._hover.now, self._focus.now))
            glyph = icon("search" if searching else "link", 22, tone, ratio=ratio)
        t.draw_centered(painter, QPointF(0, 0), glyph)


class PasteChip(Clickable):
    def __init__(self, parent=None):
        super().__init__(parent, "Paste from clipboard")
        self.face = t.font(13, t.BOLD)
        self.focus_radius = 16
        self.setFixedSize(round(t.text_width("Paste", self.face)) + 46, 32)

    def paintEvent(self, _) -> None:
        painter = self.painter()
        t.fill_round(painter, self.rect(), 16, t.mix(QColor("#333333"), QColor("#454545"), self.hover.now))
        t.draw_centered(painter, QPointF(20, 16), icon("clipboard-paste", 16, t.INK, ratio=self.devicePixelRatioF()))
        t.draw_text(painter, QRectF(33, 0, self.width() - 33, 32), "Paste", self.face, t.INK)
        self.draw_focus(painter)


class DownloadsButton(IconButton):
    def __init__(self, hub: Hub, parent=None):
        super().__init__("download", "Downloads", 20, 40, parent)
        self.hub = hub
        self.share = Ease(self, 300)
        self.failed = False
        hub.importer.tasksChanged.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        tasks = self.hub.importer.tasks
        running = self.hub.importer.running()
        self.setVisible(bool(tasks))
        self.failed = any(task.state == "failed" for task in tasks) and not running
        self.share.to(sum(task.progress for task in running) / len(running) if running else 0.0)
        self.set_tip(f"Saving {t.plural(len(running), 'song')}" if running else "Downloads")
        self.update()

    def paintEvent(self, _) -> None:
        painter = self.painter()
        running = self.hub.importer.running()
        box = QRectF(self.rect())
        tone = t.INK if running else t.mix(self.idle, self.lit, self.hover.now)
        t.draw_centered(painter, box.center(), icon("download", 18 if running else 20, tone, ratio=self.devicePixelRatioF()))
        if running:
            ring = box.adjusted(4, 4, -4, -4)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#3a3a3a"), 2.6))
            painter.drawEllipse(ring)
            painter.setPen(QPen(theme.accent, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(ring, 90 * 16, -round(max(self.share.now, 0.04) * 360 * 16))
        elif self.failed:
            painter.setPen(QPen(t.SHELL, 2))
            painter.setBrush(t.DANGER)
            painter.drawEllipse(QPointF(box.right() - 10, box.top() + 11), 5, 5)
        self.draw_focus(painter)


class WindowButton(Clickable):
    SIDE = 48
    room = 8  # so the screen edge works too

    def __init__(self, name: str, tip: str, parent=None, hot: str = "#2a2a2a", pressed: str = "#3d3d3d"):
        super().__init__(parent, tip)
        self.name, self.hot, self.pressed_color = name, QColor(hot), QColor(pressed)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def set_icon(self, name: str, tip: str) -> None:
        self.name = name
        self.set_tip(tip)
        self.update()

    def seen(self) -> QRectF:
        return QRectF(0, self.room, self.SIDE, self.SIDE)

    def paintEvent(self, _) -> None:
        painter, box = self.painter(), self.seen()
        if self.hover.now:
            t.fill_round(painter, box, 10, t.faded(t.mix(self.hot, self.pressed_color, self.press.now), self.hover.now))
        t.draw_centered(painter, box.center(), icon(self.name, 24, t.INK, 1.5, ratio=self.devicePixelRatioF()))


class TopBar(QWidget):
    HEIGHT = 64

    def __init__(self, hub: Hub, window, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self.HEIGHT)
        self.setProperty("dragsWindow", True)
        self.logo = Logo(self)
        self.back = IconButton("chevron-left", "Back", 22, 34, self)
        self.forward = IconButton("chevron-right", "Forward", 22, 34, self)
        self.home = IconButton("house", "Home", 22, 48, self, back=QColor("#1f1f1f"))
        self.box = LinkBox(self)
        self.downloads = DownloadsButton(hub, self)
        self.update_button = PillButton("Update", "update", height=32, parent=self)
        self.update_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(PAGE)))
        self.update_button.hide()
        self.minimize = WindowButton("window-minimize", "Minimize", self)
        self.maximize = WindowButton("window-maximize", "Maximize", self)
        self.close_button = WindowButton("window-close", "Close", self, hot="#e81123", pressed="#a80d1a")
        self.minimize.clicked.connect(window.showMinimized)
        self.maximize.clicked.connect(window.toggle_maximized)
        self.close_button.clicked.connect(window.close)
        self.home.clicked.connect(lambda: hub.go("home"))
        hub.importer.tasksChanged.connect(self._arrange)

    def set_history(self, back: bool, forward: bool) -> None:
        self.back.setEnabled(back)
        self.forward.setEnabled(forward)

    def show_update(self, version: str) -> None:
        self.update_button.set_tip(f"Get SpotiLink {version}")
        self.update_button.show()
        self._arrange()

    def show_maximized(self, maximized: bool) -> None:
        self.maximize.set_icon("window-restore" if maximized else "window-maximize", "Restore" if maximized else "Maximize")

    def resizeEvent(self, _) -> None:
        self._arrange()

    def _arrange(self) -> None:
        middle = self.HEIGHT // 2
        self.logo.move(20, middle - 20)
        self.back.move(self.logo.geometry().right() + 18, middle - 17)
        self.forward.move(self.back.geometry().right() + 4, middle - 17)

        edge, x = self.width(), self.width() - t.GAP
        for button in (self.close_button, self.maximize, self.minimize):
            x -= button.SIDE
            button.setGeometry(x, 0, edge - x, self.HEIGHT)  # close goes up to the edge
            edge = x
        x -= 12
        if not self.update_button.isHidden():
            self.update_button.resize(self.update_button.sizeHint())
            x -= self.update_button.width() - 2 * self.update_button.room
            self.update_button.put(x, middle - 16)
            x -= 12
        self.downloads.move(x - 40, middle - 20)
        right_edge = x - 52

        left_edge = self.forward.geometry().right() + 20
        width = min(560, max(right_edge - left_edge - 56, 240))
        left = min(max((self.width() - width - 56) // 2, left_edge), right_edge - width - 56)
        self.home.put(left, middle - 24)
        self.box.setGeometry(left + 56, middle - 24, width, 48)
