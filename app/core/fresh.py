"""Newer yt-dlp for the .exe, since there's no pip in there."""

import hashlib
import importlib.metadata
import io
import json
import re
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

from .paths import DATA

FOLDER = DATA / "downloader"


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


def _newest() -> Path | None:
    """The downloaded copy, if it's newer than the built-in one."""
    found = [folder for folder in FOLDER.glob("*") if folder.name[:1].isdigit() and folder.is_dir()]
    best = max(found, key=lambda folder: _number(folder.name), default=None)
    return best if best and _number(best.name) > _number(importlib.metadata.version("yt-dlp")) else None


def version() -> str:
    best = _newest()
    return best.name if best else importlib.metadata.version("yt-dlp")


def use_newest() -> None:
    best = _newest()
    if best:
        sys.path.insert(0, str(best))


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=30) as answer:
        return answer.read()


def _unpack(info: dict, folder: Path) -> None:
    wheel = next(file for file in info["urls"] if file["filename"].endswith("-none-any.whl"))
    data = _get(wheel["url"])
    if hashlib.sha256(data).hexdigest() != wheel["digests"]["sha256"]:
        raise ValueError(f"{wheel['filename']} is damaged")
    zipfile.ZipFile(io.BytesIO(data)).extractall(folder)


def download() -> None:
    info = json.loads(_get("https://pypi.org/pypi/yt-dlp/json"))
    newest = info["info"]["version"]
    if _number(newest) <= _number(version()):
        return
    folder = FOLDER / "new"
    shutil.rmtree(folder, ignore_errors=True)
    _unpack(info, folder)
    # yt-dlp needs the matching helper for YouTube
    for need in info["info"]["requires_dist"] or []:
        match = re.match(r"yt-dlp-ejs==([\w.]+)", need)
        if match:
            _unpack(json.loads(_get(f"https://pypi.org/pypi/yt-dlp-ejs/{match[1]}/json")), folder)
            break
    old = [path for path in FOLDER.iterdir() if path != folder]
    folder.rename(FOLDER / ".".join(f"{part:02}" for part in _number(newest)))
    for path in old:
        shutil.rmtree(path, ignore_errors=True)
