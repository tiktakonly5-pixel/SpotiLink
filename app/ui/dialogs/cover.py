import random

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPen, QPixmap
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from ...core.artwork import generate, load_image, round_off, square
from .. import theme as t
from ..icons import icon
from ..kit import Align, Clickable, Ease
from ..theme import theme

PICTURE_TYPES = "Pictures (*.png *.jpg *.jpeg *.webp *.bmp *.gif)"


class Preview(Clickable):
    dropped = Signal(str)

    def __init__(self, side: int, parent=None):
        super().__init__(parent)
        self.setAccessibleName("Choose a picture")
        self.side = side
        self.focus_radius = 12
        self.setFixedSize(side, side)
        self.setAcceptDrops(True)
        self._new = self._old = QPixmap()
        self._mix = Ease(self, 240, 1.0)
        self.waiting = False
        self._shine = QTimer(self, interval=16)
        self._shine.timeout.connect(self._advance)
        self._phase = 0.0

    def set_waiting(self, waiting: bool) -> None:
        self.waiting = waiting
        self._shine.start() if waiting else self._shine.stop()
        self.update()

    def _advance(self) -> None:
        self._phase = (self._phase + 0.013) % 1.6
        self.update()

    def set_picture(self, image: QImage) -> None:
        self._old, self._new = self._new, round_off(image, self.side, 12, self.devicePixelRatioF())
        self._mix.jump(0.0)
        self._mix.to(1.0)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasImage():
            event.acceptProposedAction()
            self.hover.to(1)

    def dragLeaveEvent(self, _) -> None:
        self.hover.to(0)

    def dropEvent(self, event) -> None:
        self.hover.to(0)
        urls = event.mimeData().urls()
        if urls and urls[0].isLocalFile():
            event.acceptProposedAction()
            self.dropped.emit(urls[0].toLocalFile())

    def paintEvent(self, _) -> None:
        painter = self.painter()
        box = QRectF(self.rect())
        if self._new.isNull():
            t.fill_round(painter, box, 12, t.FIELD)
            if self.waiting:
                x = box.width() * (self._phase * 1.6 - 0.6)
                shine = QLinearGradient(x - 90, 0, x + 90, 60)
                for stop, strength in ((0, 0.0), (0.5, 0.07), (1, 0.0)):
                    shine.setColorAt(stop, t.faded(t.INK, strength))
                painter.fillPath(t.round_path(box, 12), shine)
            t.draw_centered(painter, box.center(), icon("music", 54, "#4a4a4a", 1.6, ratio=self.devicePixelRatioF()))
        else:
            if self._mix.now < 1 and not self._old.isNull():
                painter.drawPixmap(0, 0, self._old)
            painter.setOpacity(self._mix.now)
            painter.drawPixmap(0, 0, self._new)
            painter.setOpacity(1)
        if self.hover.now > 0 and not (self.waiting and self._new.isNull()):
            painter.setOpacity(self.hover.now)
            t.fill_round(painter, box, 12, QColor(0, 0, 0, 150))
            t.draw_centered(painter, box.center() - QPointF(0, 14), icon("image-plus", 38, t.INK, 1.7, ratio=self.devicePixelRatioF()))
            t.draw_text(painter, QRectF(0, box.center().y() + 18, box.width(), 22), "Choose a picture", t.font(14, t.BOLD), t.INK, Align.AlignCenter)
            painter.setOpacity(1)
        self.draw_focus(painter)


class Choice(Clickable):
    def __init__(self, side: int, name: str = "", tip: str = "", parent=None):
        super().__init__(parent, tip)
        self.side, self.name = side, name
        self.focus_radius = 9
        self.picture = QPixmap()
        self.lit = Ease(self, 150)
        self.setFixedSize(side, side)

    def set_picture(self, image: QImage) -> None:
        self.picture = round_off(image, self.side - 8, 6, self.devicePixelRatioF())
        self.update()

    def paintEvent(self, _) -> None:
        painter = self.painter()
        box = QRectF(self.rect())
        inner = box.adjusted(4, 4, -4, -4)
        if self.picture.isNull():
            t.fill_round(painter, inner, 6, t.mix(t.FIELD, QColor("#383838"), self.hover.now))
            t.draw_centered(painter, box.center(), icon(self.name, 20, t.mix(t.SOFT, t.INK, self.hover.now), ratio=self.devicePixelRatioF()))
        else:
            painter.setOpacity(0.72 + 0.28 * max(self.hover.now, self.lit.now))
            painter.drawPixmap(inner.topLeft(), self.picture)
            painter.setOpacity(1)
        if self.lit.now > 0:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(t.faded(theme.accent, self.lit.now), 2))
            painter.drawRoundedRect(box.adjusted(1, 1, -1, -1), 9, 9)
        self.draw_focus(painter)


class CoverPicker(QWidget):
    SIDE = 236

    def __init__(self, waiting: bool = False, original_tip: str = "Picture from the post", parent=None):
        super().__init__(parent)
        self.setFixedWidth(self.SIDE)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        self.preview = Preview(self.SIDE)
        self.preview.clicked.connect(self.browse)
        self.preview.dropped.connect(self.use_file)
        column.addWidget(self.preview)

        row = QHBoxLayout()
        row.setSpacing(4)
        side = (self.SIDE - 12) // 4
        self.original = Choice(side, "image", original_tip)
        self.drawn = Choice(side, "sparkles", "Drawn cover")
        self.shuffle = Choice(side, "dices", "Draw another one")
        self.upload = Choice(side, "image-plus", "Choose a picture from this PC")
        for choice in (self.original, self.drawn, self.shuffle, self.upload):
            row.addWidget(choice)
        column.addLayout(row)

        self.touched = False  # user picked one, leave it
        self.kind = ""
        self.images: dict[str, QImage] = {"drawn": generate(random.randrange(1 << 30))}
        self.drawn.set_picture(self.images["drawn"])
        self.original.setEnabled(False)
        self.original.clicked.connect(lambda: self._pick("original", True))
        self.drawn.clicked.connect(lambda: self._pick("drawn", True))
        self.shuffle.clicked.connect(self._redraw)
        self.upload.clicked.connect(lambda: self._pick("upload", True) if "upload" in self.images and self.kind != "upload" else self.browse())
        self.preview.set_waiting(waiting)

    def image(self) -> QImage:
        return self.images.get(self.kind, QImage())

    def set_original(self, image: QImage) -> None:
        if image.isNull():
            return
        self.images["original"] = square(image)
        self.original.set_picture(self.images["original"])
        self.original.setEnabled(True)
        self.preview.set_waiting(False)
        if not self.touched:
            self._pick("original")

    def settle(self) -> None:
        self.preview.set_waiting(False)
        if not self.kind:
            self._pick("drawn")

    def _pick(self, kind: str, by_hand: bool = False) -> None:
        self.touched = self.touched or by_hand
        self.kind = kind
        self.preview.set_waiting(False)
        self.preview.set_picture(self.images[kind])
        for name, choice in (("original", self.original), ("drawn", self.drawn), ("upload", self.upload)):
            choice.lit.to(1 if name == kind else 0)

    def _redraw(self) -> None:
        self.images["drawn"] = generate(random.randrange(1 << 30))
        self.drawn.set_picture(self.images["drawn"])
        self._pick("drawn", True)

    def browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.window(), "Choose a picture", "", PICTURE_TYPES)
        if path:
            self.use_file(path)

    def use_file(self, path: str) -> None:
        image = load_image(path)
        if not image.isNull():
            self.images["upload"] = square(image)
            self.upload.set_picture(self.images["upload"])
            self._pick("upload", True)
