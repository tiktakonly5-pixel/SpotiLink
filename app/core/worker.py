"""One link in, one audio file out.

Runs as its own process and talks in JSON lines.
in: open, save
out: ready, peek, info, collection, thumb, progress, fetched, done, error
"""

import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from pathlib import Path

from .files import claim_path, ffmpeg_path, file_stem, measure, move_file, write_tags
from .links import OTHER, platform_for
from .naming import suggest

BROWSER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36"
MAX_ITEMS = 200

ENCODERS = {
    "mp3": (".mp3", "libmp3lame", {"high": "320k", "normal": "192k", "small": "128k"}),
    "m4a": (".m4a", "aac", {"high": "256k", "normal": "160k", "small": "96k"}),
    "opus": (".opus", "libopus", {"high": "160k", "normal": "112k", "small": "64k"}),
    "flac": (".flac", "flac", {}),
    "wav": (".wav", "pcm_s16le", {}),
}
# can be saved without converting
KEEP = {"mp3": ".mp3", "aac": ".m4a", "alac": ".m4a", "opus": ".opus", "vorbis": ".ogg", "flac": ".flac"}
SAME_CODEC = {"mp3": "mp3", "m4a": "aac", "opus": "opus", "flac": "flac"}


class Failure(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code
        self.detail = detail


_out = None
_out_lock = threading.Lock()
_commands: "queue.Queue[dict]" = queue.Queue()
_child: subprocess.Popen | None = None


def emit(event: str, **fields) -> None:
    line = json.dumps({"type": event, **fields}, ensure_ascii=True)
    with _out_lock:
        _out.write(line + "\n")
        _out.flush()


def _listen() -> None:
    for line in sys.stdin:
        line = line.strip()
        if line:
            _commands.put(json.loads(line))
    # app is gone, stop
    if _child and _child.poll() is None:
        _child.kill()
    os._exit(0)


_CLUES = (
    ("cookies", r"cookie database|decrypt|dpapi|cookies? (?:file|database).*not|could not find .* cookies"),
    ("locked", r"\bdrm\b"),
    ("unsupported", r"unsupported url|no suitable extractor|is not a valid url"),
    ("nosound", r"does not contain any stream|matches no streams"),
    ("novideo", r"no video (?:could be found|formats|in this)|there is no video|no media found|requested format is not available"),
    ("age", r"confirm your age|age.?restrict|inappropriate for some users"),
    ("robot", r"not a bot|captcha"),
    ("geo", r"not (?:made )?(?:this video )?available (?:in|from) your (?:country|location|region)|geo.?restrict|blocked it in your country"),
    ("tiktok", r"ip address is blocked"),
    ("login", r"log.?in|sign in|empty media response|--cookies|authenticat|registered users|rate.?limit|only available for|not granting access"),
    ("refused", r"http error (?:403|429|5\d\d)|too many requests|forbidden"),
    ("private", r"private"),
    ("gone", r"unavailable|removed|no longer|does ?n.t exist|not exist|http error 4(?:04|10)|not found|terminated|deleted"),
    ("soon", r"premieres? in|will begin|not started|scheduled"),
    ("network", r"getaddrinfo|resolve|timed? ?out|unreachable|connection|network|ssl|errno 1100"),
)


def explain(error: BaseException) -> Failure:
    if isinstance(error, Failure):
        return error
    text = re.sub(r"\x1b\[[\d;]*m", "", str(error)).replace("ERROR: ", "").strip()
    text = text.split("; please report this issue")[0].split(". Confirm you are on the latest")[0]
    lowered = text.lower()
    for code, pattern in _CLUES:
        if re.search(pattern, lowered):
            return Failure(code, text)
    return Failure("unknown", text or type(error).__name__)


class _Log:
    def debug(self, message):
        pass

    def info(self, message):
        pass

    def warning(self, message):
        print("warning:", message, file=sys.stderr)

    def error(self, message):
        print("error:", message, file=sys.stderr)


def tool_paths() -> tuple[str, dict]:
    runtimes = {"node": {}}
    try:
        import deno

        runtimes = {"deno": {"path": os.fspath(deno.find_deno_bin())}, "node": {}}
    except Exception:
        print("warning: deno is missing, falling back to node", file=sys.stderr)
    return ffmpeg_path(), runtimes


class LinkJob:
    def __init__(self, request: dict):
        import yt_dlp

        self.yt_dlp = yt_dlp
        self.request = request
        self.url = request["url"]
        self.temp = Path(request["temp"])
        self.temp.mkdir(parents=True, exist_ok=True)
        self.platform = platform_for(self.url)
        self.ffmpeg, runtimes = tool_paths()
        self.known = threading.Event()
        self.last_progress = 0.0

        options = {
            "quiet": True,
            "noprogress": True,
            "logger": _Log(),
            "noplaylist": True,
            "extract_flat": "in_playlist",
            "playlistend": MAX_ITEMS,
            # stereo first, surround sounds thin
            "format": "bestaudio[audio_channels<=?2]/bestaudio/best[acodec!=?none]/best",
            "outtmpl": {"default": os.path.join(str(self.temp).replace("%", "%%"), "source-%(format_id)s.%(ext)s")},
            "windowsfilenames": True,
            "overwrites": True,
            "ffmpeg_location": self.ffmpeg,
            "js_runtimes": runtimes,
            "progress_hooks": [self._on_download],
            "socket_timeout": 20,
            "retries": 5,
            "fragment_retries": 5,
            "concurrent_fragment_downloads": 4,
            "cachedir": request.get("cache") or None,
        }
        if request.get("item"):
            options.update(noplaylist=False, playlist_items=str(request["item"]))
        if request.get("browser"):
            options["cookiesfrombrowser"] = (request["browser"],)
        self.ydl = yt_dlp.YoutubeDL(options)

    def peek(self) -> None:
        """Quick title while the real one loads."""
        address = {
            "youtube": "https://www.youtube.com/oembed?format=json&url=",
            "youtubemusic": "https://www.youtube.com/oembed?format=json&url=",
            "soundcloud": "https://soundcloud.com/oembed?format=json&url=",
            "vimeo": "https://vimeo.com/api/oembed.json?url=",
        }.get(self.platform.key)
        if not address or "/playlist" in self.url or "/sets/" in self.url:
            return
        try:
            data = json.loads(self._get(address + urllib.parse.quote(self.url, safe=""), 6))
            title, author = data.get("title") or "", data.get("author_name") or ""
            if self.platform.key == "soundcloud":
                title = title.removesuffix(f" by {author}")
            name, artist = suggest({"title": title, "channel": author}, self.platform.key)
            if self.known.is_set() or not title:
                return
            emit("peek", title=name, artist=artist)
            if data.get("thumbnail_url"):
                image = self._save_image(self._get(data["thumbnail_url"], 6), "peek")
                if image and not self.known.is_set():
                    emit("thumb", path=image, early=True)
        except Exception as error:
            print("peek skipped:", error, file=sys.stderr)

    @staticmethod
    def _get(url: str, timeout: float) -> bytes:
        request = urllib.request.Request(url, headers={"User-Agent": BROWSER_AGENT})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read(20_000_000)

    def look_up(self) -> dict | None:
        info = self.ydl.extract_info(self.url, download=False)
        for _ in range(3):
            if not info:
                raise Failure("novideo")
            if info.get("_type") not in ("playlist", "multi_video"):
                break
            entries = [entry for entry in info.get("entries") or [] if entry]
            if not entries:
                raise Failure("novideo")
            channel_tabs = all(entry.get("ie_key") == "YoutubeTab" for entry in entries)
            if len(entries) > 1 and not channel_tabs:
                self._announce_collection(info, entries)
                return None
            first = entries[0]
            linked = first.get("_type") in ("url", "url_transparent")
            info = self.ydl.extract_info(first["url"], download=False) if linked else first

        if info.get("live_status") in ("is_live", "post_live") or info.get("is_live"):
            raise Failure("live")
        if info.get("live_status") == "is_upcoming":
            raise Failure("soon")
        formats = info.get("formats") or []
        if formats and all(f.get("acodec") == "none" for f in formats):
            raise Failure("nosound")
        return info

    def _announce_collection(self, info: dict, entries: list) -> None:
        items = []
        for index, entry in enumerate(entries, start=1):
            title, artist = suggest(entry, self.platform.key)
            address = entry.get("url") if entry.get("_type") in ("url", "url_transparent") else None
            items.append(
                {
                    "title": title,
                    "artist": artist,
                    "duration": entry.get("duration") or 0,
                    "url": address or self.url,
                    "item": 0 if address else index,
                }
            )
        owner = info.get("channel") or info.get("uploader") or ""
        self.known.set()
        emit("collection", title=(info.get("title") or "New playlist").strip(), artist=owner, platform=self.platform.key, items=items)
        self.send_thumbnail(info if info.get("thumbnails") else entries[0])

    def announce(self, info: dict) -> None:
        self.known.set()
        page = info.get("webpage_url") or self.url
        platform = self.platform if self.platform is not OTHER else platform_for(page)
        title, artist = suggest(info, platform.key)
        emit(
            "info",
            title=title,
            artist=artist,
            duration=info.get("duration") or 0,
            platform=platform.key,
            source=f"{(info.get('extractor_key') or 'web').lower()}:{info.get('id')}",
            url=page,
        )

    def send_thumbnail(self, info: dict) -> None:
        options = [t for t in info.get("thumbnails") or [] if t.get("url")]
        # best one last, square beats video stills
        options.sort(key=lambda t: bool(t.get("width") and t["width"] == t.get("height") and t["width"] >= 300))
        for number, option in enumerate(reversed(options[-6:])):
            try:
                request = self.yt_dlp.networking.Request(option["url"], headers=info.get("http_headers") or {})
                image = self._save_image(self.ydl.urlopen(request).read(), f"thumb{number}")
                if image:
                    emit("thumb", path=image, early=False)
                    return
            except Exception as error:
                print("cover skipped:", error, file=sys.stderr)

    def _save_image(self, data: bytes, name: str) -> str | None:
        if len(data) < 500:
            return None
        path = self.temp / name
        path.write_bytes(data)
        if data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[8:12] == b"WEBP":
            return str(path)
        # Qt can't open these, so convert them
        converted = self.temp / f"{name}.png"
        subprocess.run(
            [self.ffmpeg, "-y", "-loglevel", "error", "-i", str(path), "-frames:v", "1", str(converted)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=20,
        )
        return str(converted) if converted.is_file() and converted.stat().st_size else None

    def _on_download(self, status: dict) -> None:
        now = time.monotonic()
        if status["status"] != "downloading" or now - self.last_progress < 0.1:
            return
        self.last_progress = now
        total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
        done = status.get("downloaded_bytes") or 0
        if status.get("fragment_count"):
            share = (status.get("fragment_index") or 0) / status["fragment_count"]
        else:
            share = done / total if total else 0
        emit("progress", stage="fetch", share=min(share, 1.0), speed=status.get("speed") or 0)

    def _download(self, info: dict) -> Path:
        result = self.ydl.process_ie_result(json.loads(json.dumps(self.ydl.sanitize_info(info))), download=True)
        files = [d.get("filepath") for d in result.get("requested_downloads") or []]
        path = Path(files[0]) if files and files[0] else None
        if not path or not path.is_file() or not path.stat().st_size:
            raise Failure("refused", "The site sent an empty file")
        return path

    def fetch(self, info: dict) -> Path:
        path = self._download(info)
        separate_sound = info.get("format_id") == "audio" and self.platform.key == "tiktok"
        if separate_sound and info.get("duration"):
            # TikTok's own sound is better, but sometimes
            # it's cut short, then use the video
            if abs(self.inspect(path)["duration"] - info["duration"]) > 1.6:
                self.ydl.format_selector = self.ydl.build_format_selector("best")
                path = self._download(info)
        if not self.inspect(path)["codec"]:
            raise Failure("nosound")
        return path

    def inspect(self, path: Path) -> dict:
        text = subprocess.run(
            [self.ffmpeg, "-hide_banner", "-i", str(path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=60,
        ).stderr.decode("utf-8", "replace")
        length = re.search(r"Duration: (\d+):(\d+):([\d.]+)", text)
        audio = re.search(r"Stream #.*?Audio: (\w+)[^\n]*", text)
        line = audio.group() if audio else ""
        surround = bool(re.search(r"\b(?:quad|[3-7]\.\d|\d+ channels)\b", line)) and "2 channels" not in line
        return {
            "duration": int(length[1]) * 3600 + int(length[2]) * 60 + float(length[3]) if length else 0.0,
            "codec": audio.group(1) if audio else "",
            "surround": surround,
        }

    def save(self, source: Path, order: dict) -> None:
        details = self.inspect(source)
        codec, target = details["codec"], order.get("format", "mp3")
        even = bool(order.get("even_loudness"))

        untouched = not even and not details["surround"]
        if target == "original":
            target = "m4a"
            keep_ext = KEEP.get(codec) if untouched else None
        else:
            keep_ext = KEEP[codec] if untouched and SAME_CODEC.get(target) == codec else None

        command = [self.ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1"]
        command += ["-i", str(source), "-map", "0:a:0", "-vn", "-sn", "-dn", "-map_metadata", "-1"]
        if keep_ext:
            ext = keep_ext
            command += ["-c:a", "copy"]
        else:
            ext, encoder, rates = ENCODERS[target]
            command += ["-c:a", encoder]
            if rates:
                command += ["-b:a", rates.get(order.get("quality"), rates["high"])]
            if details["surround"]:
                command += ["-ac", "2"]
            if even:
                command += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000"]
        if ext == ".m4a":
            command += ["-movflags", "+faststart"]
        result = self.temp / f"result{ext}"
        self._run_ffmpeg([*command, str(result)], details["duration"])

        title, artist = order["title"], order.get("artist") or ""
        cover = Path(order["cover"]) if order.get("cover") else None
        try:
            write_tags(result, title, artist, order.get("source_url") or self.url, cover)
        except Exception:
            traceback.print_exc()

        try:
            final = claim_path(Path(order["folder"]), file_stem(title, artist), ext)
        except OSError as error:
            raise Failure("folder", str(error)) from error
        try:
            move_file(result, final)
        except OSError as error:
            final.unlink(missing_ok=True)
            raise Failure("folder", str(error)) from error
        emit("done", path=str(final), duration=measure(final) or details["duration"], size=final.stat().st_size, format=ext[1:])

    def _run_ffmpeg(self, command: list, duration: float) -> None:
        global _child
        with (self.temp / "ffmpeg.log").open("w+b") as errors:
            _child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors)
            for line in _child.stdout:
                key, _, value = line.decode("ascii", "replace").strip().partition("=")
                if key == "out_time_us" and value.isdigit() and duration:
                    emit("progress", stage="convert", share=min(int(value) / 1e6 / duration, 1.0), speed=0)
            if _child.wait():
                errors.seek(0)
                raise explain(RuntimeError(errors.read().decode("utf-8", "replace")[-600:] or "ffmpeg failed"))

    def run(self) -> None:
        threading.Thread(target=self.peek, daemon=True).start()
        try:
            info = self.look_up()
        except Exception as error:
            failure = explain(error)
            if failure.code not in ("unknown", "refused", "tiktok", "network"):
                raise
            # these sites fail sometimes, try again
            print("retrying after:", failure.detail, file=sys.stderr)
            time.sleep(1)
            info = self.look_up()
        if info is None:
            return
        self.announce(info)
        cover = threading.Thread(target=self.send_thumbnail, args=(info,), daemon=True)
        cover.start()

        # download while the user types
        order = None
        if (info.get("duration") or 0) > self.request.get("head_start_limit", 1200):
            order = self._next_save()
        source = self.fetch(info)
        cover.join(timeout=15)
        emit("fetched")
        self.save(source, order or self._next_save())

    @staticmethod
    def _next_save() -> dict:
        while True:
            command = _commands.get()
            if command.get("op") == "save":
                return command


def main() -> None:
    global _out
    # only emit() may print
    _out = os.fdopen(os.dup(1), "w", encoding="ascii", newline="\n")
    sys.stdout = sys.stderr
    threading.Thread(target=_listen, daemon=True).start()
    try:
        import yt_dlp  # noqa: F401  (slow import, load it early)

        emit("ready")
        request = _commands.get()
        LinkJob(request).run()
    except BaseException as error:
        traceback.print_exc()
        failure = explain(error)
        emit("error", code=failure.code, detail=failure.detail[:400])
    # don't wait for stuck threads
    sys.stderr.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
