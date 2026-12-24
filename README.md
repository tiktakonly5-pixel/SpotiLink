# SpotiLink

A Spotify-style music player for Windows that works with links, no account needed. Paste a link to a video, a reel or a song, and its sound becomes a song in your library.

![Home](docs/home.png)

![Library](docs/library.png)

## Start

**The easy way:** get the ZIP from [Releases](https://github.com/tiktakonly5-pixel/SpotiLink/releases), unpack it and open **SpotiLink.exe**. Keep the whole folder together. Windows may warn you because the app isn't signed. Click **More info**, then **Run anyway**.

### With Python

You need Windows and [Python](https://www.python.org/downloads/) 3.11 or newer.

1. On GitHub, click **Code**, then **Download ZIP**, and unpack it.
2. Double-click **Start SpotiLink**. The first time, it downloads what SpotiLink needs, which takes a few minutes and about 1 GB of space.
3. After that, use **SpotiLink**, the shortcut with the green icon that appeared in the folder. You can copy it to your desktop.

If you move or rename the folder, double-click **Start SpotiLink** again. It repairs the shortcut in the folder. If you have a copy on your desktop, make a new one.

### With commands

If you have [Git](https://git-scm.com), open cmd and run:

```bat
git clone https://github.com/tiktakonly5-pixel/SpotiLink.git
cd SpotiLink
"Start SpotiLink.bat"
```

Or set it up yourself, without the start file:

```bat
git clone https://github.com/tiktakonly5-pixel/SpotiLink.git
cd SpotiLink
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main.py
```

## Save a song

1. Copy a link, for example from YouTube, TikTok, Instagram or SoundCloud.
2. Press **Ctrl + V** in SpotiLink, or paste it into the box at the top.
3. Choose a name, an artist and a cover. The cover can be the picture from the post, a drawn one, or a picture from your computer.
4. Click **Save**. The download already runs while you type.

A link to a playlist shows its songs, up to 200. Pick the ones you want and they become a playlist in SpotiLink.

Links from Spotify, Apple Music, Tidal, Deezer and Amazon Music don't work, because their sound is encrypted. Look for the same song on YouTube or SoundCloud.

## Your music files

Songs are saved as MP3 in the folder **SpotiLink** inside your Windows music folder. In **Settings**, under **Saving**, you can choose another folder, file type and quality. If you change the folder, SpotiLink asks whether your songs should move there too.

Right-click a song to edit its name and cover, find its file or delete it. Deleted songs go to the Recycle Bin.

## When a link doesn't work

- **Age-restricted or only for members:** open **Settings**, go to **Links** and choose your browser under **Use my browser login**. You have to be logged in to the site in that browser. Close the browser completely if SpotiLink can't read the login. Firefox works best.
- **A whole site stopped working:** open **Settings**, go to **Links** and click **Update** next to **Downloader**. Sites change often, and an update usually fixes it.

## Shortcuts

| Keys | What they do |
| --- | --- |
| Space | Play or pause |
| Ctrl + V | Save a copied link |
| Ctrl + F | Search your songs |
| Ctrl + Right, Ctrl + Left | Next song, previous song |
| Ctrl + Up, Ctrl + Down | Louder, quieter |
| Ctrl + Enter | Full view |
| Ctrl + N | New playlist |
| Alt + Left, Alt + Right | Back, forward |

## What's in this folder

- **data** holds your library, playlists, covers and settings. For a backup, copy it together with your music folder. With the .exe, it's in `%LOCALAPPDATA%\SpotiLink` instead.
- **data\spotilink.log** has the details when something goes wrong.
- **.venv** holds the parts SpotiLink downloaded for itself. If you delete it, **Start SpotiLink** gets them again.

## Build the .exe

```bat
.venv\Scripts\python -m pip install pyinstaller
.venv\Scripts\python -m PyInstaller SpotiLink.spec
```

It ends up in `dist\SpotiLink`.

## Please note

Only save sounds you are allowed to save. Many sites don't allow downloads in their terms, and most music is protected by copyright.

SpotiLink is not connected to Spotify or any of the sites it works with. Their names and logos belong to their owners.

## License

The code is under the [MIT license](LICENSE). The icons are from [Lucide](https://lucide.dev) ([license](assets/icons/LICENSE.txt)), the font is [Manrope](https://github.com/sharanda/manrope) ([license](assets/fonts/OFL.txt)), and downloads are done by [yt-dlp](https://github.com/yt-dlp/yt-dlp). [What's inside the .exe](THIRD-PARTY.md)
