import math
import random
import uuid
from collections import OrderedDict

import numpy as np
from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QImageReader,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

from . import paths

FULL, SMALL = 640, 160
NEUTRAL = "#4a4a4a"


def to_array(image: QImage) -> np.ndarray:
    image = image.convertToFormat(QImage.Format.Format_RGB32)
    width, height = image.width(), image.height()
    raw = np.frombuffer(image.constBits(), np.uint8, image.bytesPerLine() * height)
    return raw.reshape(height, -1, 4)[:, :width, 2::-1].copy()


def from_array(pixels: np.ndarray) -> QImage:
    pixels = np.ascontiguousarray(np.clip(pixels, 0, 255).astype(np.uint8))
    height, width, _ = pixels.shape
    return QImage(pixels.data, width, height, width * 3, QImage.Format.Format_RGB888).copy()


def load_image(path: str) -> QImage:
    reader = QImageReader(str(path))
    reader.setDecideFormatFromContent(True)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and min(size.width(), size.height()) > 1600:
        reader.setScaledSize(size.scaled(1600, 1600, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
    return reader.read()


def soften(image: QImage, radius: int) -> QImage:
    pixels = to_array(image).astype(np.float32)
    kernel = np.exp(-0.5 * (np.arange(-radius * 2, radius * 2 + 1) / radius) ** 2)
    kernel /= kernel.sum()
    for _ in range(2):
        padded = np.pad(pixels, ((radius * 2, radius * 2), (0, 0), (0, 0)), mode="edge")
        pixels = sum(weight * padded[i : i + len(pixels)] for i, weight in enumerate(kernel)).transpose(1, 0, 2)
    return from_array(pixels)


def blurred(image: QImage, size: QSize, radius: int = 8) -> QImage:
    mode = Qt.TransformationMode.SmoothTransformation
    small = image.scaled(72, 72, Qt.AspectRatioMode.IgnoreAspectRatio, mode)
    return soften(small, radius).scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, mode)


def trim_bars(image: QImage) -> QImage:
    if image.isNull() or min(image.width(), image.height()) < 32:
        return image
    sample = to_array(image.scaled(96, 96)).max(axis=2)
    dark_rows, dark_columns = (sample.max(axis=1) < 24), (sample.max(axis=0) < 24)

    def margins(dark):
        lit = np.flatnonzero(~dark)
        return (int(lit[0]), 96 - int(lit[-1]) - 1) if len(lit) else (0, 0)

    top, bottom = margins(dark_rows)
    left, right = margins(dark_columns)
    # real bars are the same size on both sides
    if abs(top - bottom) > 2 or min(top, bottom) < 4:
        top = bottom = 0
    if abs(left - right) > 2 or min(left, right) < 4:
        left = right = 0
    if top + bottom > 62 or left + right > 62:
        return image
    unit_x, unit_y = image.width() / 96, image.height() / 96
    extra_x, extra_y = (1 if left else 0), (1 if top else 0)
    x, y = round((left + extra_x) * unit_x), round((top + extra_y) * unit_y)
    return image.copy(
        x,
        y,
        round(image.width() - x - (right + extra_x) * unit_x),
        round(image.height() - y - (bottom + extra_y) * unit_y),
    )


def square(image: QImage, size: int = FULL) -> QImage:
    side = min(image.width(), image.height())
    if side <= 0:
        return image
    # faces are usually near the top
    top = round((image.height() - side) * (0.38 if image.height() > image.width() else 0.5))
    cropped = image.copy(QRect((image.width() - side) // 2, top, side, side))
    flat = QImage(size, size, QImage.Format.Format_RGB32)
    flat.fill(QColor("#181818"))
    painter = QPainter(flat)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    fitted = cropped.scaled(size, size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    painter.drawImage(0, 0, fitted)
    painter.end()
    return flat


def main_color(image: QImage) -> str:
    if image.isNull():
        return NEUTRAL
    pixels = to_array(image.scaled(56, 56, mode=Qt.TransformationMode.SmoothTransformation)).reshape(-1, 3) / 255.0
    high, low = pixels.max(axis=1), pixels.min(axis=1)
    spread = high - low
    saturation = np.where(high > 0, spread / np.maximum(high, 1e-6), 0)
    weight = saturation**1.5 * high * (high > 0.16) * (saturation > 0.18)
    if weight.sum() < 0.012 * len(pixels):
        tone = int(np.clip(pixels.mean() * 255, 58, 120))
        return QColor(tone, tone, tone).name()
    red, green, blue = pixels.T
    safe = np.maximum(spread, 1e-6)
    hue = np.select(
        [high == red, high == green],
        [((green - blue) / safe) % 6, (blue - red) / safe + 2],
        (red - green) / safe + 4,
    )
    votes = np.bincount((hue * 4).astype(int) % 24, weight, 24)
    votes = votes + 0.6 * (np.roll(votes, 1) + np.roll(votes, -1))
    winner = int(votes.argmax())
    distance = np.abs((hue * 4 - winner - 0.5 + 12) % 24 - 12)
    chosen = weight * (distance < 1.6)
    color = (pixels * chosen[:, None]).sum(axis=0) / max(chosen.sum(), 1e-6)
    return QColor.fromRgbF(*(float(c) for c in color)).name()


def store(image: QImage) -> tuple[str, str]:
    cover = square(image)
    name = f"{uuid.uuid4().hex[:16]}.jpg"
    cover.save(str(paths.COVERS / name), "JPG", 92)
    small = cover.scaled(SMALL, SMALL, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    small.save(str(paths.COVERS / f"small-{name}"), "JPG", 90)
    return name, main_color(cover)


def tint(color: str | QColor, lightness: float = 0.34, max_saturation: float = 0.72) -> QColor:
    hue, saturation, light, _ = QColor(color).getHslF()
    if saturation < 0.06:
        return QColor.fromHslF(0, 0, min(lightness, 0.30))
    # yellow and green look brighter than blue
    dim = 0.8 if 0.11 < hue < 0.5 else 1.0
    return QColor.fromHslF(max(hue, 0), min(saturation, max_saturation), min(max(light, lightness * 0.8), lightness) * dim)


PALETTES = (
    ("#0b1026", "#3a1c71", "#d76d77", "#ffaf7b", "#ffd9a0"),
    ("#04151f", "#0b4f6c", "#01baef", "#20bf55", "#c8ffe0"),
    ("#1a0b2e", "#5b21b6", "#a855f7", "#ec4899", "#fbcfe8"),
    ("#1b0a0a", "#7f1d1d", "#ef4444", "#fb923c", "#fde68a"),
    ("#071a12", "#065f46", "#10b981", "#a3e635", "#f7fee7"),
    ("#0a0f24", "#1e3a8a", "#3b82f6", "#22d3ee", "#e0f2fe"),
    ("#1c1206", "#92400e", "#f59e0b", "#fcd34d", "#fffbeb"),
    ("#160a1f", "#701a75", "#f0398b", "#ff7a59", "#ffe1c4"),
    ("#0b1512", "#134e4a", "#2dd4bf", "#f472b6", "#fff1f2"),
)


def generate(seed: int) -> QImage:
    """same seed = same picture"""
    dice = random.Random(seed)
    palette = [QColor(c) for c in PALETTES[dice.randrange(len(PALETTES))]]
    image = _aura(dice, palette)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    dice.choice((_rings, _waves, _sun, _tiles, _orb))(painter, dice, palette)
    painter.end()
    return _grain(image, seed)


def _aura(dice: random.Random, palette: list[QColor]) -> QImage:
    side = 160
    y, x = np.mgrid[0:side, 0:side] / side
    pixels = np.empty((side, side, 3), np.float32)
    pixels[:] = [palette[0].red(), palette[0].green(), palette[0].blue()]
    for color in palette[1:4] * 2:
        center_x, center_y, reach = dice.uniform(-0.1, 1.1), dice.uniform(-0.1, 1.1), dice.uniform(0.22, 0.5)
        glow = np.exp(-(((x - center_x) ** 2 + (y - center_y) ** 2) / (2 * reach**2)))[..., None] * dice.uniform(0.45, 0.85)
        pixels = pixels * (1 - glow) + np.array([color.red(), color.green(), color.blue()]) * glow
    mode = Qt.TransformationMode.SmoothTransformation
    return from_array(pixels).scaled(FULL, FULL, mode=mode).convertToFormat(QImage.Format.Format_RGB32)


def _grain(image: QImage, seed: int) -> QImage:
    noise = np.random.default_rng(seed).normal(0, 7, (FULL, FULL, 1))
    return from_array(to_array(image).astype(np.float32) + noise)


def _with_alpha(color: QColor, alpha: float) -> QColor:
    color = QColor(color)
    color.setAlphaF(alpha)
    return color


def _rings(painter: QPainter, dice: random.Random, palette: list[QColor]) -> None:
    center = QPointF(dice.choice((0.0, 0.5, 1.0)) * FULL, dice.choice((0.5, 1.0)) * FULL)
    step = dice.randint(34, 52)
    for number in range(1, 22):
        painter.setPen(QPen(_with_alpha(palette[4], max(0.75 - number * 0.035, 0.05)), step * 0.3))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(center, number * step, number * step)


def _waves(painter: QPainter, dice: random.Random, palette: list[QColor]) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    phase, length = dice.uniform(0, 6), dice.uniform(0.8, 1.7)
    for number in range(6):
        base = FULL * (0.36 + number * 0.115)
        path = QPainterPath(QPointF(0, FULL))
        for x in range(0, FULL + 9, 8):
            swing = math.sin(x / FULL * math.tau * length + phase + number * 0.75)
            path.lineTo(x, base + swing * (52 - number * 5))
        path.lineTo(FULL, FULL)
        painter.setBrush(_with_alpha(palette[(number + 1) % 4 + (1 if number % 4 == 3 else 0)], 0.5))
        painter.drawPath(path)


def _sun(painter: QPainter, dice: random.Random, palette: list[QColor]) -> None:
    radius = dice.uniform(0.25, 0.32) * FULL
    center = QPointF(FULL / 2, FULL * 0.48)
    shade = QLinearGradient(0, center.y() - radius, 0, center.y() + radius)
    shade.setColorAt(0, palette[4])
    shade.setColorAt(1, palette[2])
    disc = QPainterPath()
    disc.addEllipse(center, radius, radius)
    cuts = QPainterPath()
    y, gap = center.y() + radius * 0.05, 5.0
    while y < center.y() + radius:
        cuts.addRect(0, y, FULL, gap)
        y += gap + 21
        gap += 3.2
    painter.fillPath(disc.subtracted(cuts), QBrush(shade))


def _tiles(painter: QPainter, dice: random.Random, palette: list[QColor]) -> None:
    count = dice.choice((3, 4))
    side = FULL / count
    painter.setPen(Qt.PenStyle.NoPen)
    for row in range(count):
        for column in range(count):
            box = QRectF(column * side, row * side, side, side)
            painter.setBrush(_with_alpha(dice.choice(palette[:3]), 0.55))
            painter.drawRect(box)
            painter.setBrush(_with_alpha(dice.choice(palette[2:]), 0.92))
            kind = dice.randrange(4)
            if kind == 0:
                painter.drawEllipse(box.adjusted(side * 0.16, side * 0.16, -side * 0.16, -side * 0.16))
            elif kind in (1, 2):
                corner = dice.choice((box.topLeft(), box.topRight(), box.bottomLeft(), box.bottomRight()))
                painter.save()
                painter.setClipRect(box)
                painter.drawEllipse(corner, side, side)
                painter.restore()
            else:
                painter.drawRect(QRectF(box.left(), box.top(), side, side / 2))


def _orb(painter: QPainter, dice: random.Random, palette: list[QColor]) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    center = QPointF(FULL * dice.uniform(0.42, 0.58), FULL * dice.uniform(0.44, 0.56))
    radius = FULL * dice.uniform(0.26, 0.34)
    halo = QRadialGradient(center, radius * 1.9)
    halo.setColorAt(0.45, _with_alpha(palette[3], 0.55))
    halo.setColorAt(1, _with_alpha(palette[3], 0))
    painter.setBrush(halo)
    painter.drawRect(0, 0, FULL, FULL)
    ball = QRadialGradient(center + QPointF(-radius * 0.35, -radius * 0.4), radius * 1.7)
    for stop, color in ((0, palette[4]), (0.35, palette[3]), (0.7, palette[2]), (1, palette[0])):
        ball.setColorAt(stop, color)
    painter.setBrush(ball)
    painter.drawEllipse(center, radius, radius)


def mosaic(covers: list[QImage]) -> QImage:
    half = FULL // 2
    sheet = QImage(FULL, FULL, QImage.Format.Format_RGB32)
    sheet.fill(QColor("#181818"))
    painter = QPainter(sheet)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    for number, cover in enumerate(covers[:4]):
        painter.drawImage(QRect(number % 2 * half, number // 2 * half, half, half), cover)
    painter.end()
    return sheet


class CoverCache:
    LIMIT = 700

    def __init__(self):
        self._pixmaps: OrderedDict[tuple, QPixmap] = OrderedDict()
        self._images: OrderedDict[str, QImage] = OrderedDict()

    def image(self, key: str) -> QImage:
        if key in self._images:
            self._images.move_to_end(key)
            return self._images[key]
        if key.startswith("mosaic:"):
            image = mosaic([self.image(name) for name in key[7:].split("|")])
        else:
            image = load_image(str(paths.COVERS / key)) if key else QImage()
        self._images[key] = image
        while len(self._images) > 24:
            self._images.popitem(last=False)
        return image

    def pixmap(self, key: str, size: int, radius: float, ratio: float = 1.0) -> QPixmap:
        slot = (key, size, radius, ratio)
        if slot in self._pixmaps:
            self._pixmaps.move_to_end(slot)
            return self._pixmaps[slot]
        pixels = round(size * ratio)
        image = QImage()
        if key and pixels <= SMALL and not key.startswith("mosaic:"):
            image = load_image(str(paths.COVERS / f"small-{key}"))
        if image.isNull() and key:
            image = self.image(key)
        pixmap = round_off(image, size, radius, ratio) if not image.isNull() else self._blank(size, radius, ratio)
        self._pixmaps[slot] = pixmap
        while len(self._pixmaps) > self.LIMIT:
            self._pixmaps.popitem(last=False)
        return pixmap

    @staticmethod
    def _blank(size: int, radius: float, ratio: float) -> QPixmap:
        from ..ui.icons import icon

        pixmap = QPixmap(round(size * ratio), round(size * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shade = QLinearGradient(0, 0, size, size)
        shade.setColorAt(0, QColor("#333333"))
        shade.setColorAt(1, QColor("#242424"))
        painter.setBrush(shade)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(0, 0, size, size), radius, radius)
        glyph = max(12, round(size * 0.42))
        painter.drawPixmap(QPointF((size - glyph) / 2, (size - glyph) / 2), icon("music", glyph, "#7f7f7f", ratio=ratio))
        painter.end()
        return pixmap


def round_off(image: QImage, size: int, radius: float, ratio: float = 1.0) -> QPixmap:
    pixels = round(size * ratio)
    scaled = image.scaled(pixels, pixels, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QBrush(scaled))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(QRectF(0, 0, pixels, pixels), radius * ratio, radius * ratio)
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


covers = CoverCache()


def playlist_cover_key(playlist, library) -> str:
    if playlist.cover:
        return playlist.cover
    names = list(dict.fromkeys(t.cover for t in library.playlist_tracks(playlist.id) if t.cover))
    if len(names) >= 4:
        return "mosaic:" + "|".join(names[:4])
    return names[0] if names else ""


def playlist_color(playlist, library) -> str:
    if playlist.color:
        return playlist.color
    return next((t.color for t in library.playlist_tracks(playlist.id) if t.color), NEUTRAL)
