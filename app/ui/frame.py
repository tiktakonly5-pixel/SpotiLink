"""Our own window frame.

Windows still thinks there's a normal one, so snapping and animations work.
Maximized windows go a bit past the screen, so that edge stays empty.
"""

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QEvent, QMargins, QPoint, QRect, QRectF, Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from . import theme as t

WINDOWS = sys.platform == "win32"

WM_NCACTIVATE, WM_NCPAINT, WM_NCCALCSIZE, WM_NCHITTEST, WM_GETMINMAXINFO = 0x0086, 0x0085, 0x0083, 0x0084, 0x0024
HTCAPTION, HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 2, 10, 11, 12, 13, 14, 15, 16, 17
GWL_STYLE = -16
WS_CAPTION, WS_THICKFRAME, WS_MINIMIZEBOX, WS_MAXIMIZEBOX, WS_SYSMENU = 0x00C00000, 0x00040000, 0x00020000, 0x00010000, 0x00080000
SWP_REFRESH = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020
ABM_GETAUTOHIDEBAREX = 0x000B
MAX_RIM = 32


class MINMAXINFO(ctypes.Structure):
    _fields_ = [
        ("reserved", wintypes.POINT),
        ("max_size", wintypes.POINT),
        ("max_position", wintypes.POINT),
        ("min_track", wintypes.POINT),
        ("max_track", wintypes.POINT),
    ]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


class APPBARDATA(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("window", wintypes.HWND),
        ("message", wintypes.UINT),
        ("edge", wintypes.UINT),
        ("rect", wintypes.RECT),
        ("param", wintypes.LPARAM),
    ]


if WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
    shell32 = ctypes.WinDLL("shell32")
    shell32.SHAppBarMessage.restype = ctypes.c_size_t
    shell32.SHAppBarMessage.argtypes = [wintypes.DWORD, ctypes.POINTER(APPBARDATA)]
    try:
        user32.IsWindowArranged.argtypes = [wintypes.HWND]
        _is_snapped = user32.IsWindowArranged
    except AttributeError:  # older than Windows 10 1903
        _is_snapped = lambda _hwnd: False


class FramelessWindow(QWidget):
    SHADOW = 16
    RADIUS = 12
    GRIP = 7  # resize area
    TITLE_HEIGHT = 64

    def __init__(self):
        flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowMinMaxButtonsHint | Qt.WindowType.WindowSystemMenuHint
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.flat = False  # no shadow or round corners when maximized
        self._shape = (False, False)
        self.shell = QWidget(self)
        self._prepared = False

    def _prepare(self) -> None:
        if self._prepared or not WINDOWS:
            return
        self._prepared = True
        handle = int(self.winId())
        style = user32.GetWindowLongPtrW(handle, GWL_STYLE)
        style |= WS_THICKFRAME | WS_CAPTION | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU
        user32.SetWindowLongPtrW(handle, GWL_STYLE, style)
        user32.SetWindowPos(handle, None, 0, 0, 0, 0, SWP_REFRESH)

    def showEvent(self, event) -> None:
        self._prepare()
        super().showEvent(event)
        self._update_shape()

    def nativeEvent(self, kind, message):
        if not WINDOWS or not self._prepared:
            return False, 0
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == WM_NCHITTEST:
            return self._hit_test(msg)
        if msg.message == WM_NCCALCSIZE:
            return True, 0
        if msg.message == WM_NCACTIVATE:
            return True, 1
        if msg.message == WM_NCPAINT:
            return True, 0
        if msg.message == WM_GETMINMAXINFO:
            self._limit_size(msg)
            return True, 0
        return False, 0

    def _hit_test(self, msg):
        rect = wintypes.RECT()
        user32.GetWindowRect(msg.hWnd, ctypes.byref(rect))
        # can be negative on a left screen
        x = ctypes.c_short(msg.lParam & 0xFFFF).value - rect.left
        y = ctypes.c_short(msg.lParam >> 16 & 0xFFFF).value - rect.top
        ratio = self.devicePixelRatioF()
        x, y = x / ratio, y / ratio

        if not self.isMaximized():
            box, grip, inner = self.shell.geometry(), self.GRIP, 3 if not self.flat else 5
            left, right = x < box.left() + inner, x > box.right() - inner
            top, bottom = y < box.top() + inner, y > box.bottom() - inner
            near = box.adjusted(-grip, -grip, grip, grip).contains(QPoint(int(x), int(y)))
            if near and (left or right or top or bottom):
                corner = 14
                left_c, right_c = x < box.left() + corner, x > box.right() - corner
                top_c, bottom_c = y < box.top() + corner, y > box.bottom() - corner
                if top_c and left_c:
                    return True, HTTOPLEFT
                if top_c and right_c:
                    return True, HTTOPRIGHT
                if bottom_c and left_c:
                    return True, HTBOTTOMLEFT
                if bottom_c and right_c:
                    return True, HTBOTTOMRIGHT
                return True, HTLEFT if left else HTRIGHT if right else HTTOP if top else HTBOTTOM

        if self.is_drag_area(self.shell.mapFrom(self, QPoint(int(x), int(y)))):
            return True, HTCAPTION
        return False, 0

    def is_drag_area(self, point: QPoint) -> bool:
        if not QRect(0, 0, self.shell.width(), self.TITLE_HEIGHT).contains(point):
            return False
        widget = self.shell.childAt(point)
        return widget is None or bool(widget.property("dragsWindow"))

    def _limit_size(self, msg) -> None:
        info = MINMAXINFO.from_address(msg.lParam)
        ratio = self.devicePixelRatioF()
        info.min_track.x = round(self.minimumWidth() * ratio)
        info.min_track.y = round(self.minimumHeight() * ratio)

    def _rim(self) -> QMargins:
        if not WINDOWS or not self._prepared:
            return QMargins()
        handle, rect = int(self.winId()), wintypes.RECT()
        user32.GetWindowRect(handle, ctypes.byref(rect))
        monitor = MONITORINFO(size=ctypes.sizeof(MONITORINFO))
        user32.GetMonitorInfoW(user32.MonitorFromWindow(handle, 2), ctypes.byref(monitor))
        full, work = monitor.monitor, monitor.work
        rim = [work.left - rect.left, work.top - rect.top, rect.right - work.right, rect.bottom - work.bottom]
        taken = [work.left > full.left, work.top > full.top, work.right < full.right, work.bottom < full.bottom]
        if not any(taken):
            # leave 1 px so a hidden taskbar can open
            for edge in range(4):
                bar = APPBARDATA(size=ctypes.sizeof(APPBARDATA), edge=edge, rect=full)
                rim[edge] += bool(shell32.SHAppBarMessage(ABM_GETAUTOHIDEBAREX, ctypes.byref(bar)))
        ratio = self.devicePixelRatioF()
        return QMargins(*(round(part / ratio) if 0 < part <= MAX_RIM * ratio else 0 for part in rim))

    def _update_shape(self) -> None:
        maximized = self.isMaximized()
        flat = maximized or self.isFullScreen()
        if WINDOWS and self._prepared and not flat:
            flat = bool(_is_snapped(int(self.winId())))
        self.shell.setGeometry(self.rect().marginsRemoved(self._rim() if flat else QMargins(*[self.SHADOW] * 4)))
        if (flat, maximized) != self._shape:
            self.flat, self._shape = flat, (flat, maximized)
            self.shape_changed(flat)
            self.update()

    def shape_changed(self, flat: bool) -> None:
        pass

    @property
    def corner_radius(self) -> int:
        return 0 if self.flat else self.RADIUS

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_shape()

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        if WINDOWS and self._prepared and (self.isMaximized() or self.flat != bool(_is_snapped(int(self.winId())))):
            self._update_shape()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._update_shape()

    def toggle_maximized(self) -> None:
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        box = self.shell.geometry()
        inside = box if self.flat else box.adjusted(self.RADIUS, self.RADIUS, -self.RADIUS, -self.RADIUS)
        if self.flat or inside.contains(event.rect()):
            painter.fillRect(event.rect().intersected(box), t.SHELL)
            return
        t.smooth(painter)
        t.draw_shadow(painter, QRectF(box), self.RADIUS, self.SHADOW - 2, 0.55, 2)
        t.fill_round(painter, box, self.RADIUS, t.SHELL, t.faded(t.INK, 0.13))
