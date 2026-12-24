import re
from functools import cache, lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..core import paths


@cache
def _source(folder: str, name: str) -> str:
    return (paths.ASSETS / folder / f"{name}.svg").read_text(encoding="utf-8")


def _render(svg: str, size: float, ratio: float) -> QPixmap:
    pixels = max(1, round(size * ratio))
    pixmap = QPixmap(pixels, pixels)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode("utf-8"))).render(painter, QRectF(0, 0, pixels, pixels))
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


@lru_cache(maxsize=1500)
def _icon(name: str, size: float, color: str, stroke: float, fill: bool, ratio: float) -> QPixmap:
    svg = _source("icons", name).replace("currentColor", color)
    svg = re.sub(r'stroke-width="[\d.]+"', f'stroke-width="{stroke}"', svg)
    if fill:
        svg = svg.replace('fill="none"', f'fill="{color}"', 1)
    return _render(svg, size, ratio)


@lru_cache(maxsize=300)
def _brand(name: str, size: float, color: str, ratio: float) -> QPixmap:
    svg = _source("brands", name).replace("<svg ", f'<svg fill="{color}" ', 1)
    return _render(svg, size, ratio)


def icon(name: str, size: float = 20, color: QColor | str = "#ffffff", stroke: float = 2.0, fill: bool = False, ratio: float = 1.0) -> QPixmap:
    """SVG can't do see-through hex colors, use painter opacity."""
    return _icon(name, size, QColor(color).name(), stroke, fill, ratio)


def brand(platform, size: float = 20, color: QColor | str | None = None, ratio: float = 1.0) -> QPixmap:
    tone = QColor(color or platform.color).name()
    if not platform.icon:
        return _icon("globe", size, tone, 2.0, False, ratio)
    return _brand(platform.icon, size, tone, ratio)
