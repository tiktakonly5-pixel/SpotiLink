"""File names and tags. No Qt in here, the worker uses it too."""

import base64
import os
import re
from pathlib import Path

_FORBIDDEN = str.maketrans({'"': "'", "/": "-", "\\": "-", "|": "-", ":": " -", "<": "(", ">": ")", "?": "", "*": ""})
_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)$", re.IGNORECASE)


def ffmpeg_path() -> str:
    import imageio_ffmpeg

    folder = Path(imageio_ffmpeg.__file__).parent / "binaries"
    found = next((file for file in folder.glob("ffmpeg*") if file.is_file()), None)
    return str(found) if found else imageio_ffmpeg.get_ffmpeg_exe()


def file_stem(title: str, artist: str = "") -> str:
    name = f"{artist} - {title}" if artist and title else title or artist
    name = re.sub(r"[\x00-\x1f\x7f]", "", name.translate(_FORBIDDEN))
    name = re.sub(r"\s+", " ", name).strip(" .")[:120].rstrip(" .")
    if not name or _RESERVED.match(name):
        name = f"Song {name}".strip()
    return name


def claim_path(folder: Path, stem: str, ext: str) -> Path:
    """Makes an empty file so two downloads can't take the same name."""
    folder.mkdir(parents=True, exist_ok=True)
    for number in range(1, 1000):
        path = folder / f"{stem}{'' if number == 1 else f' ({number})'}{ext}"
        try:
            path.open("x").close()
            return path
        except FileExistsError:
            continue
    raise OSError(f"Too many files called {stem} in {folder}")


def measure(path: Path) -> float:
    import mutagen

    try:
        return float(mutagen.File(path).info.length)
    except Exception:
        return 0.0


def write_tags(path: Path, title: str, artist: str, source: str = "", cover: Path | None = None) -> None:
    path = Path(path)
    art = cover.read_bytes() if cover and cover.is_file() else None
    kind = path.suffix.lower()

    if kind in (".mp3", ".wav"):
        from mutagen.id3 import APIC, COMM, ID3, TIT2, TPE1

        frames = [
            TIT2(encoding=1, text=title),
            TPE1(encoding=1, text=artist),
            COMM(encoding=1, lang="eng", desc="", text=source),
        ]
        if art:
            frames.append(APIC(encoding=0, mime="image/jpeg", type=3, desc="Cover", data=art))
        if kind == ".mp3":
            tags = ID3()
            for frame in frames:
                tags.add(frame)
            tags.save(path, v2_version=3)
        else:
            from mutagen.wave import WAVE

            wave = WAVE(path)
            if wave.tags is None:
                wave.add_tags()
            wave.tags.clear()
            for frame in frames:
                wave.tags.add(frame)
            wave.save()

    elif kind == ".m4a":
        from mutagen.mp4 import MP4, MP4Cover

        audio = MP4(path)
        audio["\xa9nam"] = [title]
        audio["\xa9ART"] = [artist]
        audio["\xa9cmt"] = [source]
        if art:
            audio["covr"] = [MP4Cover(art, imageformat=MP4Cover.FORMAT_JPEG)]
        audio.save()

    elif kind in (".flac", ".opus", ".ogg"):
        from mutagen.flac import FLAC, Picture
        from mutagen.oggopus import OggOpus
        from mutagen.oggvorbis import OggVorbis

        audio = {".flac": FLAC, ".opus": OggOpus, ".ogg": OggVorbis}[kind](path)
        audio["title"] = title
        audio["artist"] = artist
        audio["comment"] = source
        if art:
            picture = Picture()
            picture.type, picture.mime, picture.desc, picture.data = 3, "image/jpeg", "Cover", art
            if kind == ".flac":
                audio.clear_pictures()
                audio.add_picture(picture)
            else:
                audio["metadata_block_picture"] = [base64.b64encode(picture.write()).decode("ascii")]
        audio.save()


def move_file(source: Path, target: Path) -> None:
    try:
        os.replace(source, target)
    except OSError:
        import shutil

        shutil.copyfile(source, target)
        source.unlink(missing_ok=True)
