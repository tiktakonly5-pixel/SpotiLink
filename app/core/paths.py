import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"

# set SPOTILINK_DATA to use another folder
DATA = Path(os.environ.get("SPOTILINK_DATA") or ROOT / "data")
COVERS = DATA / "covers"
TEMP = DATA / "temp"
CACHE = DATA / "cache"
DB_FILE = DATA / "library.db"
SETTINGS_FILE = DATA / "settings.json"
LOG_FILE = DATA / "spotilink.log"


def ensure_folders() -> None:
    for folder in (DATA, COVERS, TEMP, CACHE):
        folder.mkdir(parents=True, exist_ok=True)
