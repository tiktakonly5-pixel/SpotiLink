# pyinstaller SpotiLink.spec
import importlib.metadata
import sys
from pathlib import Path

from deno import find_deno_bin
from PyInstaller.utils.hooks import collect_all, copy_metadata
from PyInstaller.utils.win32 import versioninfo as v

sys.path.insert(0, SPECPATH)
from app import __version__

datas, binaries, hidden = [("assets", "assets")], [(find_deno_bin(), "bin")], []
for name in ("yt_dlp", "yt_dlp_ejs", "curl_cffi", "imageio_ffmpeg", "winrt"):
    a, b, c = collect_all(name)
    datas += a
    binaries += b
    hidden += c
datas += copy_metadata("yt-dlp") + [("licenses", "licenses")]

# license files of everything inside
for dist in importlib.metadata.distributions():
    if dist.name in ("pip", "PySide6_WebEngine", "PySide6_Pdf"):
        continue
    for file in dist.files or []:
        if ".dist-info" in str(file) and file.name.lower().startswith(("license", "copying", "notice")):
            datas.append((str(dist.locate_file(file)), f"licenses/{dist.name}"))

# a newer yt-dlp may need any part of Python
skip = {"_tkinter", "antigravity", "idlelib", "lib2to3", "test", "this", "tkinter", "turtle", "turtledemo", "ensurepip"}
standard = [name for name in sys.stdlib_module_names if name not in skip]

app = Analysis(["main.py"], datas=datas, binaries=binaries, hiddenimports=hidden, excludes=["tkinter"])
worker = Analysis(["worker.py"], hiddenimports=hidden + standard + ["xml.etree.ElementTree", "email.mime.text", "http.cookiejar", "http.server", "concurrent.futures", "logging.handlers"], excludes=["tkinter", "PySide6"])

numbers = tuple(int(n) for n in __version__.split(".")) + (0,)
about = v.VSVersionInfo(
    ffi=v.FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[
        v.StringFileInfo([v.StringTable("040904B0", [v.StringStruct("FileDescription", "SpotiLink"), v.StringStruct("ProductName", "SpotiLink"), v.StringStruct("ProductVersion", __version__), v.StringStruct("FileVersion", __version__)])]),
        v.VarFileInfo([v.VarStruct("Translation", [1033, 1200])]),
    ],
)
utf8 = [("X utf8", None, "OPTION")]
window = EXE(PYZ(app.pure), app.scripts, utf8, exclude_binaries=True, name="SpotiLink", icon="assets/app.ico", console=False, version=about, upx=False)
helper = EXE(PYZ(worker.pure), worker.scripts, utf8, exclude_binaries=True, name="SpotiLink-worker", icon="assets/app.ico", console=True, version=about, upx=False)
COLLECT(window, helper, app.binaries, app.datas, worker.binaries, worker.datas, name="SpotiLink", upx=False)
