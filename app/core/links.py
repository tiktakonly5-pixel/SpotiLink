import re
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Platform:
    key: str
    name: str
    icon: str
    color: str
    hosts: tuple = ()


PLATFORMS = (
    Platform("youtubemusic", "YouTube Music", "youtubemusic", "#FF0033", ("music.youtube.com",)),
    Platform("youtube", "YouTube", "youtube", "#FF0033", ("youtube.com", "youtu.be", "youtube-nocookie.com")),
    Platform("tiktok", "TikTok", "tiktok", "#FFFFFF", ("tiktok.com",)),
    Platform("instagram", "Instagram", "instagram", "#FF3F7F", ("instagram.com", "instagr.am")),
    Platform("soundcloud", "SoundCloud", "soundcloud", "#FF5500", ("soundcloud.com",)),
    Platform("x", "X", "x", "#FFFFFF", ("x.com", "twitter.com")),
    Platform("facebook", "Facebook", "facebook", "#3B8CFF", ("facebook.com", "fb.watch", "fb.com")),
    Platform("reddit", "Reddit", "reddit", "#FF4500", ("reddit.com", "redd.it")),
    Platform("vimeo", "Vimeo", "vimeo", "#1AB7EA", ("vimeo.com",)),
    Platform("twitch", "Twitch", "twitch", "#A970FF", ("twitch.tv",)),
    Platform("bandcamp", "Bandcamp", "bandcamp", "#1DA0C3", ("bandcamp.com",)),
    Platform("pinterest", "Pinterest", "pinterest", "#FF2B3F", ("pinterest.com", "pin.it")),
    Platform("snapchat", "Snapchat", "snapchat", "#FFFC00", ("snapchat.com",)),
    Platform("threads", "Threads", "threads", "#FFFFFF", ("threads.net", "threads.com")),
    Platform("dailymotion", "Dailymotion", "dailymotion", "#3D8BFF", ("dailymotion.com", "dai.ly")),
    Platform("bilibili", "Bilibili", "bilibili", "#00A1D6", ("bilibili.com", "b23.tv")),
    Platform("kick", "Kick", "kick", "#53FC18", ("kick.com",)),
    Platform("mixcloud", "Mixcloud", "mixcloud", "#8A6BFF", ("mixcloud.com",)),
    Platform("tumblr", "Tumblr", "tumblr", "#5B84B1", ("tumblr.com",)),
    Platform("telegram", "Telegram", "telegram", "#26A5E4", ("t.me", "telegram.me")),
    Platform("vk", "VK", "vk", "#2787F5", ("vk.com", "vkvideo.ru")),
)
OTHER = Platform("web", "Web", "", "#B3B3B3")
BY_KEY = {p.key: p for p in PLATFORMS} | {OTHER.key: OTHER}

# encrypted, can't save from these
LOCKED = {
    "spotify.com": "Spotify",
    "spotify.link": "Spotify",
    "music.apple.com": "Apple Music",
    "tidal.com": "Tidal",
    "deezer.com": "Deezer",
    "music.amazon.com": "Amazon Music",
}

_WITH_SCHEME = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_BARE = re.compile(r"(?<![\w@.])(?:[\w-]+\.)+[a-z]{2,}/[^\s<>\"']+", re.IGNORECASE)


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _belongs(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def find_link(text: str) -> str | None:
    """No https:// is fine, but only for sites we know."""
    text = (text or "").strip()
    match = _WITH_SCHEME.search(text)
    if match:
        url = match.group().rstrip(".,;:!?)]}")
        host = _host(url)
        return url if "." in host and not host.endswith(".") else None
    match = _BARE.search(text)
    if match:
        url = "https://" + match.group().rstrip(".,;:!?)]}")
        if platform_for(url) is not OTHER or locked_service(url):
            return url
    return None


def platform_for(url: str) -> Platform:
    host = _host(url)
    for platform in PLATFORMS:
        if any(_belongs(host, domain) for domain in platform.hosts):
            return platform
    return OTHER


def platform_by_key(key: str) -> Platform:
    return BY_KEY.get(key, OTHER)


def locked_service(url: str) -> str | None:
    host = _host(url)
    return next((name for domain, name in LOCKED.items() if _belongs(host, domain)), None)
