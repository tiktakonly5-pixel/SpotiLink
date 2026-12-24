import re

# stuff like (Official Video) or [4K]
_NOISE_WORD = (
    r"official|offici[ae]l+e?|oficial|lyrics?|lyric|audio|video|vid[eé]o|visuali[sz]er|music video|m/?v|"
    r"hd|hq|uhd|4k|8k|1080p|720p|60\s?fps|full song|explicit|clip officiel|"
    r"премьера|прем['ʼ’]?єра|клип|кліп|текст песни|текст пісні|официальн\w*|офіційн\w*|аудио|аудіо"
)
_NOISE_BRACKETS = re.compile(rf"\s*[(\[{{【][^()\[\]{{}}【】]*\b(?:{_NOISE_WORD})\b[^()\[\]{{}}【】]*[)\]}}】]", re.IGNORECASE)
_NOISE_TAIL = re.compile(rf"\s*(?:\||//|•|\s[-–—]\s)\s*(?:the\s+)?(?:{_NOISE_WORD})(?:\s+(?:{_NOISE_WORD}))*\s*$", re.IGNORECASE)
_MUSICAL = re.compile(rf"[(\[|]\s*(?:the\s+)?(?:{_NOISE_WORD})\b|\bfeat\.?\s|\bft\.?\s|\bprod\.?\s", re.IGNORECASE)
_DASH = re.compile(r"\s+[-–—]\s+|\s*[–—]\s*")
_EMOJI = re.compile(
    "[\U0001f000-\U0001faff\U00002600-\U000027bf\U00002b00-\U00002bff\U00002190-\U000021ff\ufe0e\ufe0f\u200d\u20e3\U000e0020-\U000e007f]+"
)
_ORIGINAL_SOUND = re.compile(
    r"^\s*(original sound|som original|son original|sonido original|suono originale|originalton|"
    r"оригинальный звук|оригінальний звук|oryginalny dźwięk|オリジナル楽曲|오리지널 사운드|原声|orijinal ses|suara asli)",
    re.IGNORECASE,
)
_COUNTERS = re.compile(r"^\s*[\d.,]+\s*[KMB]?\s*(?:views?|reactions?|likes?|comments?|shares?)\b", re.IGNORECASE)

SOCIAL = {"tiktok", "instagram", "x", "facebook", "threads", "snapchat", "pinterest", "telegram"}
MUSIC_SITES = {"soundcloud", "youtubemusic", "bandcamp", "mixcloud"}


def _squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).casefold()


def _shorten(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return (cut if len(cut) > limit // 2 else text[:limit]).rstrip(" ,.;:-–—") + "…"


def clean_caption(text: str, limit: int = 60) -> str:
    for line in (text or "").splitlines():
        line = re.sub(r"https?://\S+", " ", line)
        line = re.sub(r"[#@][\w.]+", " ", line)
        line = _EMOJI.sub(" ", line)
        line = re.sub(r"\s+", " ", line).strip(" -–—|·•.,:;'\"“”«»")
        if re.search(r"\w", line):
            return _shorten(line, limit)
    return ""


def clean_title(title: str) -> str:
    text = _NOISE_BRACKETS.sub(" ", title or "")
    previous = None
    while previous != text:
        previous, text = text, _NOISE_TAIL.sub("", text)
    return re.sub(r"\s+", " ", text).strip(" -–—|·•") or (title or "").strip()


def clean_channel(name: str) -> str:
    name = (name or "").strip()
    if name.endswith("VEVO"):
        name = re.sub(r"(?<=[a-zа-я])(?=[A-ZА-Я])", " ", name[:-4])
    name = re.sub(r"\s+-\s+Topic$", "", name)
    name = re.sub(r"\s*[|(\[]?\s*\bofficial\b(\s+(channel|music|artist channel))?\s*[)\]]?\s*$", "", name, flags=re.IGNORECASE)
    return _EMOJI.sub("", name).strip() or (name or "").strip()


def suggest(info: dict, platform: str) -> tuple[str, str]:
    title = (info.get("title") or "").strip()
    artists = info.get("artists") or ([info["artist"]] if info.get("artist") else [])
    artist = ", ".join(a.strip() for a in artists[:3] if a and a.strip())
    channel = clean_channel(info.get("channel") or info.get("uploader") or info.get("creator") or "")
    track = (info.get("track") or "").strip()

    if platform in SOCIAL:
        person = clean_channel(info.get("uploader") if platform == "instagram" else channel) or channel
        if person.startswith("http"):
            person = clean_channel(info.get("channel") or "")
        if track and not _ORIGINAL_SOUND.match(track):
            return clean_title(track), artist or person
        text = info.get("description") or ""
        if platform == "facebook":
            parts = [p for p in re.split(r"\s[|·]\s", title) if p.strip() and not _COUNTERS.match(p)]
            text = text or (parts[0] if parts else "")
        elif not text and not re.match(r"(video|post|reel|photo) by ", title, re.IGNORECASE):
            text = title
        return clean_caption(text) or (f"Sound by {person}" if person else "New song"), person

    if track and artist and platform != "soundcloud":
        return clean_title(track), artist

    musical = platform in MUSIC_SITES or "Music" in (info.get("categories") or []) or bool(_MUSICAL.search(title))
    name = clean_title(title)
    if musical:
        parts = _DASH.split(name, maxsplit=1)
        if len(parts) == 2 and all(p.strip() for p in parts):
            left, right = (p.strip(" \"'“”«»") for p in parts)
            if channel and _squash(channel) == _squash(right):
                left, right = right, left
            return right, left
    return name or "New song", artist or channel
