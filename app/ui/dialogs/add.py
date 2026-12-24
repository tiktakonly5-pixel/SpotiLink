from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ...core.artwork import store
from ...core.importer import NEEDS_LOGIN, NEEDS_UPDATE, LinkTask
from ...core.links import OTHER
from .. import theme as t
from ..hub import Hub
from ..icons import brand, icon
from ..kit import Align, Clickable, Ease, Field, IconButton, Menu, Paragraph, PillButton, SmoothScroll, Text, add_button
from ..overlay import Card
from ..pages.base import Badge
from ..theme import theme
from .cover import CoverPicker


class SiteTag(QWidget):
    def __init__(self, task: LinkTask, parent=None):
        super().__init__(parent)
        self.task = task
        self.face = t.font(13, t.BOLD)
        self.setFixedHeight(30)
        self.refresh()

    def text(self) -> str:
        name = self.task.platform.name if self.task.platform is not OTHER else "Web"
        return f"{name}, {t.clock(self.task.duration)}" if self.task.duration else name

    def refresh(self) -> None:
        self.setFixedWidth(round(t.text_width(self.text(), self.face)) + 48)
        self.update()

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        t.fill_round(painter, self.rect(), 15, t.faded(t.INK, 0.08))
        t.draw_centered(painter, QPointF(20, 15), brand(self.task.platform, 16, ratio=self.devicePixelRatioF()))
        t.draw_text(painter, QRectF(35, 0, self.width() - 35, 30), self.text(), self.face, t.INK)


class PlaylistField(Clickable):
    def __init__(self, hub: Hub, parent=None):
        super().__init__(parent)
        self.hub = hub
        self.playlist_id = 0
        self.making = False
        self.setAccessibleName("Playlist")
        self.setFixedHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.clicked.connect(self._open)
        self.name = Field("New playlist", "What should it be called?", self)
        self.name.setTextMargins(12, 24, 44, 6)
        self.name.hide()
        self.back = IconButton("x", "Don't make a new playlist", 18, 32, self)
        self.back.clicked.connect(self._leave)
        self.back.hide()

    def result(self) -> int:
        if self.making:
            name = self.name.text().strip()
            return self.hub.library.create_playlist(name).id if name else 0
        return self.playlist_id

    def _open(self) -> None:
        menu = Menu(self)
        menu.setMinimumWidth(self.width())
        menu.add("No playlist", "" if self.playlist_id else "check", lambda: self._choose(0), theme.accent)
        for playlist in self.hub.library.playlists.values():
            menu.add(playlist.name, "check" if playlist.id == self.playlist_id else "list-music", lambda ident=playlist.id: self._choose(ident), theme.accent if playlist.id == self.playlist_id else t.SOFT)
        menu.addSeparator()
        menu.add("New playlist", "plus", self._make)
        menu.exec(self.mapToGlobal(QPoint(0, self.height() + 4)))
        menu.deleteLater()

    def _choose(self, ident: int) -> None:
        self.playlist_id = ident
        self.update()

    def _make(self) -> None:
        self.making = True
        self.name.show()
        self.name.setFocus()
        self.back.show()
        self.back.raise_()

    def _leave(self) -> None:
        self.making = False
        self.name.hide()
        self.back.hide()

    def resizeEvent(self, _) -> None:
        self.name.setGeometry(self.rect())
        self.back.move(self.width() - 42, 16)

    def paintEvent(self, _) -> None:
        if self.making:
            return
        painter = self.painter()
        t.fill_round(painter, self.rect(), 8, t.mix(t.FIELD, QColor("#2e2e2e"), self.hover.now), QColor("#343434"))
        t.draw_text(painter, QRectF(14, 9, self.width() - 60, 18), "Playlist", t.font(12, t.SEMI), QColor("#9a9a9a"))
        playlist = self.hub.library.playlists.get(self.playlist_id)
        t.draw_text(painter, QRectF(14, 28, self.width() - 60, 26), playlist.name if playlist else "None", t.font(15, t.SEMI), t.INK if playlist else t.SOFT)
        t.draw_centered(painter, QPointF(self.width() - 24, self.height() / 2), icon("chevron-down", 18, t.mix(t.SOFT, t.INK, self.hover.now), ratio=self.devicePixelRatioF()))
        self.draw_focus(painter)


class FetchLine(QWidget):
    def __init__(self, task: LinkTask, parent=None):
        super().__init__(parent)
        self.task = task
        self.share = Ease(self, 260)
        self.setFixedHeight(40)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.note = ""
        task.changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        self.share.to(1.0 if self.task.fetched else self.task.share if self.task.stage == "fetch" else 0.0)
        self.update()

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        task = self.task
        if self.note:
            t.draw_centered(painter, QPointF(9, 20), icon("info", 17, t.SOFT, 2.2, ratio=self.devicePixelRatioF()))
            t.draw_text(painter, QRectF(27, 0, self.width() - 27, 40), self.note, t.font(13, t.SEMI), t.SOFT)
        elif task.fetched:
            t.draw_centered(painter, QPointF(9, 20), icon("circle-check", 18, theme.accent, 2.3, ratio=self.devicePixelRatioF()))
            t.draw_text(painter, QRectF(27, 0, self.width() - 27, 40), "Sound is ready", t.font(13, t.SEMI), t.SOFT)
        else:
            text = "Looking it up" if task.state == "looking" else f"Getting the sound, {round(task.share * 100)}%"
            t.draw_text(painter, QRectF(0, 4, self.width(), 20), text, t.font(13, t.SEMI), t.SOFT)
            bar = QRectF(0, 30, min(self.width() - 20, 220), 4)
            t.fill_round(painter, bar, 2, QColor("#3a3a3a"))
            if self.share.now > 0.01:
                t.fill_round(painter, QRectF(bar.left(), bar.top(), max(bar.width() * self.share.now, 4), 4), 2, theme.accent)


class PickList(QWidget):
    changed = Signal()
    ROW = 50

    def __init__(self, items: list[dict], parent=None):
        super().__init__(parent)
        self.items = items
        self.picked = set(range(len(items)))
        self._row = -1
        self.setFixedHeight(len(items) * self.ROW)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def pick_all(self, on: bool) -> None:
        self.picked = set(range(len(self.items))) if on else set()
        self.changed.emit()
        self.update()

    def mouseMoveEvent(self, event) -> None:
        row = int(event.position().y() // self.ROW)
        if row != self._row:
            self._row = row
            self.update()

    def leaveEvent(self, _) -> None:
        self._row = -1
        self.update()

    def mousePressEvent(self, event) -> None:
        row = int(event.position().y() // self.ROW)
        if row < len(self.items):
            self.picked ^= {row}
            self.changed.emit()
            self.update()

    def paintEvent(self, event) -> None:
        painter = t.smooth(QPainter(self))
        for row in range(event.rect().top() // self.ROW, min(event.rect().bottom() // self.ROW + 1, len(self.items))):
            item, box, on = self.items[row], QRectF(0, row * self.ROW, self.width() - 14, self.ROW), row in self.picked
            if row == self._row:
                t.fill_round(painter, box, 6, t.faded(t.INK, 0.06))
            tick = QRectF(12, box.center().y() - 10, 20, 20)
            t.fill_round(painter, tick, 6, theme.accent if on else QColor("#2b2b2b"), None if on else QColor("#6a6a6a"))
            if on:
                t.draw_centered(painter, tick.center(), icon("check", 14, theme.on_accent, 3.2, ratio=self.devicePixelRatioF()))
            ink = t.INK if on else t.FAINT
            t.draw_text(painter, QRectF(46, box.top() + 6, box.width() - 120, 20), item["title"], t.font(14, t.SEMI), ink)
            t.draw_text(painter, QRectF(46, box.top() + 25, box.width() - 120, 18), item["artist"], t.font(12, t.MEDIUM), t.SOFT if on else t.FAINT)
            if item["duration"]:
                t.draw_text(painter, QRectF(box.right() - 70, box.top(), 58, self.ROW), t.clock(item["duration"]), t.font(13, t.MEDIUM), t.SOFT, Align.AlignRight | Align.AlignVCenter)


class AddCard(Card):
    WIDTH = 780

    def __init__(self, hub: Hub, url: str):
        super().__init__(self.WIDTH, (0, 0, 0, 0))  # margins are in the content, so buttons can grow
        self.hub, self.url = hub, url
        self._kept = False
        self._fresh = {"name": "", "artist": ""}
        self._content: QWidget | None = None
        self._begin()

    def _begin(self) -> None:
        self.task = self.hub.importer.open(self.url)
        self.task.peeked.connect(self._suggest)
        self.task.detailed.connect(self._ready)
        self.task.pictured.connect(self._pictured)
        self.task.collected.connect(self._show_list)
        self.task.changed.connect(self._changed)
        self._show_form()

    def _show(self, content: QWidget) -> None:
        old, self._content = self._content, content
        self.body.addWidget(content)
        if old:
            self.body.removeWidget(old)
            old.hide()
            old.deleteLater()

    def dismissed(self) -> None:
        if not self._kept:
            self.hub.importer.cancel(self.task)

    def _cancel(self) -> None:
        self.dismissed()
        self.finished.emit()

    def _head(self, title: str) -> QHBoxLayout:
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(Text(title, 24, t.HEAVY, spacing=-2))
        self.tag = SiteTag(self.task)
        head.addWidget(self.tag)
        head.addStretch()
        close = IconButton("x", "Close", 20, 36)
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(self._cancel)
        head.addWidget(close)
        return head

    def _show_form(self) -> None:
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(28, 24, 28, 24)
        column.setSpacing(0)
        column.addLayout(self._head("Save this sound"))
        column.addSpacing(20)

        middle = QHBoxLayout()
        middle.setSpacing(24)
        self.picker = CoverPicker(waiting=True)
        middle.addWidget(self.picker, 0, Align.AlignTop)
        fields = QVBoxLayout()
        fields.setSpacing(12)
        self.name = Field("Name", "Looking it up")
        self.artist = Field("Artist", "Who made it?")
        self.playlist = PlaylistField(self.hub)
        for field in (self.name, self.artist):
            field.returnPressed.connect(self._save)
            field.textChanged.connect(self._check)
        self.playlist.name.returnPressed.connect(self._save)
        fields.addWidget(self.name)
        fields.addWidget(self.artist)
        fields.addWidget(self.playlist)
        fields.addStretch()

        foot = QHBoxLayout()
        foot.setSpacing(18)
        self.line = FetchLine(self.task)
        foot.addWidget(self.line, 1)
        cancel = PillButton("Cancel", "quiet", height=46, size=15)
        cancel.clicked.connect(self._cancel)
        self.save = PillButton("Save", "accent", height=46, size=15)
        self.save.setMinimumWidth(112 + 2 * self.save.room)
        self.save.clicked.connect(self._save)
        add_button(foot, cancel)
        add_button(foot, self.save)
        fields.addLayout(foot)
        middle.addLayout(fields, 1)
        column.addLayout(middle)
        self._show(content)
        self._check()

    def first_focus(self) -> QWidget:
        return self.name if self.task.state != "failed" else self

    def _suggest(self) -> None:
        """Never overwrite what the user typed."""
        for key, field, value in (("name", self.name, self.task.title), ("artist", self.artist, self.task.artist)):
            if field.text() == self._fresh[key]:
                field.setText(value)
                field.setCursorPosition(0)
            self._fresh[key] = value
        if self.name.hasFocus() and self.name.text() == self.task.title:
            self.name.selectAll()

    def _ready(self) -> None:
        self._suggest()
        self.name.setPlaceholderText("What's it called?")
        self.tag.refresh()
        twin = self.hub.library.by_source(self.task.source)
        if twin:
            self.line.note = f"Already saved as “{twin.title}”"
        self._check()

    def _pictured(self) -> None:
        if not self.task.items:
            self.picker.set_original(self.task.picture)
        elif not self.task.picture.isNull():
            self.list_picker.set_original(self.task.picture)

    def _check(self) -> None:
        ready = self.task.state == "ready"
        self.save.setEnabled(ready and bool(self.name.text().strip()))

    def _changed(self) -> None:
        if self.task.state == "failed":
            self._show_problem()
        elif self.task.fetched and not self.task.items:
            self.picker.settle()

    def _save(self) -> None:
        if self.task.items or not self.save.isEnabled() or self._kept:
            return
        self._kept = True
        playlist = self.playlist.result()
        self.hub.importer.save(self.task, self.name.text().strip(), self.artist.text().strip(), self.picker.image(), playlist)
        self.finished.emit()

    def _show_list(self) -> None:
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(28, 24, 28, 24)
        column.setSpacing(0)
        column.addLayout(self._head("Save this playlist"))
        column.addSpacing(20)
        middle = QHBoxLayout()
        middle.setSpacing(24)
        self.list_picker = CoverPicker(waiting=True, original_tip="Picture from the playlist")
        middle.addWidget(self.list_picker, 0, Align.AlignTop)

        side = QVBoxLayout()
        side.setSpacing(10)
        self.list_name = Field("Playlist name", "What should it be called?")
        self.list_name.setText(self.task.title)
        self.list_name.textChanged.connect(self._count)
        side.addWidget(self.list_name)
        bar = QHBoxLayout()
        self.counter = Text("", 13, t.SEMI, t.SOFT)
        self.toggle = Text("", 13, t.BOLD, t.SOFT, link=True)
        self.toggle.clicked.connect(lambda: self.list.pick_all(len(self.list.picked) < len(self.task.items)))
        bar.addWidget(self.counter)
        bar.addStretch()
        bar.addWidget(self.toggle)
        side.addLayout(bar)
        scroll = SmoothScroll(back=QColor("#1b1b1b"))
        scroll.setFixedHeight(min(len(self.task.items) * PickList.ROW, 254))
        self.list = PickList(self.task.items)
        self.list.changed.connect(self._count)
        scroll.setWidget(self.list)
        side.addWidget(scroll)
        side.addStretch()
        foot = QHBoxLayout()
        foot.setSpacing(18)
        foot.addStretch()
        cancel = PillButton("Cancel", "quiet", height=46, size=15)
        cancel.clicked.connect(self._cancel)
        self.save_list = PillButton("Save", "accent", height=46, size=15)
        self.save_list.clicked.connect(self._save_list)
        add_button(foot, cancel)
        add_button(foot, self.save_list)
        side.addLayout(foot)
        middle.addLayout(side, 1)
        column.addLayout(middle)
        self._show(content)
        self._count()
        self.list_name.setFocus()

    def _count(self) -> None:
        picked, total = len(self.list.picked), len(self.task.items)
        self.counter.set_text(f"{picked} of {total} chosen")
        self.toggle.set_text("Choose none" if picked == total else "Choose all")
        self.save_list.set_content(f"Save {t.plural(picked, 'song')}" if picked else "Save")
        self.save_list.setEnabled(bool(picked) and bool(self.list_name.text().strip()))

    def _save_list(self) -> None:
        self._kept = True
        picture = self.list_picker.image()
        cover, color = ("", "") if picture.isNull() else store(picture)
        playlist = self.hub.library.create_playlist(self.list_name.text().strip(), cover=cover, color=color)
        chosen = [self.task.items[row] for row in sorted(self.list.picked)]
        self.hub.importer.save_many(chosen, playlist.id)
        self.finished.emit()
        self.hub.go("playlist", playlist.id)

    def _show_problem(self) -> None:
        title, text = self.task.explain()
        content = QWidget()
        column = QVBoxLayout(content)
        column.setContentsMargins(28, 50, 28, 38)
        column.setSpacing(0)
        column.addWidget(Badge("lock" if self.task.problem in ("locked", "private") else "wifi-off" if self.task.problem == "network" else "circle-alert", 80, t.DANGER if self.task.problem not in NEEDS_LOGIN else theme.accent), 0, Align.AlignHCenter)
        column.addSpacing(20)
        for words, size, color, weight in ((title, 24, t.INK, t.HEAVY), (text, 15, t.SOFT, t.MEDIUM)):
            block = Paragraph(words, size, color, weight, Align.AlignHCenter)
            block.setFixedWidth(400)
            column.addWidget(block, 0, Align.AlignHCenter)
            column.addSpacing(8)
        column.addSpacing(18)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addStretch()
        close = PillButton("Close", "outline", height=44)
        close.clicked.connect(self._cancel)
        add_button(row, close)
        if self.task.problem in NEEDS_LOGIN | NEEDS_UPDATE | {"folder"}:
            settings = PillButton("Open Settings", "outline", height=44)
            settings.clicked.connect(lambda: (self._cancel(), self.hub.go("settings")))
            add_button(row, settings)
        if self.task.problem not in ("locked", "unsupported", "nosound", "novideo"):
            again = PillButton("Try again", "accent", "refresh-cw", 44)
            again.clicked.connect(self._again)
            add_button(row, again)
        row.addStretch()
        column.addLayout(row)
        self.setFixedWidth(500)
        self._show(content)
        self.setFocus()

    def _again(self) -> None:
        self._fresh = {"name": "", "artist": ""}
        self.setFixedWidth(self.WIDTH)
        self._begin()
        self.name.setFocus()
