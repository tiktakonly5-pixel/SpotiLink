import os

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ... import __version__
from ...core.updater import Updater, downloader_version
from .. import theme as t
from ..hub import Hub, Question
from ..icons import icon
from ..kit import Clickable, Dropdown, PillButton, Switch, Text, add_button
from ..theme import theme
from .base import Page

FORMATS = [
    ("mp3", "MP3, plays everywhere"),
    ("m4a", "M4A"),
    ("opus", "Opus, smallest files"),
    ("flac", "FLAC, big files"),
    ("wav", "WAV, very big files"),
    ("original", "As the site has it"),
]
QUALITIES = [("high", "High"), ("normal", "Normal"), ("small", "Save space")]
BROWSERS = [("", "Off"), ("firefox", "Firefox"), ("chrome", "Chrome"), ("edge", "Edge"), ("brave", "Brave"), ("opera", "Opera"), ("vivaldi", "Vivaldi")]
SHORTCUTS = [
    ("Space", "Play or pause"),
    ("Ctrl + V", "Save a copied link"),
    ("Ctrl + F", "Search your songs"),
    ("Ctrl + →", "Next song"),
    ("Ctrl + ←", "Previous song"),
    ("Ctrl + ↑ ↓", "Volume"),
    ("Ctrl + Enter", "Full view"),
    ("Alt + ← →", "Back and forward"),
]


class Row(QWidget):
    def __init__(self, title: str, hint: str, *controls: QWidget):
        super().__init__()
        line = QHBoxLayout(self)
        line.setContentsMargins(20, 14, 18, 14)
        line.setSpacing(10)
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(Text(title, 15, t.SEMI))
        self.hint = Text(hint, 13, t.MEDIUM, t.SOFT)
        words.addWidget(self.hint)
        line.addLayout(words, 1)
        line.addSpacing(16)
        for control in controls:
            if isinstance(control, PillButton):
                add_button(line, control, Qt.AlignmentFlag.AlignVCenter)
            else:
                line.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
            if not control.accessibleName():
                control.setAccessibleName(title)


class Group(QWidget):
    def __init__(self, *rows: QWidget):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.rows = rows
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 4, 0, 4)
        column.setSpacing(0)
        for row in rows:
            column.addWidget(row)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        t.fill_round(painter, self.rect(), 12, t.faded(t.INK, 0.05))
        painter.setPen(QPen(t.faded(t.INK, 0.07), 1))
        for row in self.rows[1:]:
            painter.drawLine(QPointF(20, row.y() + 0.5), QPointF(self.width() - 20, row.y() + 0.5))


class Swatch(Clickable):
    def __init__(self, name: str, color: str, parent=None):
        super().__init__(parent, name)
        self.color = QColor(color)
        self.focus_radius = 17
        self.setFixedSize(34, 34)
        self.clicked.connect(lambda: theme.set_accent(self.color.name()))

    def paintEvent(self, _) -> None:
        painter = self.painter()
        center, chosen = QRectF(self.rect()).center(), self.color == theme.accent
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.color)
        radius = 10.5 + (1.5 * self.hover.now if not chosen else 0)
        painter.drawEllipse(center, radius, radius)
        if chosen:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(t.INK, 2))
            painter.drawEllipse(center, 15, 15)
            t.draw_centered(painter, center, icon("check", 13, theme.on_accent, 3.4, ratio=self.devicePixelRatioF()))
        self.draw_focus(painter)


class Keys(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(-(-len(SHORTCUTS) // 2) * 42 + 20)

    def paintEvent(self, _) -> None:
        painter = t.smooth(QPainter(self))
        half, face = self.width() / 2, t.font(12, t.BOLD)
        for number, (keys, meaning) in enumerate(SHORTCUTS):
            x, y = 20 + (number % 2) * half, 10 + (number // 2) * 42
            width = t.text_width(keys, face) + 20
            t.fill_round(painter, QRectF(x, y + 7, width, 28), 7, QColor("#2e2e2e"), QColor("#414141"))
            t.draw_text(painter, QRectF(x, y + 7, width, 28), keys, face, t.INK, Qt.AlignmentFlag.AlignCenter)
            t.draw_text(painter, QRectF(x + 118, y, half - 140, 42), meaning, t.font(14, t.MEDIUM), t.SOFT)


class SettingsPage(Page):
    def __init__(self, hub: Hub):
        super().__init__(hub, reach=240)
        settings = hub.settings
        self.updater = Updater(self)
        self.updater.finished.connect(self._updated)

        body = QWidget()
        body.setMaximumWidth(860)
        self.sections = QVBoxLayout(body)
        self.sections.setContentsMargins(0, 0, 0, 0)
        self.sections.setSpacing(0)
        self.add(body)
        self.column.addStretch()
        self.sections.addWidget(Text("Settings", 44, t.HEAVY, spacing=-3))

        def switch(key: str) -> Switch:
            control = Switch(settings[key])
            control.toggled.connect(lambda on: settings.__setitem__(key, on))
            return control

        def choice(key: str, options: list, width: int = 0) -> Dropdown:
            control = Dropdown(options, settings[key], width=width)
            control.chosen.connect(lambda value: settings.__setitem__(key, value))
            return control

        self.change = change = PillButton("Change", "outline", height=36, size=13)
        change.clicked.connect(self.change_folder)
        show = PillButton("Open", "quiet", height=36, size=13)
        show.clicked.connect(self._open_folder)
        self.folder = Row("Music folder", settings["music_folder"], show, change)
        self.quality = choice("quality", QUALITIES)
        self._section(
            "Saving",
            self.folder,
            Row("File type", "Used for songs you save from now on", choice("format", FORMATS)),
            Row("Sound quality", "Higher sounds better and takes more space", self.quality),
            Row("Even out loudness", "Quiet and loud clips play at a similar volume", switch("even_loudness")),
        )

        self.update_button = PillButton("Update", "outline", height=36, size=13)
        self.update_button.clicked.connect(self._update)
        self.engine = Row("Downloader", "", self.update_button)
        self._section(
            "Links",
            Row("Notice copied links", "Come back with a link on your clipboard and SpotiLink offers to save it", switch("watch_clipboard")),
            Row("Use my browser login", "For posts only members can see. Your login goes to that site and nowhere else", choice("browser_login", BROWSERS)),
            self.engine,
        )

        self.speakers = Dropdown([("", "Windows default")], "")
        self.speakers.chosen.connect(self._choose_speakers)
        self._section(
            "Playback",
            Row("Speakers", "Where the music plays", self.speakers),
            Row("Pick up where I left off", "Opens with your last song, paused where it was", switch("resume")),
            Row("Keep playing when closed", "The music goes on, with an icon next to the clock", switch("close_to_tray")),
        )

        colors = QWidget()
        swatches = QHBoxLayout(colors)
        swatches.setContentsMargins(0, 0, 0, 0)
        swatches.setSpacing(2)
        for name, color in t.ACCENTS:
            swatches.addWidget(Swatch(name, color))
        self._section(
            "Look",
            Row("Accent color", "Buttons, sliders and the song that's playing", colors),
            Row("Color pages by cover", "Backgrounds pick up the color of the artwork", switch("cover_tint")),
        )
        self._section("Shortcuts", Keys())
        self.about = Text("", 13, t.MEDIUM, t.FAINT)
        self.sections.addSpacing(26)
        self.sections.addWidget(self.about)

        settings.changed.connect(self._setting_changed)
        hub.library.tracksChanged.connect(self.invalidate)
        theme.changed.connect(lambda: settings.__setitem__("accent", theme.accent.name()))
        self._devices = QMediaDevices(self)
        self._devices.audioOutputsChanged.connect(self.invalidate)

    def _section(self, title: str, *rows: QWidget) -> None:
        self.sections.addSpacing(30)
        self.sections.addWidget(Text(title, 19, t.HEAVY, spacing=-1))
        self.sections.addSpacing(10)
        self.sections.addWidget(Group(*rows))

    def refresh(self) -> None:
        settings, library = self.hub.settings, self.hub.library
        self.set_tint(theme.accent, strength=0.16)
        if self.change.isEnabled():
            self.folder.hint.set_text(settings["music_folder"])
        self.quality.setEnabled(settings["format"] in ("mp3", "m4a", "opus"))
        outputs = [(bytes(d.id()).decode("utf-8", "replace"), d.description()) for d in QMediaDevices.audioOutputs()]
        self.speakers.set_options([("", "Windows default"), *outputs], settings["output_device"])
        if not self.updater.running:
            self.engine.hint.set_text(f"yt-dlp {downloader_version()}. Update it when links stop working")
        size = sum(track.size for track in library.tracks.values())
        self.about.set_text(f"SpotiLink {__version__}, {t.plural(len(library.tracks), 'song')}, {t.file_size(size)}")

    def _setting_changed(self, key: str, _) -> None:
        if key in ("format", "music_folder", "output_device"):
            self.invalidate()

    def _open_folder(self) -> None:
        folder = self.hub.settings["music_folder"]
        os.makedirs(folder, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def change_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self.window(), "Where should your music go?", self.hub.settings["music_folder"])
        if chosen:
            self.use_folder(os.path.normpath(chosen))

    def use_folder(self, folder: str) -> None:
        if os.path.normcase(folder) == os.path.normcase(self.hub.settings["music_folder"]):
            return
        try:
            os.makedirs(folder, exist_ok=True)
            probe = os.path.join(folder, ".spotilink-test")
            with open(probe, "w"):
                pass
            os.remove(probe)
        except OSError:
            self.hub.toast("SpotiLink isn't allowed to write to that folder")
            return
        self.hub.settings["music_folder"] = folder
        others = self.hub.library.outside(folder)
        if others:
            self.hub.ask(
                Question(
                    f"Move your {t.plural(len(others), 'song')} too?",
                    "New songs go to the new folder from now on. Songs you already have can move there or stay where they are.",
                    "Move them",
                    lambda: self._move(others, folder),
                    decline="Leave them",
                )
            )
        else:
            self.hub.toast("New songs go there from now on")

    def _move(self, tracks: list, folder: str) -> None:
        """One by one, so the app doesn't freeze."""
        library, player = self.hub.library, self.hub.player
        waiting, moved, stuck = [track.id for track in tracks], 0, 0
        self.change.setEnabled(False)

        def step() -> None:
            nonlocal moved, stuck
            if not waiting:
                self.change.setEnabled(True)
                self.invalidate()
                rest = f", {stuck} couldn't be moved. They may be in use, or the disk is full" if stuck else ""
                self.hub.toast(f"Moved {t.plural(moved, 'song')}{rest}")
                return
            track = library.get(waiting.pop(0))
            if track:
                self.folder.hint.set_text(f"Moving your songs, {len(tracks) - len(waiting)} of {len(tracks)}")
                resume = player.release() if player.track and player.track.id == track.id else -1
                worked = library.move_file(track, folder)
                moved, stuck = moved + worked, stuck + (not worked)
                if resume >= 0:
                    player.play()
            QTimer.singleShot(0, self, step)

        step()

    def _choose_speakers(self, device: str) -> None:
        self.hub.settings["output_device"] = device
        self.hub.player.apply_device()

    def _update(self) -> None:
        self.update_button.set_content("Updating", busy=True)
        self.update_button.setEnabled(False)
        self.updater.start()

    def _updated(self, worked: bool, message: str) -> None:
        self.update_button.set_content("Update")
        self.update_button.setEnabled(True)
        self.hub.toast(message)
        self.invalidate()
