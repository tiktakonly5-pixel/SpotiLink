import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"
EXE = getattr(sys, "frozen", False)

# set SPOTILINK_DATA to use another folder
DATA = Path(os.environ.get("SPOTILINK_DATA") or (Path(os.environ["LOCALAPPDATA"]) / "SpotiLink" if EXE else ROOT / "data"))
COVERS = DATA / "covers"
TEMP = DATA / "temp"
CACHE = DATA / "cache"
DB_FILE = DATA / "library.db"
SETTINGS_FILE = DATA / "settings.json"
LOG_FILE = DATA / "spotilink.log"


def ensure_folders() -> None:
    for folder in (DATA, COVERS, TEMP, CACHE):
        folder.mkdir(parents=True, exist_ok=True)


def helper(module: str, *args: str) -> tuple[str, list[str]]:
    """Command for a second process. The .exe has its own worker for this."""
    python = Path(sys.executable)
    if EXE:
        return str(python.with_name("SpotiLink-worker.exe")), list(args)
    # pythonw has no real stdin/stdout
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    return str(python), ["-X", "utf8", "-m", module, *args]
