from functools import cache, lru_cache

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QPixmap

from ..core import paths

SHELL = QColor("#000000")
PANEL = QColor("#121212")
RAISED = QColor("#1c1c1c")
FIELD = QColor("#242424")
FIELD_HOVER = QColor("#2d2d2d")
FLOATING = QColor("#262626")

INK = QColor("#ffffff")
SOFT = QColor("#b3b3b3")
FAINT = QColor("#7c7c7c")
YELLOW = QColor("#ffd43b")
DANGER = QColor("#ff6b6b")

ACCENTS = (
    ("Green", "#1ED760"),
    ("Mint", "#2DE2C5"),
    ("Blue", "#4DA3FF"),
    ("Violet", "#A78BFA"),
    ("Pink", "#FF6FAE"),
    ("Red", "#FF5A5F"),
    ("Orange", "#FF9143"),
    ("Yellow", "#FFD43B"),
)

GAP = 8
PANEL_RADIUS = 10

REGULAR = QFont.Weight.Normal
MEDIUM = QFont.Weight.Medium
SEMI = QFont.Weight.DemiBold
BOLD = QFont.Weight.Bold
HEAVY = QFont.Weight.ExtraBold


class Theme(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.accent = QColor(ACCENTS[0][1])

    def set_accent(self, color: str) -> None:
        color = QColor(color)
        if color.isValid() and color != self.accent:
            self.accent = color
            self.changed.emit()

    @property
    def accent_light(self) -> QColor:
        return mix(self.accent, INK, 0.16)

    @property
    def on_accent(self) -> QColor:
        red, green, blue, _ = self.accent.getRgbF()
        return QColor("#000000") if 0.299 * red + 0.587 * green + 0.114 * blue > 0.42 else QColor("#ffffff")


theme = Theme()


def mix(first: QColor, second: QColor, share: float) -> QColor:
    a, b = QColor(first).getRgbF(), QColor(second).getRgbF()
    return QColor.fromRgbF(*(min(max(x + (y - x) * share, 0.0), 1.0) for x, y in zip(a, b)))


def faded(color: QColor | str, opacity: float) -> QColor:
    color = QColor(color)
    color.setAlphaF(min(max(opacity, 0.0), 1.0) * color.alphaF())
    return color


def load_fonts() -> None:
    for file in sorted((paths.ASSETS / "fonts").glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(file))


@cache
def font(size: float, weight: QFont.Weight = MEDIUM, spacing: float = 0.0) -> QFont:
    result = QFont("Manrope")
    result.setFamilies(["Manrope", "Segoe UI", "Segoe UI Emoji"])
    result.setPixelSize(round(size))
    result.setWeight(weight)
    result.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if spacing:
        result.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 100 + spacing)
    return result


@cache
def _metrics(face: QFont) -> QFontMetricsF:
    return QFontMetricsF(face)


# measuring text is slow, so remember it
@lru_cache(maxsize=6000)
def text_width(text: str, face: QFont) -> float:
    return _metrics(face).horizontalAdvance(text)


@lru_cache(maxsize=6000)
def _fit(text: str, face: QFont, width: float) -> tuple[str, float]:
    if text_width(text, face) > width + 0.5:
        text = _metrics(face).elidedText(text, Qt.TextElideMode.ElideRight, width + 0.5)
    return text, min(text_width(text, face), width)


_ONE_LINE = (Qt.TextFlag.TextSingleLine | Qt.TextFlag.TextDontClip).value


def draw_text(
    painter: QPainter,
    box: QRectF | QRect,
    text: str,
    face: QFont,
    color: QColor,
    align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
) -> float:
    box = QRectF(box)
    if box.width() <= 0 or not text:
        return 0.0
    shown, width = _fit(text, face, box.width())
    painter.setFont(face)
    painter.setPen(color)
    painter.drawText(box, align.value | _ONE_LINE, shown)
    return width


def clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def spoken_time(seconds: float) -> str:
    minutes = max(1, round(seconds / 60))
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} hr {minutes} min" if minutes else f"{hours} hr"


def plural(count: int, word: str) -> str:
    return f"{count:,} {word}{'' if count == 1 else 's'}"


def file_size(size: float) -> str:
    megabytes = size / 1_000_000
    return f"{megabytes / 1000:.1f} GB" if megabytes >= 1000 else f"{megabytes:.0f} MB" if megabytes >= 10 else f"{megabytes:.1f} MB"


_SMOOTH = QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.TextAntialiasing


def smooth(painter: QPainter) -> QPainter:
    painter.setRenderHints(_SMOOTH)
    return painter


def fill_round(painter: QPainter, box: QRectF | QRect, radius: float, color: QColor, border: QColor | None = None) -> None:
    box = QRectF(box)
    if border:
        painter.setPen(QPen(border, 1))
        box = box.adjusted(0.5, 0.5, -0.5, -0.5)
    else:
        painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawRoundedRect(box, radius, radius)


def round_path(box: QRectF | QRect, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(QRectF(box), radius, radius)
    return path


@lru_cache(maxsize=40)
def _shadow_tile(blur: int, radius: int) -> QPixmap:
    edge = blur * 2 + radius
    side = edge * 2 + 4
    image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    fill_round(painter, QRectF(blur, blur, side - blur * 2, side - blur * 2), radius, QColor(0, 0, 0))
    painter.end()
    alpha = np.frombuffer(image.constBits(), np.uint8).reshape(side, side, 4)[:, :, 3].astype(np.float32)
    sigma = blur / 2.2
    reach = np.arange(-blur, blur + 1)
    kernel = np.exp(-0.5 * (reach / sigma) ** 2)
    kernel /= kernel.sum()
    for _ in range(2):
        padded = np.pad(alpha, ((blur, blur), (0, 0)))
        alpha = sum(kernel[i] * padded[i : i + side] for i in range(len(kernel))).T
    pixels = np.zeros((side, side, 4), np.uint8)
    pixels[:, :, 3] = np.clip(alpha, 0, 255)
    return QPixmap.fromImage(QImage(pixels.tobytes(), side, side, side * 4, QImage.Format.Format_ARGB32_Premultiplied))


def draw_shadow(painter: QPainter, box: QRectF, radius: int, blur: int = 24, opacity: float = 0.5, drop: float = 6) -> None:
    tile = _shadow_tile(blur, radius)
    side = tile.width()
    corner = blur * 2 + radius
    outer = QRectF(box).adjusted(-blur, -blur, blur, blur).translated(0, drop)
    corner_x, corner_y = min(corner, outer.width() / 2), min(corner, outer.height() / 2)
    columns = ((outer.left(), corner_x, 0, corner), (outer.left() + corner_x, outer.width() - corner_x * 2, corner, 4), (outer.right() - corner_x, corner_x, side - corner, corner))
    rows = ((outer.top(), corner_y, 0, corner), (outer.top() + corner_y, outer.height() - corner_y * 2, corner, 4), (outer.bottom() - corner_y, corner_y, side - corner, corner))
    before = painter.opacity()
    painter.setOpacity(before * opacity)
    for y, height, source_y, source_h in rows:
        for x, width, source_x, source_w in columns:
            if width > 0 and height > 0:
                painter.drawPixmap(QRectF(x, y, width, height), tile, QRectF(source_x, source_y, source_w, source_h))
    painter.setOpacity(before)


@lru_cache(maxsize=1)
def grain() -> QPixmap:
    side = 160
    noise = np.random.default_rng(7).integers(0, 255, (side, side), np.uint8)
    pixels = np.zeros((side, side, 4), np.uint8)
    strength = np.abs(noise.astype(np.int16) - 128) // 22
    pixels[:, :, 3] = strength
    pixels[noise > 128, :3] = strength[noise > 128, None]
    return QPixmap.fromImage(QImage(pixels.tobytes(), side, side, side * 4, QImage.Format.Format_ARGB32_Premultiplied))


def draw_centered(painter: QPainter, center: QPointF, pixmap: QPixmap) -> None:
    ratio = pixmap.devicePixelRatio()
    painter.drawPixmap(QPointF(center.x() - pixmap.width() / ratio / 2, center.y() - pixmap.height() / ratio / 2), pixmap)
