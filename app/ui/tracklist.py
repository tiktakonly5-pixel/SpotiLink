"""Song list. Only draws the rows you can see."""

import json
import math
import time
from datetime import datetime

from PySide6.QtCore import QMimeData, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QDrag, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QScrollArea, QSizePolicy, QWidget

from ..core.artwork import covers
from ..core.library import Track
from ..core.links import platform_by_key
from . import theme as t
from .actions import delete_tracks, track_menu
from .hub import Hub
from .icons import brand, icon
from .theme import theme

TRACKS_MIME = "application/x-spotilink-tracks"
Align = Qt.AlignmentFlag


def when(stamp: float) -> str:
    day = datetime.fromtimestamp(stamp).date()
    days = (datetime.now().date() - day).days
    if days <= 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if days < 7:
        return f"{days} days ago"
    if days < 31:
        weeks = days // 7
        return "Last week" if weeks == 1 else f"{weeks} weeks ago"
    return f"{day.day} {day:%b %Y}"


def draw_equalizer(painter: QPainter, center: QPointF, moving: bool, size: float = 14) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(theme.accent)
    now = time.monotonic()
    for number, (speed, phase) in enumerate(((5.1, 0.0), (7.3, 1.9), (6.2, 3.4), (8.4, 0.8))):
        share = 0.35 + 0.62 * abs(math.sin(now * speed / 1.6 + phase)) if moving else 0.22
        width = size / 4 - 1.2
        height = size * share
        x = center.x() - size / 2 + number * size / 4
        painter.drawRoundedRect(QRectF(x, center.y() + size / 2 - height, width, height), 0.8, 0.8)


def drag_picture(text: str, ratio: float) -> QPixmap:
    face = t.font(13, t.BOLD)
    width = min(round(t.text_width(text, face)) + 28, 280)
    pixmap = QPixmap(round(width * ratio), round(34 * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = t.smooth(QPainter(pixmap))
    t.fill_round(painter, QRectF(0, 0, width, 34), 8, theme.accent)
    t.draw_text(painter, QRectF(14, 0, width - 28, 34), text, face, theme.on_accent)
    painter.end()
    return pixmap


class TrackList(QWidget):
    ROW, HEAD = 58, 38

    sortRequested = Signal(str)

    def __init__(self, hub: Hub, parent=None, header: bool = True):
        super().__init__(parent)
        self.hub = hub
        self.tracks: list[Track] = []
        self.context = ("library", 0)
        self.playlist_id = 0
        self.header = header
        self.sort = ""
        self.chosen: set[int] = set()
        self._anchor = 0
        self._row = -1
        self._spot = ""
        self._glow: dict[int, float] = {}
        self._pressed: QPoint | None = None
        self._drop_at = -1

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._fade = QTimer(self, interval=16)
        self._fade.timeout.connect(self._step_glow)
        self._dance = QTimer(self, interval=50)
        self._dance.timeout.connect(self._update_current)

        hub.player.trackChanged.connect(lambda *_: self._playback_changed())
        hub.player.playingChanged.connect(lambda *_: self._playback_changed())
        hub.library.trackChanged.connect(self._track_changed)
        theme.changed.connect(self.update)

    def set_tracks(self, tracks: list[Track], context=("library", 0), playlist_id: int = 0) -> None:
        picked = {self.tracks[row].id for row in self.chosen if row < len(self.tracks)}
        self.tracks, self.context, self.playlist_id = tracks, tuple(context), playlist_id
        self.chosen = {row for row, track in enumerate(tracks) if track.id in picked}
        self._glow.clear()
        self._row = -1
        self.setAcceptDrops(bool(playlist_id))
        self.setFixedHeight((self.HEAD if self.header else 0) + len(tracks) * self.ROW)
        self._playback_changed()
        self.update()

    def _track_changed(self, track_id: int) -> None:
        for row, track in enumerate(self.tracks):
            if track.id == track_id:
                self.update(self._row_box(row))

    def _current_row(self) -> int:
        track = self.hub.player.track
        if not track:
            return -1
        return next((row for row, item in enumerate(self.tracks) if item.id == track.id), -1)

    def _playback_changed(self) -> None:
        moving = self.hub.player.playing and self._current_row() >= 0
        self._dance.start() if moving and self.isVisible() else self._dance.stop()
        self.update()

    def _update_current(self) -> None:
        row = self._current_row()
        if row >= 0:
            box = self._row_box(row)
            self.update(QRect(box.left(), box.top(), 56, box.height()))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._playback_changed()

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._dance.stop()

    def _top(self) -> int:
        return self.HEAD if self.header else 0

    def _row_box(self, row: int) -> QRect:
        return QRect(0, self._top() + row * self.ROW, self.width(), self.ROW)

    def _row_at(self, y: float) -> int:
        row = int((y - self._top()) // self.ROW)
        return row if y >= self._top() and row < len(self.tracks) else -1

    def _columns(self) -> dict[str, QRectF]:
        width = self.width()
        columns = {"number": (8, 44), "more": (width - 46, 36), "time": (width - 112, 60), "like": (width - 156, 36)}
        right = width - 168
        if width >= 900:
            columns["added"] = (right - 130, 126)
            right -= 142
        if width >= 640:
            columns["from"] = (right - 150, 146)
            right -= 162
        columns["title"] = (58, right - 58)
        return {name: QRectF(x, 0, w, self.ROW) for name, (x, w) in columns.items()}

    def _spot_at(self, x: float) -> str:
        return next((name for name in ("number", "like", "more") if self._columns()[name].left() <= x <= self._columns()[name].right()), "")

    def paintEvent(self, event) -> None:
        painter = t.smooth(QPainter(self))
        columns = self._columns()
        area = event.rect()
        if self.header and area.top() < self.HEAD:
            self._paint_header(painter, columns)
        first = max(0, (area.top() - self._top()) // self.ROW)
        last = min(len(self.tracks) - 1, (area.bottom() - self._top()) // self.ROW)
        current = self.hub.player.track
        ratio = self.devicePixelRatioF()
        for row in range(first, last + 1):
            self._paint_row(painter, row, columns, current is not None and current.id == self.tracks[row].id, ratio)
        if self._drop_at >= 0:
            y = self._top() + self._drop_at * self.ROW
            painter.setPen(QPen(theme.accent, 2))
            painter.drawLine(QPointF(8, y), QPointF(self.width() - 8, y))

    def _paint_header(self, painter: QPainter, columns: dict[str, QRectF]) -> None:
        face, tone = t.font(13, t.MEDIUM), t.SOFT
        line = QRectF(0, 0, 0, self.HEAD - 8)

        def label(name: str, text: str, align=Align.AlignLeft, shift: float = 0.0):
            box = QRectF(columns[name].left() + shift, 0, columns[name].width() - shift, line.height())
            marked = name == self.sort or (name == "title" and self.sort in ("title", "artist"))
            t.draw_text(painter, box, text, face, t.INK if marked else tone, align | Align.AlignVCenter)

        label("number", "#", Align.AlignHCenter)
        label("title", "Title")
        if "from" in columns:
            label("from", "From")
        if "added" in columns:
            label("added", "Added")
        clock_box = columns["time"]
        t.draw_centered(painter, QPointF(clock_box.right() - 20, line.height() / 2), icon("clock", 15, tone, ratio=self.devicePixelRatioF()))
        painter.setPen(QPen(t.faded(t.INK, 0.10), 1))
        painter.drawLine(QPointF(8, self.HEAD - 7.5), QPointF(self.width() - 8, self.HEAD - 7.5))

    def _paint_row(self, painter: QPainter, row: int, columns: dict[str, QRectF], current: bool, ratio: float) -> None:
        track, box = self.tracks[row], QRectF(self._row_box(row))
        middle = box.center().y()
        glow, chosen = self._glow.get(row, 0.0), row in self.chosen
        if chosen or glow > 0:
            t.fill_round(painter, box, 6, t.faded(t.INK, 0.15 + 0.05 * glow if chosen else 0.075 * glow))

        hovered = row == self._row
        number = columns["number"]
        center = QPointF(number.center().x(), middle)
        playing = current and self.hub.player.playing
        if hovered:
            tone = t.INK if self._spot == "number" else t.SOFT
            t.draw_centered(painter, center, icon("pause" if playing else "play", 17, tone, 2, True, ratio))
        elif current:
            draw_equalizer(painter, center, playing)
        else:
            t.draw_text(painter, QRectF(number.left(), box.top(), number.width(), self.ROW), str(row + 1), t.font(14, t.MEDIUM), t.SOFT, Align.AlignCenter)

        title = columns["title"]
        painter.drawPixmap(QPointF(title.left(), middle - 21), covers.pixmap(track.cover, 42, 5, ratio))
        text_left, text_width = title.left() + 56, title.width() - 68
        t.draw_text(painter, QRectF(text_left, middle - 20, text_width, 21), track.title, t.font(15, t.SEMI), theme.accent if current else t.INK)
        t.draw_text(painter, QRectF(text_left, middle + 1, text_width, 19), track.artist or "Unknown artist", t.font(13, t.MEDIUM), t.INK if hovered or chosen else t.SOFT)

        if "from" in columns:
            place, platform = columns["from"], platform_by_key(track.platform)
            t.draw_centered(painter, QPointF(place.left() + 8, middle), brand(platform, 15, platform.color if hovered else t.SOFT, ratio))
            t.draw_text(painter, QRectF(place.left() + 25, box.top(), place.width() - 25, self.ROW), platform.name, t.font(13, t.MEDIUM), t.SOFT)
        if "added" in columns:
            place = columns["added"]
            t.draw_text(painter, QRectF(place.left(), box.top(), place.width(), self.ROW), when(track.added), t.font(13, t.MEDIUM), t.SOFT)

        like = QPointF(columns["like"].center().x(), middle)
        if track.liked:
            t.draw_centered(painter, like, icon("heart", 17, theme.accent, 2, True, ratio))
        elif hovered:
            t.draw_centered(painter, like, icon("heart", 17, t.INK if self._spot == "like" else t.SOFT, 2, False, ratio))
        place = columns["time"]
        t.draw_text(painter, QRectF(place.left(), box.top(), place.width() - 12, self.ROW), t.clock(track.duration), t.font(13, t.MEDIUM), t.SOFT, Align.AlignRight | Align.AlignVCenter)
        if hovered or chosen and len(self.chosen) == 1:
            t.draw_centered(painter, QPointF(columns["more"].center().x(), middle), icon("ellipsis", 19, t.INK if self._spot == "more" and hovered else t.SOFT, ratio=ratio))

    def _step_glow(self) -> None:
        busy = False
        for row in {*self._glow, self._row} - {-1}:
            target = 1.0 if row == self._row else 0.0
            value = self._glow.get(row, 0.0)
            value += (target - value) * 0.34
            if abs(target - value) < 0.02:
                value = target
            else:
                busy = True
            if value:
                self._glow[row] = value
            else:
                self._glow.pop(row, None)
            self.update(self._row_box(row))
        if not busy:
            self._fade.stop()

    def mouseMoveEvent(self, event) -> None:
        point = event.position()
        if self._pressed and event.buttons() & Qt.MouseButton.LeftButton:
            if (point.toPoint() - self._pressed).manhattanLength() > QApplication.startDragDistance():
                self._start_drag()
            return
        row, spot = self._row_at(point.y()), self._spot_at(point.x())
        if (row, spot) != (self._row, self._spot):
            old, self._row, self._spot = self._row, row, spot
            for changed in {old, row} - {-1}:
                self.update(self._row_box(changed))
            self._fade.start()
            self.setCursor(Qt.CursorShape.PointingHandCursor if row >= 0 and spot else Qt.CursorShape.ArrowCursor)

    def leaveEvent(self, _) -> None:
        old, self._row, self._spot = self._row, -1, ""
        if old >= 0:
            self.update(self._row_box(old))
        self._fade.start()

    def mousePressEvent(self, event) -> None:
        row, spot = self._row_at(event.position().y()), self._spot_at(event.position().x())
        if row < 0:
            if self.header and event.position().y() < self.HEAD:
                self._press_header(event.position().x())
            self._choose(set())
            return
        if event.button() == Qt.MouseButton.RightButton:
            if row not in self.chosen:
                self._choose({row}, row)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if spot == "number":
            self.play_row(row)
        elif spot == "like":
            track = self.tracks[row]
            self.hub.library.set_liked([track.id], not track.liked)
        elif spot == "more":
            if row not in self.chosen:
                self._choose({row}, row)
            self._open_menu(self.mapToGlobal(QPoint(self.width() - 230, self._row_box(row).bottom() - 6)))
        else:
            self._pressed = event.position().toPoint()
            keys = event.modifiers()
            if keys & Qt.KeyboardModifier.ShiftModifier:
                low, high = sorted((self._anchor, row))
                self._choose(set(range(low, high + 1)))
            elif keys & Qt.KeyboardModifier.ControlModifier:
                self._choose(self.chosen ^ {row}, row)
            elif row not in self.chosen:
                self._choose({row}, row)

    def mouseReleaseEvent(self, event) -> None:
        if self._pressed and event.button() == Qt.MouseButton.LeftButton and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            row = self._row_at(event.position().y())
            if row >= 0 and len(self.chosen) > 1:
                self._choose({row}, row)
        self._pressed = None

    def mouseDoubleClickEvent(self, event) -> None:
        row = self._row_at(event.position().y())
        if row >= 0 and event.button() == Qt.MouseButton.LeftButton and not self._spot_at(event.position().x()):
            self._pressed = None
            self._start(row)

    def contextMenuEvent(self, event) -> None:
        if self.chosen and self._row_at(event.pos().y()) >= 0:
            self._open_menu(event.globalPos())

    def _press_header(self, x: float) -> None:
        columns = self._columns()
        for name, key in (("title", "title"), ("added", "added"), ("time", "duration")):
            if name in columns and columns[name].left() <= x <= columns[name].right():
                self.sortRequested.emit(key)

    def _choose(self, rows: set[int], anchor: int | None = None) -> None:
        self.chosen = rows
        if anchor is not None:
            self._anchor = anchor
        self.update()

    def _chosen_ids(self) -> list[int]:
        return [self.tracks[row].id for row in sorted(self.chosen) if row < len(self.tracks)]

    def _open_menu(self, position: QPoint) -> None:
        ids = self._chosen_ids()
        if ids:
            menu = track_menu(self.hub, self, ids, self.playlist_id)
            menu.exec(position)
            menu.deleteLater()

    def play_row(self, row: int) -> None:
        current = self.hub.player.track
        if current and current.id == self.tracks[row].id:
            self.hub.player.toggle()
        else:
            self._start(row)

    def _start(self, row: int) -> None:
        self.hub.player.play_tracks([track.id for track in self.tracks], start=self.tracks[row].id, context=self.context)

    def keyPressEvent(self, event) -> None:
        key, last = event.key(), len(self.tracks) - 1
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and last >= 0 and event.modifiers() != Qt.KeyboardModifier.ControlModifier:
            step = 1 if key == Qt.Key.Key_Down else -1
            row = min(max(self._anchor + step, 0), last) if self.chosen else 0
            self._choose({row}, row)
            self._reveal(row)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.chosen:
            self._start(min(self.chosen))
        elif key == Qt.Key.Key_Delete and self.chosen:
            if self.playlist_id:
                self.hub.library.remove_from_playlist(self.playlist_id, self._chosen_ids())
            else:
                delete_tracks(self.hub, self._chosen_ids())
        elif key == Qt.Key.Key_A and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._choose(set(range(last + 1)))
        elif key == Qt.Key.Key_Escape and self.chosen:
            self._choose(set())
        else:
            super().keyPressEvent(event)

    def _reveal(self, row: int) -> None:
        parent = self.parentWidget()
        while parent and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent:
            point = self.mapTo(parent.widget(), self._row_box(row).center())
            parent.ensureVisible(point.x(), point.y(), 0, self.ROW * 2)

    def _start_drag(self) -> None:
        self._pressed = None
        ids = self._chosen_ids()
        if not ids:
            return
        data = QMimeData()
        data.setData(TRACKS_MIME, json.dumps(ids).encode())
        drag = QDrag(self)
        drag.setMimeData(data)
        name = self.hub.library.get(ids[0]).title if len(ids) == 1 else t.plural(len(ids), "song")
        drag.setPixmap(drag_picture(name, self.devicePixelRatioF()))
        drag.setHotSpot(QPoint(-12, -8))
        drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, Qt.DropAction.CopyAction)

    def dragEnterEvent(self, event) -> None:
        if self.playlist_id and event.source() is self and event.mimeData().hasFormat(TRACKS_MIME):
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        self._drop_at = min(max(round((event.position().y() - self._top()) / self.ROW), 0), len(self.tracks))
        event.acceptProposedAction()
        self.update()

    def dragLeaveEvent(self, _) -> None:
        self._drop_at = -1
        self.update()

    def dropEvent(self, event) -> None:
        place, self._drop_at = self._drop_at, -1
        moving = json.loads(bytes(event.mimeData().data(TRACKS_MIME)))
        order = [track.id for track in self.tracks]
        before = [i for i in order[:place] if i not in moving]
        after = [i for i in order[place:] if i not in moving]
        event.acceptProposedAction()
        self.hub.library.set_playlist_tracks(self.playlist_id, before + moving + after)
