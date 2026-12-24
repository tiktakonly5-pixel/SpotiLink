from collections.abc import Callable

from PySide6.QtCore import QEasingCurve, QEvent, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..core.artwork import soften
from . import theme as t
from .hub import Question
from .kit import Clickable, Ease, Paragraph, PillButton, add_button
from .theme import theme


class Card(QWidget):
    finished = Signal()

    def __init__(self, width: int, margins: tuple = (28, 26, 28, 24)):
        super().__init__()
        self.setFixedWidth(width)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(0)

    def first_focus(self) -> QWidget:
        return self

    def dismissed(self) -> None:
        pass

    def dismissible(self) -> bool:
        return True

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        t.fill_round(painter, self.rect(), 16, QColor("#1b1b1b"), t.faded(t.INK, 0.10))


class QuestionCard(Card):
    def __init__(self, question: Question):
        super().__init__(430)
        self.question = question
        title = Paragraph(question.title, 21, t.INK, t.HEAVY, leading=1.3)
        self.body.addWidget(title)
        self.body.addSpacing(10)
        self.body.addWidget(Paragraph(question.text, 14, t.SOFT, leading=1.5))
        self.body.addSpacing(26)
        row = QHBoxLayout()
        row.setSpacing(18)
        row.addStretch()
        decline = PillButton(question.decline, "quiet", height=42)
        decline.clicked.connect(self.finished)
        self.confirm = PillButton(question.confirm, "danger" if question.danger else "accent", height=42)
        self.confirm.clicked.connect(self._confirmed)
        add_button(row, decline)
        add_button(row, self.confirm)
        self.body.addLayout(row)

    def first_focus(self) -> QWidget:
        return self.confirm

    def _confirmed(self) -> None:
        self.finished.emit()
        self.question.action()


class ModalLayer(QWidget):
    def __init__(self, window, parent: QWidget):
        super().__init__(parent)
        self.frame = window
        self.card: Card | None = None
        self._shot = QPixmap()
        self._back = QPixmap()
        self._picture = QPixmap()
        self._spot = QRectF()
        self._share = 0.0
        self._closing = False
        self._run = QVariantAnimation(self, duration=190, easingCurve=QEasingCurve.Type.OutCubic)
        self._run.valueChanged.connect(self._tick)
        self._run.finished.connect(self._settled)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)  # don't paint what's below
        self.hide()

    @property
    def is_open(self) -> bool:
        return self.card is not None

    def open(self, card: Card) -> None:
        if self.card:
            self._drop_card()
        else:
            self._capture()
        self.card = card
        self._closing = False
        card.setParent(self)
        card.finished.connect(lambda: self.close_card(card))
        card.installEventFilter(self)
        card.hide()
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        card.ensurePolished()
        card.layout().activate()
        card.adjustSize()
        self._place()
        self._picture = card.grab()
        self._spot = QRectF(card.geometry())
        self._animate(self._share, 1.0)

    def close_card(self, card: Card | None = None) -> None:
        if not self.card or card not in (None, self.card) or self._closing:
            return
        self._closing = True
        self._picture = self.card.grab()
        self._spot = QRectF(self.card.geometry())
        self._drop_card()
        self.hide()
        self._shot = self.parentWidget().grab()  # app may look different now
        self.show()
        self._animate(self._share, 0.0)
        self.frame.setFocus()

    def dismiss(self) -> None:
        if self.card and self.card.dismissible():
            self.card.dismissed()
            self.close_card()

    def _drop_card(self) -> None:
        card, self.card = self.card, None
        card.removeEventFilter(self)
        card.hide()
        card.deleteLater()

    def _capture(self) -> None:
        self.hide()
        self._shot = self.parentWidget().grab()
        shot = self._shot.toImage()
        small = shot.scaled(max(shot.width() // 10, 1), max(shot.height() // 10, 1), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self._back = QPixmap.fromImage(soften(small.convertToFormat(QImage.Format.Format_RGB32), 2))

    def _animate(self, start: float, end: float) -> None:
        self._run.stop()
        self._run.setStartValue(float(start))
        self._run.setEndValue(float(end))
        self._run.setDuration(190 if end else 140)
        self._run.start()

    def _tick(self, value: float) -> None:
        self._share = value
        self.update()

    def _settled(self) -> None:
        self._picture = self._shot = QPixmap()
        if self._closing:
            self._closing = False
            self.hide()
            self._back = QPixmap()
        elif self.card:
            self.card.show()
            self.card.first_focus().setFocus()
        self.update()

    def _place(self) -> None:
        if self.card:
            self.card.move((self.width() - self.card.width()) // 2, max((self.height() - self.card.height()) // 2, 12))

    def resizeEvent(self, _) -> None:
        self._place()

    def eventFilter(self, card, event) -> bool:
        if event.type() == QEvent.Type.LayoutRequest and card is self.card:
            QTimer.singleShot(0, self, self._refit)
        return False

    def _refit(self) -> None:
        if self.card:
            self.card.adjustSize()
            self._place()
            if not self._picture.isNull():
                self._picture = self.card.grab()
                self._spot = QRectF(self.card.geometry())
            self.update()

    def mousePressEvent(self, event) -> None:
        if self.card and not self.card.geometry().contains(event.position().toPoint()):
            self.dismiss()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss()
        event.accept()

    def wheelEvent(self, event) -> None:
        event.accept()

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        box = QRectF(self.rect())
        radius = self.frame.corner_radius
        if radius:
            painter.setClipPath(t.round_path(box, radius))
        if not self._shot.isNull():
            painter.drawPixmap(0, 0, self._shot)
        painter.setOpacity(self._share)
        if not self._back.isNull():
            painter.drawPixmap(box, self._back, QRectF(self._back.rect()))
        painter.fillRect(box, QColor(0, 0, 0, 158))
        if not self._picture.isNull():
            scale = 0.955 + 0.045 * self._share
            painter.translate(self._spot.center())
            painter.scale(scale, scale)
            painter.translate(-self._spot.center())
            t.draw_shadow(painter, self._spot, 16, 44, 0.6, 18)
            painter.drawPixmap(self._spot.topLeft(), self._picture)
        elif self.card:
            t.draw_shadow(painter, QRectF(self.card.geometry()), 16, 44, 0.6, 18)


class Toast(Clickable):
    HEIGHT = 46

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.face, self.bold = t.font(14, t.SEMI), t.font(14, t.HEAVY)
        self.message = self.button = ""
        self.action: Callable | None = None
        self.bottom = 0
        self._shown = Ease(self, 240, step=self._place, curve=QEasingCurve.Type.OutCubic)
        self._rest = QTimer(self, singleShot=True)
        self._rest.timeout.connect(lambda: self._shown.to(0))
        self.clicked.connect(self._pressed)
        self.hide()

    def say(self, message: str, button: str = "", action: Callable | None = None) -> None:
        self.message, self.button, self.action = message, button, action
        self.setAccessibleName(message)
        self.setCursor(Qt.CursorShape.PointingHandCursor if action else Qt.CursorShape.ArrowCursor)
        room = self.parentWidget().width() - 80
        width = t.text_width(message, self.face) + 44 + (t.text_width(button, self.bold) + 24 if button else 0)
        self.setFixedSize(QSize(round(min(width, room)), self.HEIGHT))
        self.show()
        self.raise_()
        self._shown.to(1)
        self._place()
        self._rest.start(6000 if button else 3000)
        self.update()

    def _place(self) -> None:
        parent = self.parentWidget()
        self.move((parent.width() - self.width()) // 2, round(parent.height() - self.bottom - self.HEIGHT - 14 + 20 * (1 - self._shown.now)))
        if self._shown.now <= 0.01 and not self._shown.target:
            self.hide()
        self.update()

    def follow_parent(self) -> None:
        if self.isVisible():
            self._place()

    def enterEvent(self, event) -> None:
        self._rest.stop()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._rest.start(1800)
        super().leaveEvent(event)

    def _pressed(self) -> None:
        action, self.action = self.action, None
        self._shown.to(0)
        if action:
            action()

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        painter.setOpacity(self._shown.now)
        t.fill_round(painter, self.rect(), self.HEIGHT / 2, t.INK)
        extra = t.text_width(self.button, self.bold) + 24 if self.button else 0
        t.draw_text(painter, QRectF(22, 0, self.width() - 44 - extra, self.HEIGHT), self.message, self.face, QColor("#000000"))
        if self.button:
            box = QRectF(self.width() - 22 - extra + 24, 0, extra, self.HEIGHT)
            color = t.mix(t.mix(theme.accent, QColor("#000000"), 0.5), QColor("#000000"), self.hover.now)
            t.draw_text(painter, box, self.button, self.bold, color)
            painter.fillRect(QRectF(box.left() - 13, 15, 1, self.HEIGHT - 30), QColor(0, 0, 0, 40))
