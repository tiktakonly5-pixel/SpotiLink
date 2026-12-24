from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QHBoxLayout, QVBoxLayout, QWidget

from ..core.artwork import covers, round_off
from ..core.importer import LinkTask
from . import theme as t
from .hub import Hub
from .icons import brand
from .kit import Ease, IconButton, SmoothScroll, Text, clear_layout
from .theme import theme


class TaskRow(QWidget):
    def __init__(self, hub: Hub, task: LinkTask, parent=None):
        super().__init__(parent)
        self.hub, self.task = hub, task
        self.share = Ease(self, 260, task.progress)
        self.setFixedHeight(66)
        self.first = IconButton("refresh-cw", "Try again", 17, 32, self)
        self.second = IconButton("x", "Cancel", 18, 32, self)
        self.first.clicked.connect(self._first)
        self.second.clicked.connect(self._second)
        task.changed.connect(self.refresh)
        self.refresh()

    def _first(self) -> None:
        if self.task.state == "failed":
            self.hub.importer.retry(self.task)
        elif self.task.state == "done":
            self.hub.play_track(self.task.track_id)

    def _second(self) -> None:
        if self.task.active:
            self.hub.importer.cancel(self.task)
        else:
            self.hub.importer.dismiss(self.task)

    def refresh(self) -> None:
        state = self.task.state
        self.first.setVisible(state in ("failed", "done"))
        if state == "done":
            self.first.set_icon("play", True)
            self.first.set_tip("Play")
        elif state == "failed":
            self.first.set_icon("refresh-cw", False)
            self.first.set_tip("Try again")
        self.second.set_tip("Cancel" if self.task.active else "Remove from this list")
        self.share.to(self.task.progress)
        self.setToolTip(self.task.explain()[1] if state == "failed" else "")
        self.update()

    def status(self) -> tuple[str, QColor]:
        task = self.task
        if task.state == "failed":
            return task.explain()[0], t.DANGER
        if task.state == "done":
            return f"Saved, {task.artist}" if task.artist else "Saved", t.SOFT
        if task.state == "waiting":
            return "Waiting", t.SOFT
        if task.state == "looking":
            return "Looking it up", t.SOFT
        if task.stage == "convert" or task.fetched:
            return "Finishing", t.SOFT
        return f"Getting the sound, {round(task.share * 100)}%", t.SOFT

    def resizeEvent(self, _) -> None:
        self.second.move(self.width() - 38, 17)
        self.first.move(self.width() - 72, 17)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        ratio, task = self.devicePixelRatioF(), self.task
        if task.cover:
            painter.drawPixmap(QPointF(8, 10), covers.pixmap(task.cover, 46, 6, ratio))
        elif not task.picture.isNull():
            painter.drawPixmap(QPointF(8, 10), round_off(task.picture, 46, 6, ratio))
        else:
            t.fill_round(painter, QRectF(8, 10, 46, 46), 6, t.FIELD)
            t.draw_centered(painter, QPointF(31, 33), brand(task.platform, 20, t.SOFT, ratio))
        room = self.width() - 66 - (80 if not self.first.isHidden() else 46)
        busy = task.active and task.state != "waiting"
        words, color = self.status()
        t.draw_text(painter, QRectF(66, 9 if busy else 13, room, 20), task.title or task.url, t.font(14, t.SEMI), t.INK)
        t.draw_text(painter, QRectF(66, 28 if busy else 33, room, 19), words, t.font(12, t.MEDIUM), color)
        if busy:
            t.fill_round(painter, QRectF(66, 52, room, 4), 2, QColor("#454545"))
            t.fill_round(painter, QRectF(66, 52, max(room * self.share.now, 4), 4), 2, theme.accent)


class DownloadsPopup(QWidget):
    WIDTH, SHADOW = 380, 22

    def __init__(self, hub: Hub, button: QWidget, parent: QWidget):
        super().__init__(parent)
        self.hub, self.button = hub, button
        self._shown = Ease(self, 170, step=self._step, curve=QEasingCurve.Type.OutCubic)
        self._open = False
        edge = self.SHADOW
        column = QVBoxLayout(self)
        column.setContentsMargins(edge + 10, edge + 12, edge + 10, edge + 10)
        column.setSpacing(6)
        head = QHBoxLayout()
        head.setContentsMargins(8, 0, 8, 0)
        head.addWidget(Text("Downloads", 16, t.HEAVY))
        head.addStretch()
        self.clear = Text("Clear", 13, t.BOLD, t.SOFT, link=True)
        self.clear.clicked.connect(hub.importer.clear_finished)
        head.addWidget(self.clear)
        column.addLayout(head)
        self.scroll = SmoothScroll(back=t.FLOATING)
        holder = QWidget()
        self.rows = QVBoxLayout(holder)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(0)
        self.scroll.setWidget(holder)
        column.addWidget(self.scroll)
        self._shown_tasks: list[LinkTask] = []
        hub.importer.tasksChanged.connect(self._fill)
        self.hide()

    @property
    def is_open(self) -> bool:
        return self._open

    def toggle(self) -> None:
        self.dismiss() if self._open else self.present()

    def present(self) -> None:
        self._open = True
        self._shown_tasks = []
        self._fill()
        self.show()
        self.raise_()
        self._shown.to(1)
        QApplication.instance().installEventFilter(self)

    def dismiss(self) -> None:
        if self._open:
            self._open = False
            QApplication.instance().removeEventFilter(self)
            self._shown.to(0)

    def _step(self) -> None:
        if self._shown.now <= 0.01 and not self._open:
            self.hide()
        self._place()
        self.update()

    def _fill(self) -> None:
        if not self._open:
            return
        tasks = self._in_order()
        if not tasks:
            self.dismiss()
            return
        self.clear.setVisible(any(not task.active for task in tasks))
        if tasks != self._shown_tasks:
            self._shown_tasks = list(tasks)
            clear_layout(self.rows)
            for task in tasks[:60]:
                self.rows.addWidget(TaskRow(self.hub, task))
            self.rows.addStretch()
            self.scroll.setFixedHeight(min(len(tasks) * 66, 400))
        self._place()

    def _in_order(self) -> list[LinkTask]:
        tasks = self.hub.importer.tasks
        busy = [task for task in tasks if task.active and task.state != "waiting"]
        waiting = [task for task in reversed(tasks) if task.state == "waiting"]
        return busy + waiting + [task for task in tasks if not task.active]

    def _place(self) -> None:
        edge = self.SHADOW
        self.setFixedWidth(self.WIDTH + edge * 2)
        self.adjustSize()
        corner = self.button.mapTo(self.parentWidget(), self.button.rect().bottomRight())
        x = min(corner.x() + 60, self.parentWidget().width() - 12) - self.WIDTH - edge
        self.move(x, corner.y() + 6 - edge - round(8 * (1 - self._shown.now)))

    def eventFilter(self, widget, event) -> bool:
        if event.type() == QEvent.Type.MouseButtonPress and isinstance(widget, QWidget) and widget.window() is self.window():
            inside = widget is self or self.isAncestorOf(widget) or widget is self.button
            if not inside:
                self.dismiss()
        elif event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.dismiss()
        return False

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        painter.setOpacity(self._shown.now)
        edge = self.SHADOW
        box = QRectF(self.rect()).adjusted(edge, edge, -edge, -edge)
        t.draw_shadow(painter, box, 12, edge - 4, 0.6, 6)
        t.fill_round(painter, box, 12, t.FLOATING, t.faded(t.INK, 0.10))
