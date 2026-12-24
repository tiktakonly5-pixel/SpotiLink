from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ...core.artwork import covers, playlist_cover_key, store
from .. import theme as t
from ..hub import Hub
from ..kit import Align, Field, IconButton, PillButton, Text, add_button
from ..overlay import Card
from .cover import CoverPicker


class EditCard(Card):
    def __init__(self, title: str, first: Field, second: Field, original_tip: str, confirm: str = "Save"):
        super().__init__(700, (28, 24, 28, 24))
        self.first, self.second = first, second
        head = QHBoxLayout()
        head.addWidget(Text(title, 24, t.HEAVY, spacing=-2))
        head.addStretch()
        close = IconButton("x", "Close", 20, 36)
        close.clicked.connect(self.finished)
        head.addWidget(close)
        self.body.addLayout(head)
        self.body.addSpacing(20)

        middle = QHBoxLayout()
        middle.setSpacing(24)
        self.picker = CoverPicker(original_tip=original_tip)
        middle.addWidget(self.picker, 0, Align.AlignTop)
        fields = QVBoxLayout()
        fields.setSpacing(12)
        fields.addWidget(first)
        fields.addWidget(second)
        fields.addStretch()
        foot = QHBoxLayout()
        foot.setSpacing(18)
        foot.addStretch()
        cancel = PillButton("Cancel", "quiet", height=46, size=15)
        cancel.clicked.connect(self.finished)
        self.confirm = PillButton(confirm, "accent", height=46, size=15)
        self.confirm.clicked.connect(self._confirmed)
        add_button(foot, cancel)
        add_button(foot, self.confirm)
        fields.addLayout(foot)
        middle.addLayout(fields, 1)
        self.body.addLayout(middle)
        for field in (first, second):
            field.returnPressed.connect(self._confirmed)
        first.textChanged.connect(self._check)
        self._check()

    def _check(self) -> None:
        self.confirm.setEnabled(bool(self.first.text().strip()))

    def first_focus(self) -> QWidget:
        self.first.selectAll()
        return self.first

    def _confirmed(self) -> None:
        if self.confirm.isEnabled():
            self.apply()
            self.finished.emit()

    def apply(self) -> None:
        raise NotImplementedError


class EditTrackCard(EditCard):
    def __init__(self, hub: Hub, track_id: int):
        self.hub, self.track = hub, hub.library.get(track_id)
        name, artist = Field("Name", "What's it called?"), Field("Artist", "Who made it?")
        name.setText(self.track.title)
        artist.setText(self.track.artist)
        super().__init__("Edit song", name, artist, "Current cover")
        self.picker.set_original(covers.image(self.track.cover))
        self.picker.settle()

    def apply(self) -> None:
        track = self.track
        cover, color = track.cover, track.color
        if self.picker.kind != "original":
            cover, color = store(self.picker.image())
        self.hub.library.edit_track(track.id, self.first.text().strip(), self.second.text().strip(), cover, color)
        self.hub.toast("Changes saved")


class PlaylistCard(EditCard):
    def __init__(self, hub: Hub, playlist_id: int = 0, track_ids: list[int] | None = None):
        self.hub, self.track_ids = hub, track_ids or []
        self.playlist = hub.library.playlists.get(playlist_id)
        name, note = Field("Name", "Late night drives"), Field("Description", "Optional")
        if self.playlist:
            name.setText(self.playlist.name)
            note.setText(self.playlist.description)
        super().__init__("Edit playlist" if self.playlist else "New playlist", name, note, "Current cover", "Save" if self.playlist else "Create")
        if self.playlist:
            self.picker.set_original(covers.image(playlist_cover_key(self.playlist, hub.library)))
        self.picker.settle()

    def apply(self) -> None:
        library, name, note = self.hub.library, self.first.text().strip(), self.second.text().strip()
        picker = self.picker
        if self.playlist:
            values = {"name": name, "description": note}
            if picker.kind != "original" and picker.touched:
                values["cover"], values["color"] = store(picker.image())
            library.edit_playlist(self.playlist.id, **values)
            return
        playlist = library.create_playlist(name, note, *store(picker.image()))
        if self.track_ids:
            library.add_to_playlist(playlist.id, self.track_ids)
        self.hub.go("playlist", playlist.id)
