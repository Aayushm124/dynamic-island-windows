<div align="center">

<img src="island.ico" width="64" alt="">

# Dynamic Island for Windows

**The iPhone's Dynamic Island, rebuilt for your Windows laptop** - and then some.<br>
Live lyrics, music controls, search, Gemini AI, video calls with friends, seasonal themes and more,
in a little pill at the top of your screen.

[**Download for Windows**](../../releases/latest) · [User guide](docs/USER_GUIDE.md) · [Build from source](#build-from-source)

<img src="docs/demo.gif" width="760" alt="The island showing live lyrics and expanding into a music player">

</div>

---

## Features

| | |
|---|---|
| **Music, everywhere** | Works with Spotify, YouTube in Chrome/Edge and any app in Windows' media controls. Album art, progress bar you can drag, play/pause/skip. |
| **Circle to Search** | Click the search button on the Home page, circle anything on screen, then Ask Gemini or open it in Google Lens. |
| **Focus mode** | Right-click > Focus: 25 min, 50 min, custom or no timer. Notifications wait until you're done, and you earn bananas for Momo. |
| **Synced lyrics** | Karaoke-style lyrics right in the pill, with a glow that ripples to the beat. |
| **Search anything** | `Ctrl+Alt+Space`: apps, files, maths, websites, songs - even play a song on YouTube or Spotify without opening it. |
| **Gemini AI** | Ask anything from the island. It knows the song that's playing and what you copied: *"what does this song mean?"*, *"summarise what I copied"*. Live lyric translation into English or Hindi. |
| **Video calls & messages** | Call or message other Dynamic Island users with a friend code. Laptop to laptop, encrypted. |
| **Listen together** | Invite a friend and hear the same song at the same moment - on their Spotify or right in their island. Pause, skip and seek stay in sync. |
| **Send files to friends** | Up to 500 MB, laptop to laptop, straight into their Downloads and file shelf. |
| **Video in the island** | Leave a YouTube tab and the video keeps playing inside the island. |
| **Themes that follow the seasons** | Snow that settles on the clock (and a tiny snowplow that clears it), Diwali diyas and fireworks, Holi colours, monsoon rain, night stars. |
| **Earbuds battery** | Connect Bluetooth earbuds and see their battery, with low-battery warnings. |
| **Mirror** | Check how you look before a call - the camera is only on while it's open. |
| **Handy extras** | Weather, reminders ("remind me to call mom at 5pm"), Google Calendar alerts, timers, clipboard history, file shelf, download progress, volume & brightness bars. |

<p align="center">
  <img src="docs/themes.png" width="49%" alt="Seasonal themes">
  <img src="docs/features.png" width="49%" alt="Timers, downloads, clipboard and more">
</p>
<p align="center">
  <img src="docs/gemini.png" width="49%" alt="Gemini answering a question about the song">
  <img src="docs/calls.png" width="49%" alt="Calling and messaging a friend">
</p>
<p align="center">
  <img src="docs/together.png" width="60%" alt="Listen together and sending a file to a friend">
</p>

## Install

1. Download **DynamicIsland.exe** from the [latest release](../../releases/latest).
2. Double-click it. The island appears at the top of your screen.
3. Windows may say *"Windows protected your PC"* (the app isn't code-signed yet): click **More info → Run anyway**.
4. Want it every time you start your laptop? Right-click the island → **Start with Windows**.

Needs Windows 10 or 11 (64-bit). Nothing else to install.

## Keyboard shortcuts

| Shortcut | Does |
|---|---|
| `Ctrl+Alt+Space` | Search |
| `Ctrl+Alt+G` | Ask Gemini |
| `Ctrl+Alt+F` | Call or message a friend |
| `Ctrl+Alt+P` | Search songs |
| `Ctrl+Alt+V` | Clipboard history |
| `Ctrl+Alt+R` | Mirror |
| `Ctrl+Alt+Y` | Video in the island on/off |
| `Ctrl+Alt+I` | Show / hide the island |
| `Ctrl+Alt+O` | Keep it open |
| `Ctrl+Alt+]` / `[` | Lyrics sooner / later |

Change any of them: right-click the island → **Shortcuts…**  ·  Everything else is in the [user guide](docs/USER_GUIDE.md).

## Updates & announcements

- **Updates install themselves.** About once a day the island checks for a new release. When there is one,
  it shows *"Update available"* - one click downloads it, swaps it in and restarts. (Right-click → **Check for updates** to check now.)
- **News from the developer.** Short messages (like *"NO SPOILERS!!"*) can pop up in the island, once each.
  Turn them off: right-click → **Announcements from the developer**.

**Posting an announcement (maintainers):** edit [`announcements.json`](announcements.json) on GitHub, add a message with a
new `id`, and commit. Islands pick it up within a few hours:

```json
{ "id": "doomsday-no-spoilers", "title": "Doomsday is out!",
  "text": "Seen it already? NO SPOILERS for the rest of us!!",
  "start": "2026-12-17", "end": "2026-12-24" }
```
`start` / `end` (optional) limit the days it shows; `link` (optional, https) opens when it's clicked;
`min_version` / `max_version` (optional) target certain versions.

## Your privacy

- **No account, no tracking, no server of ours.** Settings stay on your PC in `%APPDATA%\DynamicIsland`.
- **Update and announcement checks** are plain downloads of this repository's public release info and `announcements.json` - nothing about you is sent.
- **Your own keys.** Gemini, Spotify and Google Calendar use keys/links *you* paste in; they are never inside the app or this repo.
- **Calls** go directly between laptops and are encrypted (WebRTC). A free [PeerJS](https://peerjs.com) server only introduces the two islands. You can turn calls & messages off completely.
- **Camera** is only on during a call or while Mirror is open.
- Free Gemini API keys: Google may use what you ask to improve its products - don't ask about anything private.

## Build from source

```bat
git clone https://github.com/Aayushm124/dynamic-island-windows
cd dynamic-island-windows
build_exe.bat
```

Needs Python 3.10+ ("Add Python to PATH" ticked). The app appears in `dist\DynamicIsland.exe`.
To run without building: `pip install -r requirements.txt` then `pythonw dynamic_island.py`
(`python dynamic_island.py --demo` plays a fake song so you can try the UI).

**Releases are built automatically:** publish a release on GitHub (tag like `v1.2.0`) and GitHub Actions
puts that version number into the app, builds `DynamicIsland.exe` on Windows and attaches it to the release.
Everyone's island then offers the update.

| File | What's in it |
|---|---|
| `dynamic_island.py` | The island: window, drawing, music, search, menus |
| `island_extras.py` | Themes and effects, weather, calendar, timers, downloads, volume |
| `island_circle.py` | Circle to Search: the freeze-and-circle screen, Gemini and Google Lens hand-off |
| `island_pet.py` | Momo the pet monkey: drawing, moods, hunger and bananas, hover card |
| `island_cricket.py` | Live cricket scores for the teams you follow (data: [SportScore](https://sportscore.com/)) |
| `island_notify.py` | Notifications from other apps (reads Windows' own notification list) and camera/mic dots |
| `island_remind.py` | Reminders: understands "remind me ... in 20 min / at 5pm / tomorrow", keeps them across restarts |
| `island_ai.py` | Gemini: questions, song context, lyric translation |
| `island_call.py` | Video calls and messages (PeerJS / WebRTC) |
| `island_video.py` | YouTube video inside the island |
| `island_devices.py` | Earbuds battery and Mirror |
| `island_update.py` | One-click updates and announcements |
| `island_together.py` | Listen together and sending files |
| `announcements.json` | Messages shown to every island |

## Contributing

Ideas, bug reports and pull requests are welcome - open an [issue](../../issues).
If something goes wrong, the log at `%APPDATA%\DynamicIsland\island_log.txt` helps a lot.

## Credits

Made by [Aayush Mishra](https://github.com/Aayushm124). Lyrics from [LRCLIB](https://lrclib.net),
weather from [Open-Meteo](https://open-meteo.com), calls with [PeerJS](https://peerjs.com) (MIT).
Not affiliated with Apple, Google or Spotify.

Released under the [MIT licence](LICENSE).
