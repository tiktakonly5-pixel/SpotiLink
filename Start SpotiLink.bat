@echo off
rem Starts SpotiLink. Sets it up the first time.
setlocal
title SpotiLink
cd /d "%~dp0"
set "PARTS=.venv\Scripts"

call :check
if not errorlevel 1 goto start

title Setting up SpotiLink
echo.
echo   SpotiLink is getting ready. This is only needed once and takes a few minutes.
echo.

"%PARTS%\python.exe" -c "import pip" >nul 2>nul
if not errorlevel 1 goto download

rem find Python
set "TEST=import sys; sys.exit(not (sys.version_info >= (3, 11) and sys.maxsize > 2**32))"
set "FOUND="
for %%P in ("py -3.15" "py -3.14" "py -3.13" "py -3.12" "py -3.11" "py -3" "python") do (
    if not defined FOUND %%~P -c "%TEST%" >nul 2>nul && set "FOUND=%%~P"
)
if not defined FOUND goto nopython

rem is the folder path too long?
%FOUND% -c "import os; name = 'x' * 148; open(name, 'w').close(); os.remove(name)" 2>nul
if errorlevel 1 goto noroom

echo   Making a place for the parts...
%FOUND% -m venv --clear .venv
if errorlevel 1 goto failed

:download
echo   Downloading the parts. A lot of text runs by, that is normal.
echo.
"%PARTS%\python.exe" -m pip install --disable-pip-version-check --prefer-binary -r requirements.txt
if errorlevel 1 goto failed
call :check
if errorlevel 1 goto failed
echo.
echo   All done. SpotiLink opens in a moment.

:start
start "" "%PARTS%\pythonw.exe" "%~dp0main.py"
exit /b 0

:nopython
echo   SpotiLink needs Python 3.11 or newer, and it is not on this computer yet.
echo.
echo   1. Get it from https://www.python.org/downloads/ and install it.
echo      If you see "Add python.exe to PATH", tick that box.
echo   2. Then double-click "%~nx0" again.
echo.
pause
exit /b 1

:noroom
echo   SpotiLink can't save its parts in this folder. Either the path to it is too
echo   long, or Windows protects it. Move the SpotiLink folder to another place,
echo   for example your desktop, and double-click "%~nx0" again.
echo.
pause
exit /b 1

:failed
echo.
echo   That did not work. SpotiLink needs the internet for this, and about 1 GB of
echo   free space. Double-click "%~nx0" to try again.
echo   If it keeps failing, delete the folder ".venv" first.
echo.
pause
exit /b 1

rem checks the setup and fixes the shortcut, using the Python code below
:check
if not exist "%PARTS%\python.exe" exit /b 1
"%PARTS%\python.exe" -c "import sys; exec(open(sys.argv[1]).read().split('#' * 30)[1])" "%~f0" 2>nul
exit /b %errorlevel%

##############################
import ctypes, importlib.metadata, os, re, struct, uuid

for line in open("requirements.txt", encoding="utf-8"):
    part = re.match(r"[\w.-]+", line)
    if part:
        importlib.metadata.version(part[0])  # fails if missing

here = os.getcwd()
shortcut, main = os.path.join(here, "SpotiLink.lnk"), os.path.join(here, "main.py")


def guid(text, extra=b""):
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le + extra, 16 + len(extra))


def call(thing, number, *values):
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    ctypes.CFUNCTYPE(ctypes.HRESULT)(table[number])(thing, *values)


def view(thing, name):
    result = ctypes.c_void_p()
    call(thing, 0, guid(name), ctypes.byref(result))
    return result


def make_shortcut():
    text, windows, link = ctypes.c_wchar_p, ctypes.OleDLL("ole32"), ctypes.c_void_p()
    windows.CoInitialize(None)
    windows.CoCreateInstance(guid("00021401-0000-0000-C000-000000000046"), None, 1, guid("000214F9-0000-0000-C000-000000000046"), ctypes.byref(link))
    call(link, 20, text(os.path.join(here, r".venv\Scripts\pythonw.exe")))
    call(link, 11, text(f'"{main}"'))
    call(link, 9, text(here))
    call(link, 7, text("Music from links"))
    call(link, 17, text(os.path.join(here, r"assets\app.ico")), 0)
    # same name as the app, so they share one taskbar button
    name = ctypes.create_unicode_buffer("SpotiLink.Player")
    store = view(link, "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")
    call(store, 6, guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3", struct.pack("<I", 5)), struct.pack("<HHHHQQ", 31, 0, 0, 0, ctypes.addressof(name), 0))
    call(store, 7)
    call(view(link, "0000010B-0000-0000-C000-000000000046"), 6, text(shortcut), 1)


try:
    if not os.path.exists(shortcut) or main.encode("utf-16-le") not in open(shortcut, "rb").read():
        make_shortcut()
except Exception:
    pass  # works without a shortcut too
