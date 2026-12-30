#!/usr/bin/env python3
"""
Dynamic Island for Windows
==========================
A pill-shaped, always-on-top widget at the top-center of your screen,
inspired by the iPhone's Dynamic Island.

  * Compact   : clock + battery, or album art + LIVE SYNCED LYRICS while music plays
                (falls back to a visualizer when a song has no synced lyrics)
  * Hover     : springs open
                  - music : artwork, title, artist, current lyric, prev / play-pause / next
                  - idle  : big clock, date, battery, CPU and RAM
  * Alerts    : pops open briefly for charger plugged/unplugged, low battery, new song
  * Auto-hide : hides behind maximized or full-screen windows (browser F11, videos, games)
  * Shortcuts : Ctrl+Alt+I  show / hide the island
                Ctrl+Alt+O  keep it open / let it close
                Ctrl+Alt+]  lyrics sooner     Ctrl+Alt+[  lyrics later
  * Search    : Ctrl+Alt+Space (or double-click the island) - apps, files, maths, web,
                and songs ("play <song>", or just type a song while music is playing)
  * Spotify   : Ctrl+Alt+P searches Spotify inside the island and plays the song you pick
                (Premium; one-time "Connect Spotify…" from the tray menu)
  * Drag      : drag the island anywhere; it remembers the spot (drag near top-center to snap back)
  * Tray icon : same actions + "Start with Windows" and Quit (right-click the island too)

Install (Windows 10/11, Python 3.9+):
    pip install -r requirements.txt

Run without a console window:
    pythonw dynamic_island.py

Preview with fake music + lyrics (works on any OS):
    python dynamic_island.py --demo

Lyrics come from LRCLIB (https://lrclib.net), a free open lyrics database.
"""
import os
import re
import ast
import base64
import hashlib
import secrets
import urllib.error
from http.server import HTTPServer, BaseHTTPRequestHandler
import zlib
import subprocess
import webbrowser
import sys
import json
import time
import bisect
import calendar
import math
import random
import asyncio
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

import psutil
from PySide6.QtCore import (Qt, QTimer, QRect, QRectF, QPointF, QPoint, QSize, QEvent, QFileInfo, QMimeData, QUrl, Signal, QObject,
                            QVariantAnimation, QEasingCurve)
from PySide6.QtGui import (QConicalGradient, QDrag, QBrush, QActionGroup, QPalette, QPainter, QColor, QFont, QPainterPath, QPixmap, QImage,
                           QIcon, QAction, QFontMetrics, QPen, QGuiApplication,
                           QPolygonF, QLinearGradient, QTextDocument, QAbstractTextDocumentLayout, QTextCursor, QCursor)
from PySide6.QtWidgets import (QApplication, QWidget, QSystemTrayIcon, QMenu, QLineEdit,
                               QFileIconProvider)

IS_WINDOWS = sys.platform == "win32"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import island_extras as X  # noqa: E402  (themes, weather, volume, downloads, calendar, timer)
import island_video as V   # noqa: E402  (YouTube video inside the island)
import island_ai as AI     # noqa: E402  (Gemini: ask anything, song meaning, lyric translation)
import island_devices as D  # noqa: E402  (earbuds battery, camera mirror)
import island_call as CALL  # noqa: E402  (video calls + messages between island users)
import island_update as UPD  # noqa: E402  (updates + announcements from GitHub)
import island_remind as REM  # noqa: E402  ("remind me to ... at 5pm")
import island_notify as NOTE  # noqa: E402  (notifications from other apps, camera/mic dots)
import island_cricket as CRK  # noqa: E402  (live cricket scores for your teams)
import island_pet as PET  # noqa: E402  (Momo, the pet monkey)
import island_circle as CIRCLE  # noqa: E402  (Circle to Search)
import island_together as TOG  # noqa: E402  (listen together + send files to friends)

# Use Windows' own certificate check for HTTPS (Spotify, lyrics, YouTube). Python's
# built-in check fails on many PCs - e.g. when an antivirus scans secure connections.
try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    try:
        import ssl
        import certifi
        ssl._create_default_https_context = lambda *a, **k: ssl.create_default_context(cafile=certifi.where())
    except Exception:
        pass

# ─────────────────────────── Settings you can tweak ───────────────────────────
CLOCK_24H = False
TOP_MARGIN = 8                      # px from top of screen (default spot)
SNAP_DISTANCE = 40                  # drag within this many px of top-center to snap back

APP_VERSION = "1.1.0"               # set automatically from the release tag when GitHub builds the app

HOTKEY_TOGGLE = "ctrl+alt+i"        # show / hide the island
HOTKEY_EXPAND = "ctrl+alt+o"        # keep it open / let it close
HOTKEY_SEARCH = "ctrl+alt+space"    # search apps, files, maths and the web
HOTKEY_MUSIC = "ctrl+alt+p"         # search songs on Spotify and play them
HOTKEY_CLIP = "ctrl+alt+v"          # clipboard history
HOTKEY_VIDEO = "ctrl+alt+y"         # turn "video in island" on / off
HOTKEY_AI = "ctrl+alt+g"            # ask Gemini (knows the song playing and what you copied)
HOTKEY_MIRROR = "ctrl+alt+r"        # camera mirror in the island
HOTKEY_FRIENDS = "ctrl+alt+f"       # call or message a friend
MIRROR_MINUTES = 3                  # the mirror turns the camera off by itself after this long
# (all shortcuts can also be changed from the tray menu: Shortcuts…)
HOTKEY_LYRICS_SOONER = "ctrl+alt+]"  # lyrics running late?  press to bring them earlier
HOTKEY_LYRICS_LATER = "ctrl+alt+["   # lyrics running early? press to delay them

# Search also looks inside these folders (Desktop, Documents, Downloads, Pictures,
# Music, Videos and OneDrive are always included). Example: [r"E:\downloads 2.0"]
EXTRA_SEARCH_FOLDERS = []
USE_YOUTUBE_MUSIC = False           # True: songs open in music.youtube.com instead of youtube.com
SEARCH_WIDTH = 560

SHOW_LYRICS = True                  # synced lyrics in the pill while music plays
LYRICS_OFFSET = 0.5                 # seconds; raise if lyrics feel late, lower if early
                                    # (the shortcuts above change it live and remember it)

HIDE_WHEN_MAXIMIZED = False         # default for "hide behind maximized windows" (menu can change it)
HIDE_WHEN_FULLSCREEN = False        # default for "hide during full-screen apps" (menu can change it)

SIZE_COMPACT = QSize(180, 34)
SIZE_COMPACT_MEDIA = QSize(220, 34)
SIZE_COMPACT_LYRICS = QSize(400, 34)
LYRICS_PILL_MAX = 320                # widest the small pill gets for lyrics; longer lines scroll
SIZE_EXPANDED = QSize(400, 150)
SIZE_EXPANDED_LYRICS = QSize(420, 178)
SIZE_ALERT = QSize(320, 48)
SIZE_LEVEL = QSize(300, 40)          # volume / brightness bar
NOWPLAY_H = 44                       # now-playing strip on the Home page
SIZE_NOTIF_ALERT = QSize(440, 58)
SHELF_H = 62                         # file shelf strip under the expanded island
VIDEO_W, VIDEO_H = 480, 270          # YouTube player inside the island (16:9)
SIZE_VIDEO = QSize(VIDEO_W + 32, VIDEO_H + 14 + 40)

WEATHER_CITY = ""                    # e.g. "Bengaluru"; empty = detect from your internet connection
DOWNLOAD_FOLDERS = []                # extra folders your browser downloads to, e.g. [r"E:\downloads 2.0"]
GLOW_STYLES = [("off", "Off"), ("beat", "Beat pulse"), ("ripple", "Beat ripple (from the edges)"),
               ("ripple_art", "Beat ripple (from the artwork)"), ("steady", "Steady"),
               ("breathe", "Breathing"), ("rainbow", "Rainbow"), ("sweep", "Edge sweep")]
BEAT_SENSITIVITY = [(1.5, "Fewer beats"), (1.32, "Normal"), (1.18, "More beats")]
GLOW_COLORS = [("album", "Album colour"), ("theme", "Theme colour"), ("custom", "Pick a colour…")]
GLOW_STRENGTHS = [(0.6, "Soft"), (1.0, "Medium"), (1.6, "Strong")]
PREF_DEFAULTS = {"theme": "auto", "glass": False, "karaoke": True, "glow": True,
                 "glow_style": None, "glow_color": "album", "glow_custom": "#0A84FF",
                 "glow_strength": 1.0, "glow_always": False,
                 "hide_maximized": HIDE_WHEN_MAXIMIZED, "hide_fullscreen": HIDE_WHEN_FULLSCREEN,
                 "video_pip": False, "beat_sens": 1.32,
                 "battery_saver": True, "night_dim": True, "calendar_url": "",
                 "calls_on": True, "camera_name": "", "relay": None, "news_on": True, "news_seen": [],
                 "last_version": "", "update_skip": "", "my_code": "", "my_name": "", "friends": [],
                 "gemini_key": "", "ai_speed": "fast", "lyrics_translate": "off", "translate_to": "English",
                 "notif_on": True, "notif_apps": list(NOTE.DEFAULT_APPS), "notif_text": True,
                 "notif_sound": True, "notif_mute": {}, "notif_banner_asked": [], "privacy_dots": True,
                 "cricket_on": True, "cricket_teams": ["india"], "pet_on": True}
SIZE_MIRROR = QSize(380, 232)
SIZE_RING = QSize(430, 78)
SIZE_CALL, SIZE_CALL_BIG = QSize(512, 300), QSize(848, 492)
CALL_INSET = 8
AI_PANEL_MAX = 330                  # tallest the Gemini answer gets before it scrolls
TRANSLATE_LANGS = ["English", "Hindi"]
ALERT_MS = 2600                     # how long alerts stay open
COLLAPSE_DELAY_MS = 350             # delay before shrinking after mouse leaves
ANIM_MS = 520
BOUNCE = 0.9                        # spring overshoot (0 = none)

BG = QColor(0, 0, 0)
FG = QColor(245, 245, 247)
DIM = QColor(152, 152, 160)
GREEN = QColor(48, 209, 88)
RED = QColor(255, 69, 58)
YELLOW = QColor(255, 214, 10)
ORANGE = QColor(255, 159, 10)
PURPLE = QColor(191, 90, 242)
BLUE = QColor(10, 132, 255)
ICE = QColor(178, 210, 250)          # clock colour in winter, so the snow on it stands out
FONT_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Helvetica Neue", "Arial"]

# ───────────────────── Windows "Now Playing" API (optional) ────────────────────
MediaManager = None
try:  # modern pywinrt packages (Python 3.9 - 3.13+)
    from winrt.windows.media.control import (
        GlobalSystemMediaTransportControlsSessionManager as MediaManager)
    from winrt.windows.storage.streams import DataReader, Buffer, InputStreamOptions
except Exception:
    try:  # older all-in-one package
        from winsdk.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as MediaManager)
        from winsdk.windows.storage.streams import DataReader, Buffer, InputStreamOptions
    except Exception:
        MediaManager = None

PLAYING = 4  # GlobalSystemMediaTransportControlsSessionPlaybackStatus.PLAYING

# ─────────────────────────────── Win32 helpers ────────────────────────────────
_user32 = None
if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as wt

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT),
                    ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

    _user32 = ctypes.windll.user32
    _user32.GetForegroundWindow.restype = wt.HWND
    _user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    _user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    _user32.IsZoomed.argtypes = [wt.HWND]
    _user32.IsIconic.argtypes = [wt.HWND]
    _user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    _user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
    _user32.MonitorFromWindow.restype = wt.HMONITOR
    _user32.GetMonitorInfoW.argtypes = [wt.HMONITOR, ctypes.POINTER(_MONITORINFO)]
    _user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
    _user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
    _user32.SetForegroundWindow.argtypes = [wt.HWND]
    _user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, wt.UINT]
    _user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
    _kernel32 = ctypes.windll.kernel32

# Shell pop-ups (Start, taskbar, Alt-Tab, tray overflow…) shouldn't change anything.
_SHELL_KEEP = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow",
               "XamlExplorerHostIslandWindow", "MultitaskingViewFrame",
               "TopLevelWindowForOverflowXamlIsland", "NotifyIconOverflowWindow",
               "ForegroundStaging", "#32768"}
_DESKTOP = {"Progman", "WorkerW"}


def keep_on_top(hwnd):
    """Put the island back above every normal window (without stealing focus)."""
    if _user32 is None:
        return
    try:
        # HWND_TOPMOST, and SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOOWNERZORDER
        _user32.SetWindowPos(wt.HWND(hwnd), wt.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0200)
    except Exception:
        pass


def active_window_is_full(island_hwnd):
    """True  -> active window is maximized/full-screen on the island's monitor
       False -> it isn't (or the desktop is active)
       None  -> can't tell / shell pop-up: keep whatever we're doing now"""
    if _user32 is None:
        return None
    try:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wt.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return None                       # our own island / menu
        buf = ctypes.create_unicode_buffer(128)
        _user32.GetClassNameW(hwnd, buf, 128)
        cls = buf.value
        if cls in _SHELL_KEEP:
            return None
        if cls in _DESKTOP or _user32.IsIconic(hwnd):
            return False
        mon = _user32.MonitorFromWindow(hwnd, 2)
        if mon != _user32.MonitorFromWindow(wt.HWND(island_hwnd), 2):
            return False                      # it's on another screen
        if pref("hide_maximized") and _user32.IsZoomed(hwnd):
            return True
        if pref("hide_fullscreen"):
            r = wt.RECT()
            _user32.GetWindowRect(hwnd, ctypes.byref(r))
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            _user32.GetMonitorInfoW(mon, ctypes.byref(mi))
            m = mi.rcMonitor
            if r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom:
                return True
        return False
    except Exception:
        return None


# ───────────────────────────── Global hotkeys ─────────────────────────────────
_MODS = {"alt": 0x1, "ctrl": 0x2, "control": 0x2, "shift": 0x4, "win": 0x8}
_KEYS = {"space": 0x20, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
         "[": 0xDB, "]": 0xDD, "`": 0xC0, "-": 0xBD, "=": 0xBB, ",": 0xBC, ".": 0xBE, "/": 0xBF, ";": 0xBA}


def parse_hotkey(combo):
    mods, vk = 0, None
    for part in combo.lower().replace(" ", "").split("+"):
        if part in _MODS:
            mods |= _MODS[part]
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
        elif part in _KEYS:
            vk = _KEYS[part]
        elif re.fullmatch(r"f([1-9]|1[0-2])", part):
            vk = 0x6F + int(part[1:])
    return (mods, vk) if vk else None


def pretty_hotkey(combo):
    return "+".join(p.capitalize() if len(p) > 1 else p.upper() for p in combo.split("+"))


HOTKEY_LABELS = [("search", "Search"), ("ai", "Ask Gemini"), ("friends", "Call / message a friend"),
                 ("mirror", "Mirror"), ("music", "Search songs"),
                 ("clip", "Clipboard history"),
                 ("video", "Video in island on/off"),
                 ("toggle", "Show / hide island"),
                 ("expand", "Keep open / close"), ("sooner", "Lyrics sooner"), ("later", "Lyrics later")]


def default_hotkeys():
    return {"search": HOTKEY_SEARCH, "ai": HOTKEY_AI, "friends": HOTKEY_FRIENDS, "mirror": HOTKEY_MIRROR, "music": HOTKEY_MUSIC, "clip": HOTKEY_CLIP, "video": HOTKEY_VIDEO,
            "toggle": HOTKEY_TOGGLE,
            "expand": HOTKEY_EXPAND, "sooner": HOTKEY_LYRICS_SOONER, "later": HOTKEY_LYRICS_LATER}


def current_hotkeys():
    keys = default_hotkeys()
    saved = _settings.get("hotkeys") or {}
    keys.update({k: v for k, v in saved.items() if k in keys and isinstance(v, str)})
    return keys


def combo_from_sequence(seq):
    """QKeySequence -> 'ctrl+alt+p' (or '' if empty / unusable)."""
    from PySide6.QtGui import QKeySequence
    text = seq.toString(QKeySequence.SequenceFormat.PortableText).split(",")[0].strip()
    if not text:
        return ""
    parts = [x.strip().lower() for x in text.replace("++", "+plus").split("+") if x.strip()]
    parts = ["win" if x == "meta" else x for x in parts]
    combo = "+".join(parts)
    parsed = parse_hotkey(combo)
    return combo if parsed and parsed[0] else ""   # needs Ctrl / Alt / Shift / Win


class Hotkeys(QObject):
    """System-wide shortcuts via RegisterHotKey on a small message-loop thread."""
    pressed = Signal(str)
    failed = Signal(str)

    def __init__(self, combos):
        super().__init__()
        self.combos = combos  # {name: "ctrl+alt+i"}

    def start(self):
        self._tid = None
        if IS_WINDOWS:
            threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        """Unregister everything (used when shortcuts are changed)."""
        if IS_WINDOWS and self._tid:
            ctypes.windll.user32.PostThreadMessageW(self._tid, 0x0012, 0, 0)  # WM_QUIT

    def _run(self):
        self._tid = _kernel32.GetCurrentThreadId()
        ids = {}
        for i, (name, combo) in enumerate(self.combos.items(), start=1):
            parsed = parse_hotkey(combo)
            if parsed and _user32.RegisterHotKey(None, i, parsed[0] | 0x4000, parsed[1]):
                ids[i] = name
            else:
                self.failed.emit(combo)
        msg = wt.MSG()
        while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312 and msg.wParam in ids:  # WM_HOTKEY
                self.pressed.emit(ids[msg.wParam])
        for i in ids:
            _user32.UnregisterHotKey(None, i)


# ─────────────────────────────── Lyrics (LRCLIB) ──────────────────────────────
LRCLIB = "https://lrclib.net/api"
USER_AGENT = "DynamicIslandWindows/1.1 (personal desktop widget)"
_LRC_STAMP = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
_JUNK = re.compile(r"\s*[\(\[][^\)\]]*(official|video|audio|lyric|remaster|live|hd|4k|"
                   r"visuali[sz]er|explicit|full song|music video)[^\)\]]*[\)\]]", re.I)


def parse_lrc(text):
    out = []
    for raw in (text or "").splitlines():
        stamps = _LRC_STAMP.findall(raw)
        if not stamps:
            continue
        words = _LRC_STAMP.sub("", raw).strip()
        for m, s in stamps:
            out.append((int(m) * 60 + float(s), words))
    out.sort(key=lambda x: x[0])
    return out


def _clean_title(t):
    t = _JUNK.sub("", t or "")
    t = re.sub(r"\s+-\s+(\d{4}\s+)?(remaster|remastered|live|radio edit|single version|mono|stereo).*$",
               "", t, flags=re.I)
    t = re.sub(r"\s*[\(\[](feat|ft)\.?[^\)\]]*[\)\]]", "", t, flags=re.I)
    return t.strip()


def _clean_artist(a):
    a = re.sub(r"\s*(VEVO|- Topic|Official)$", "", a or "", flags=re.I)
    return a.split(",")[0].strip()


def _http_json(path, params):
    url = f"{LRCLIB}/{path}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read().decode("utf-8"))


class LyricsOffline(Exception):
    """The lyrics site couldn't be reached at all (not the same as 'no lyrics for this song')."""


def fetch_lyrics(title, artist, album="", duration=0):
    """Returns [(seconds, line), ...] or [] if no synced lyrics were found.
    Raises LyricsOffline if lrclib.net couldn't be reached at all."""
    reached, last_err = False, None

    def ask(path, params):
        nonlocal reached, last_err
        try:
            res = _http_json(path, params)
            reached = True
            return res
        except urllib.error.HTTPError:
            reached = True                      # the site answered (e.g. 404 = not found)
            raise
        except Exception as e:
            last_err = e
            raise
    t, a = _clean_title(title), _clean_artist(artist)
    if " - " in t and (not a or a.lower() not in t.lower().split(" - ")[1]):
        yt_artist, yt_title = t.split(" - ", 1)  # YouTube style "Artist - Song"
    else:
        yt_artist = yt_title = None

    # 1) exact match
    if a and t:
        params = {"track_name": t, "artist_name": a}
        if album:
            params["album_name"] = album
        if duration and 1 <= duration <= 3600:
            params["duration"] = int(round(duration))
        try:
            rec = ask("get", params)
            if rec.get("syncedLyrics"):
                return parse_lrc(rec["syncedLyrics"])
        except Exception:
            pass

    # 2) searches, closest duration wins
    attempts = []
    if a:
        attempts.append({"track_name": t, "artist_name": a})
    if yt_title:
        attempts.append({"track_name": _clean_title(yt_title), "artist_name": yt_artist.strip()})
    attempts.append({"q": f"{a} {t}".strip()})
    for params in attempts:
        try:
            results = ask("search", params)
        except Exception:
            continue
        synced = [r for r in results if r.get("syncedLyrics")]
        if not synced:
            continue
        if duration:
            synced.sort(key=lambda r: abs((r.get("duration") or 0) - duration))
        return parse_lrc(synced[0]["syncedLyrics"])
    if not reached:
        raise LyricsOffline(repr(last_err))
    return []


_OLD_SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0] or __file__)),
                                  "island_settings.json")
DATA_DIR = (os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "DynamicIsland")
            if IS_WINDOWS else os.path.join(os.path.expanduser("~"), ".dynamic_island"))
SETTINGS_FILE = os.path.join(DATA_DIR, "island_settings.json")
LOG_FILE = os.path.join(DATA_DIR, "island_log.txt")


def log(msg):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 200_000:
            os.replace(LOG_FILE, LOG_FILE + ".old")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}\n")
    except Exception:
        pass


_settings = {}


def load_settings():
    global LYRICS_OFFSET, _settings
    path = SETTINGS_FILE
    if not os.path.exists(path) and os.path.exists(_OLD_SETTINGS_FILE):
        path = _OLD_SETTINGS_FILE                    # carry over settings from older versions
    try:
        with open(path, "r", encoding="utf-8") as f:
            _settings = json.load(f) or {}
        LYRICS_OFFSET = float(_settings.get("lyrics_offset", LYRICS_OFFSET))
    except Exception:
        _settings = {}


def save_settings(**changes):
    _settings.update(changes)
    _settings["lyrics_offset"] = round(LYRICS_OFFSET, 2)
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(_settings, f)
    except Exception as e:
        log(f"could not save settings: {e}")


# ─────────────────────────────────── Search ───────────────────────────────────
_APP_NOISE = re.compile(r"uninstall|readme|release notes|license|documentation|website|help$", re.I)
_SKIP_DIRS = {"node_modules", ".git", "__pycache__", "AppData", "$RECYCLE.BIN", ".venv", "venv",
              "site-packages", "System Volume Information"}
MAX_FILES = 120000
MAX_DEPTH = 7
_NO_WINDOW = 0x08000000


def load_apps(demo=False):
    """[(lowercase name, name, launch target)] for every app in the Start menu."""
    if demo or not IS_WINDOWS:
        names = ["Google Chrome", "Spotify", "Visual Studio Code", "WhatsApp", "Settings",
                 "Calculator", "File Explorer", "Microsoft Word", "Steam", "Discord", "Notepad"]
        return [(n.lower(), n, n) for n in names]
    apps = {}
    try:  # every Start-menu app, including Store apps like Settings and Calculator
        cmd = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                             capture_output=True, timeout=40, creationflags=_NO_WINDOW).stdout
        data = json.loads(out.decode("utf-8", "replace") or "[]")
        for a in ([data] if isinstance(data, dict) else data):
            name, aid = a.get("Name"), a.get("AppID")
            if name and aid and not _APP_NOISE.search(name):
                apps.setdefault(name.lower(), (name, "shell:AppsFolder\\" + aid))
    except Exception:
        pass
    if not apps:  # fallback: Start-menu shortcuts
        for root in (os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
                     os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs")):
            for dp, _, fs in os.walk(root):
                for f in fs:
                    if f.lower().endswith((".lnk", ".url", ".appref-ms")):
                        name = os.path.splitext(f)[0]
                        if not _APP_NOISE.search(name):
                            apps.setdefault(name.lower(), (name, os.path.join(dp, f)))
    return [(k, n, t) for k, (n, t) in apps.items()]


def search_roots():
    home = os.path.expanduser("~")
    roots = [os.path.join(home, d) for d in ("Desktop", "Documents", "Downloads", "Pictures",
                                             "Music", "Videos", "OneDrive")]
    roots += list(EXTRA_SEARCH_FOLDERS)
    seen, out = [], []
    for r in roots:
        r = os.path.abspath(r)
        key = os.path.normcase(r)
        if os.path.isdir(r) and not any(key == s or key.startswith(s + os.sep) for s in seen):
            seen.append(key)
            out.append(r)
    return out


def build_file_index():
    """[(lowercase name, name, full path)] for files and folders in your main folders."""
    out = []
    for root in search_roots():
        base = root.rstrip(os.sep).count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            depth = dirpath.count(os.sep) - base
            dirnames[:] = ([d for d in dirnames if d not in _SKIP_DIRS and not d.startswith(".")]
                           if depth < MAX_DEPTH else [])
            for name in dirnames + filenames:
                if not name.startswith(("~$", ".")) and name.lower() != "desktop.ini":
                    out.append((name.lower(), name, os.path.join(dirpath, name)))
            if len(out) >= MAX_FILES:
                return out
    return out


def score_name(low, q):
    if low == q:
        return 100
    if low.startswith(q):
        return 90 - min(len(low), 60) * 0.1
    words = [w for w in re.split(r"[\s\-_.()]+", low) if w]
    if any(w.startswith(q) for w in words):
        return 75
    if len(q) > 1 and "".join(w[0] for w in words).startswith(q):
        return 70                                   # "vsc" -> Visual Studio Code
    if q in low:
        return 60
    it = iter(low)
    return 30 if len(q) > 2 and all(c in it for c in q) else 0


_CALC_OK = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Add, ast.Sub, ast.Mult,
            ast.Div, ast.Pow, ast.Mod, ast.FloorDiv, ast.USub, ast.UAdd)


def calc(q):
    """'12*7+3' -> '87'. Returns None if it isn't a sum."""
    q = q.strip().rstrip("=")
    if not re.fullmatch(r"[\d\s.,+\-*/()%^x×÷]+", q) or not re.search(r"[\d)]\s*[-+*/%^x×÷]\s*[\d(.]", q):
        return None
    expr = re.sub(r"(?<=[\d)])\s*[x×]\s*(?=[\d(])", "*", q).replace("÷", "/").replace("^", "**").replace(",", "")
    try:
        tree = ast.parse(expr, mode="eval")
        for node in ast.walk(tree):
            if not isinstance(node, _CALC_OK):
                return None
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
                if not isinstance(node.right, ast.Constant) or abs(node.right.value) > 64:
                    return None
        val = eval(compile(tree, "<calc>", "eval"), {"__builtins__": {}})
    except Exception:
        return None
    if isinstance(val, float):
        if val.is_integer() and abs(val) < 1e15:
            return f"{int(val):,}"
        return f"{val:,.10g}"
    return f"{val:,}"


def _short_path(path):
    home = os.path.expanduser("~")
    if path.lower().startswith(home.lower()):
        path = "~" + path[len(home):]
    return path if len(path) <= 52 else "…" + path[-51:]


class SearchProvider:
    def __init__(self, demo=False):
        self.apps, self.files, self.demo = [], [], demo
        threading.Thread(target=self._index_loop, daemon=True).start()

    def _index_loop(self):
        while True:
            try:
                self.apps = load_apps(self.demo)
            except Exception:
                pass
            try:
                self.files = build_file_index()
            except Exception:
                pass
            time.sleep(15 * 60)  # refresh every 15 minutes

    def has_app(self, word):
        return any(word in low for low, _, _ in self.apps)

    def query(self, q, limit=7, playing=False, player="", spotify=False):
        q = q.strip()
        if not q:
            return []
        ql = q.lower()
        out = []

        # songs: "play <song>" anywhere, or any text while music is already playing
        wants_song = ql.startswith("play ") and len(ql) > 5
        song = q[5:].strip() if wants_song else q
        music = []
        if (wants_song or playing) and calc(q) is None:
            yt = {"kind": "yt", "title": f'Play "{song}"', "target": song,
                  "sub": "YouTube Music · top result" if USE_YOUTUBE_MUSIC else "YouTube · plays the top result"}
            sp = {"kind": "spotify", "title": f'Find "{song}" on Spotify', "target": song,
                  "sub": "Spotify app" if self.has_app("spotify") else "Spotify web player"}
            music = [yt] if spotify else ([sp, yt] if "spotify" in (player or "").lower() else [yt, sp])
            if wants_song:
                out += music
                music = []
        c = calc(q)
        if c is not None:
            out.append({"kind": "calc", "title": c, "sub": f"{q.rstrip('=')} =   ·   Enter to copy", "value": c})
        scored = []
        for low, name, target in self.apps:
            sc = score_name(low, ql)
            if sc:
                scored.append((sc + 8, "app", name, target))
        hits = 0
        word = re.compile(r"(^|[\s\-_.])" + re.escape(ql))
        for low, name, path in self.files:
            if ql in low:
                sc = 90 if low.startswith(ql) else 75 if word.search(low) else 55
                scored.append((sc - min(len(low), 80) * 0.05, "file", name, path))
                hits += 1
                if hits > 400:
                    break
        scored.sort(key=lambda x: -x[0])
        apps = [x for x in scored if x[1] == "app"][:5]
        files = [x for x in scored if x[1] == "file"][:5]
        merged = sorted(apps + files, key=lambda x: -x[0])[:max(0, limit - len(out) - 1 - len(music))]
        found = [{"kind": kind, "title": name, "target": target,
                  "sub": "Application" if kind == "app" else _short_path(os.path.dirname(target))}
                 for _, kind, name, target in merged]
        if music:  # music playing: one strong match first, then song options
            strong = found[:1] if merged and merged[0][0] >= 80 else []
            out += strong + music + found[len(strong):]
        else:
            out += found
        if re.fullmatch(r"(https?://)?[\w\-]+(\.[\w\-]+)+(/\S*)?", q) and not re.fullmatch(r"[\d.]+", q):
            out.append({"kind": "url", "title": f"Open {q}", "sub": "Website",
                        "target": q if "://" in q else "https://" + q})
        else:
            out.append({"kind": "web", "title": f'Search the web for "{q}"', "sub": "Google", "target": q})
        return out


_BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def youtube_first_video(q):
    """Video id of the top YouTube result for q (skips ads), or None."""
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(q)
    req = urllib.request.Request(url, headers={"User-Agent": _BROWSER_UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=6) as r:
        html = r.read().decode("utf-8", "ignore")
    m = (re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', html)
         or re.search(r'"videoId":"([\w-]{11})"', html))
    return m.group(1) if m else None


def play_on_youtube(q):
    def run():
        vid = None
        try:
            vid = youtube_first_video(q)
        except Exception:
            pass
        host = "music.youtube.com" if USE_YOUTUBE_MUSIC else "www.youtube.com"
        if vid:
            webbrowser.open(f"https://{host}/watch?v={vid}")
        else:
            webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(q))
    threading.Thread(target=run, daemon=True).start()


def find_on_spotify(q, installed):
    if installed and IS_WINDOWS:
        try:
            os.startfile("spotify:search:" + urllib.parse.quote(q))
            return
        except Exception:
            pass
    webbrowser.open("https://open.spotify.com/search/" + urllib.parse.quote(q))


# ────────────────────────────── Spotify (Premium) ──────────────────────────────
SPOTIFY_REDIRECT_PORT = 8888        # register  http://127.0.0.1:8888/callback  in your Spotify app
SPOTIFY_SCOPES = "user-read-playback-state user-modify-playback-state"
SPOTIFY_DASHBOARD = "https://developer.spotify.com/dashboard"


def _b64url(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _mmss(ms):
    s = int((ms or 0) / 1000)
    return f"{s // 60}:{s % 60:02d}"


class _CallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.rstrip("/") == "/callback":
            self.server.result = urllib.parse.parse_qs(parsed.query)
            ok = "code" in self.server.result
            msg = ("Connected! You can close this tab and go back to your island."
                   if ok else "Spotify login was cancelled. You can close this tab.")
        else:
            msg = ""
        body = (f"<html><body style='background:#000;color:#fff;font-family:Segoe UI,Arial;"
                f"display:flex;height:90vh;align-items:center;justify-content:center;font-size:22px'>"
                f"{msg}</body></html>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class SpotifyClient(QObject):
    """Search Spotify and control playback in your Spotify app (Premium)."""
    search_done = Signal(int, object)      # query id, [track results]
    art_ready = Signal(str, bytes)         # image url, image bytes
    status = Signal(str, str, bool)        # title, detail, ok?

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._access, self._expires = None, 0.0
        self._art_seen = set()

    # settings
    def _cfg(self):
        return _settings.get("spotify") or {}

    def connected(self):
        c = self._cfg()
        return bool(c.get("client_id") and c.get("refresh_token"))

    def client_id(self):
        return self._cfg().get("client_id", "")

    def disconnect(self):
        save_settings(spotify={"client_id": self.client_id()})
        self._access = None
        self.status.emit("Spotify", "Disconnected", True)

    # login (Authorization Code + PKCE, no client secret needed)
    def connect(self, client_id):
        save_settings(spotify={"client_id": client_id})
        threading.Thread(target=self._auth_flow, args=(client_id,), daemon=True).start()

    def _auth_flow(self, client_id):
        verifier = _b64url(os.urandom(64))
        challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
        state = secrets.token_urlsafe(16)
        srv = None
        for port in (SPOTIFY_REDIRECT_PORT, 0):
            try:
                srv = HTTPServer(("127.0.0.1", port), _CallbackHandler)
                break
            except OSError:
                continue
        if srv is None:
            log("spotify: could not open a local port for login")
            self.status.emit("Spotify", "Couldn't start login", False)
            return

        redirect = f"http://127.0.0.1:{srv.server_address[1]}/callback"
        log(f"spotify: login started ({redirect})")
        srv.result, srv.timeout = None, 2
        webbrowser.open("https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
            "client_id": client_id, "response_type": "code", "redirect_uri": redirect,
            "state": state, "scope": SPOTIFY_SCOPES, "code_challenge_method": "S256",
            "code_challenge": challenge}))
        self.status.emit("Spotify", "Log in in your browser", True)
        deadline = time.time() + 300
        while srv.result is None and time.time() < deadline:
            srv.handle_request()
        srv.server_close()
        res = srv.result or {}
        if "code" not in res or res.get("state", [""])[0] != state:
            why = (res.get("error") or ["no reply from the browser within 5 minutes"])[0]
            log(f"spotify: login not completed ({why})")
            self.status.emit("Spotify", "Login not finished - try Connect again"
                             if why != "access_denied" else "You pressed Cancel on Spotify", False)
            return
        try:
            tok = self._token_request({"grant_type": "authorization_code", "code": res["code"][0],
                                       "redirect_uri": redirect, "client_id": client_id,
                                       "code_verifier": verifier})
        except Exception as e:
            log(f"spotify: token exchange failed: {e}")
            self.status.emit("Spotify", f"Login failed ({e})", False)
            return
        self._store(tok, client_id)
        log("spotify: connected")
        self.status.emit("Spotify", "Connected", True)

    def _token_request(self, form):
        req = urllib.request.Request("https://accounts.spotify.com/api/token",
                                     data=urllib.parse.urlencode(form).encode(),
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read().decode()).get("error_description") or str(e.code)
            except Exception:
                err = str(e.code)
            raise RuntimeError(err)

    def _store(self, tok, client_id):
        self._access = tok["access_token"]
        self._expires = time.time() + int(tok.get("expires_in", 3600)) - 60
        cfg = {"client_id": client_id,
               "refresh_token": tok.get("refresh_token") or self._cfg().get("refresh_token")}
        save_settings(spotify=cfg)

    def _token(self):
        with self._lock:
            if self._access and time.time() < self._expires:
                return self._access
            c = self._cfg()
            if not c.get("refresh_token"):
                raise RuntimeError("not connected")
            try:
                tok = self._token_request({"grant_type": "refresh_token",
                                           "refresh_token": c["refresh_token"],
                                           "client_id": c["client_id"]})
            except RuntimeError as e:
                log(f"spotify: refresh failed: {e}")
                save_settings(spotify={"client_id": c.get("client_id", "")})
                self.status.emit("Spotify", "Login expired - connect again", False)
                raise
            self._store(tok, c["client_id"])
            return self._access

    def _api(self, method, path, params=None, body=None, retry=True):
        url = "https://api.spotify.com/v1" + path + ("?" + urllib.parse.urlencode(params) if params else "")
        data = json.dumps(body).encode() if body is not None else (b"" if method in ("PUT", "POST") else None)
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": "Bearer " + self._token(), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                raw = r.read()
                try:
                    return r.status, (json.loads(raw) if raw.strip() else None)
                except ValueError:
                    return r.status, None            # some calls answer with plain text
        except urllib.error.HTTPError as e:
            if e.code == 401 and retry:
                self._access = None
                return self._api(method, path, params, body, retry=False)
            try:
                return e.code, json.loads(e.read() or b"null")
            except Exception:
                return e.code, None

    @staticmethod
    def _err(code, j):
        msg = ((j or {}).get("error") or {}).get("message") if isinstance(j, dict) else None
        if code == 403:
            return msg or "Spotify Premium is needed for this"
        if code == 429:
            return "Too many requests - try again in a moment"
        return msg or f"Spotify error {code}"

    # search
    def search(self, qid, q):
        threading.Thread(target=self._search, args=(qid, q), daemon=True).start()

    def _search(self, qid, q):
        try:
            code, j = self._api("GET", "/search", {"q": q, "type": "track", "limit": 6})
            if code != 200:
                log(f"spotify: search failed {code} {j}")
        except Exception as e:
            log(f"spotify: search error {e}")
            self.search_done.emit(qid, [])
            return
        tracks = []
        for it in ((j or {}).get("tracks") or {}).get("items") or []:
            if not it:
                continue
            imgs = (it.get("album") or {}).get("images") or []
            img = min(imgs, key=lambda i: i.get("width") or 9999)["url"] if imgs else None
            artists = ", ".join(a.get("name", "") for a in it.get("artists") or [])
            tracks.append({"kind": "sptrack", "title": it.get("name", ""), "target": it.get("uri"),
                           "sub": f"{artists}  ·  {_mmss(it.get('duration_ms'))}", "art": img})
        self.search_done.emit(qid, tracks)
        for t in tracks:
            url = t["art"]
            if url and url not in self._art_seen:
                self._art_seen.add(url)
                try:
                    with urllib.request.urlopen(url, timeout=6) as r:
                        self.art_ready.emit(url, r.read())
                except Exception:
                    pass

    # playback
    def _device(self, launch):
        code, j = self._api("GET", "/me/player/devices")
        devs = (j or {}).get("devices") or [] if code == 200 else []
        if not devs and launch and IS_WINDOWS:
            try:
                os.startfile("spotify:")            # open the Spotify app, then wait for it
            except Exception:
                return None
            for _ in range(20):
                time.sleep(0.75)
                code, j = self._api("GET", "/me/player/devices")
                devs = (j or {}).get("devices") or [] if code == 200 else []
                if devs:
                    break
        if not devs:
            return None
        pick = (next((d for d in devs if d.get("is_active")), None)
                or next((d for d in devs if d.get("type") == "Computer"), None) or devs[0])
        return pick.get("id")

    def play(self, uri, title=""):
        threading.Thread(target=self._play, args=(uri, title), daemon=True).start()

    def _play(self, uri, title):
        try:
            code, j = self._api("PUT", "/me/player/play", body={"uris": [uri]})
            if code == 404:  # nothing active: pick (or open) a Spotify device
                dev = self._device(launch=True)
                if not dev:
                    self.status.emit("Spotify", "Open the Spotify app first", False)
                    return
                code, j = self._api("PUT", "/me/player/play", {"device_id": dev}, {"uris": [uri]})
            if code not in (200, 202, 204):
                log(f"spotify: play failed {code} {j}")
                self.status.emit("Spotify", self._err(code, j), False)
        except Exception as e:
            log(f"spotify: play error {e}")
            self.status.emit("Spotify", str(e), False)

    # used by Listen together (blocking - call from a thread)
    def find_uri(self, title, artist):
        for q in (f'track:"{title}" artist:"{artist}"', f"{title} {artist}", title):
            code, j = self._api("GET", "/search", {"q": q, "type": "track", "limit": 1})
            items = (((j or {}).get("tracks") or {}).get("items") or []) if code == 200 else []
            if items and items[0]:
                return items[0].get("uri")
        return None

    def play_at(self, uri, pos):
        body = {"uris": [uri], "position_ms": int(max(0.0, pos) * 1000)}
        code, j = self._api("PUT", "/me/player/play", body=body)
        if code == 404:
            dev = self._device(launch=True)
            if dev:
                code, j = self._api("PUT", "/me/player/play", {"device_id": dev}, body)
        if code not in (200, 202, 204):
            log(f"spotify: play_at failed {code} {j}")

    def pause(self):
        try:
            self._api("PUT", "/me/player/pause")
        except Exception as e:
            log(f"spotify: pause error {e}")

    def resume(self):
        try:
            self._api("PUT", "/me/player/play")
        except Exception as e:
            log(f"spotify: resume error {e}")

    def now_uri(self):
        code, j = self._api("GET", "/me/player/currently-playing")
        item = (j or {}).get("item") if code == 200 else None
        return (item or {}).get("uri")

    def seek(self, seconds):
        def run():
            try:
                code, j = self._api("PUT", "/me/player/seek", {"position_ms": int(max(0, seconds) * 1000)})
                if code not in (200, 202, 204):
                    log(f"spotify: seek failed {code} {j}")
            except Exception as e:
                log(f"spotify: seek error {e}")
        threading.Thread(target=run, daemon=True).start()

    def queue(self, uri, title=""):
        threading.Thread(target=self._queue, args=(uri, title), daemon=True).start()

    def _queue(self, uri, title):
        try:
            code, j = self._api("POST", "/me/player/queue", {"uri": uri})
            if code == 404:
                dev = self._device(launch=False)
                if dev:
                    code, j = self._api("POST", "/me/player/queue", {"uri": uri, "device_id": dev})
            if code in (200, 202, 204):
                self.status.emit("Added to queue", title, True)
            else:
                self.status.emit("Spotify", self._err(code, j) if code != 404 else "Play something first", False)
        except Exception as e:
            self.status.emit("Spotify", str(e), False)


def open_path(path):
    if IS_WINDOWS:
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", path])


def open_folder(path):
    if IS_WINDOWS:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(path)])


def launch_app(target):
    if target.startswith("shell:"):
        subprocess.Popen(["explorer.exe", target])
    else:
        open_path(target)


def pref(key):
    return (_settings.get("prefs") or {}).get(key, PREF_DEFAULTS.get(key))


def glow_style():
    st = pref("glow_style")
    if st is None:                       # older settings only had an on/off switch
        st = "beat" if pref("glow") else "off"
    return st


def set_pref(key, value):
    prefs = dict(_settings.get("prefs") or {})
    prefs[key] = value
    save_settings(prefs=prefs)


def _ago(t):
    d = int(time.time() - t)
    if d < 60:
        return "just now"
    if d < 3600:
        return f"{d // 60} min ago"
    if d < 86400:
        return f"{d // 3600} h ago"
    return f"{d // 86400} d ago"


def font(px, weight=QFont.Weight.Normal):
    f = QFont()
    f.setFamilies(FONT_FAMILIES)
    f.setPixelSize(max(1, int(px)))
    f.setWeight(weight)
    return f


def rounded(rect, r):
    path = QPainterPath()
    path.addRoundedRect(rect, r, r)
    return path


def clock_text(now):
    if CLOCK_24H:
        return now.strftime("%H:%M")
    return f"{now.hour % 12 or 12}:{now.minute:02d}"


def _secs(v):
    if v is None:
        return 0.0
    if hasattr(v, "total_seconds"):
        return v.total_seconds()
    return float(v) / 1e7            # 100-ns ticks


def _epoch(v):
    """WinRT DateTime -> Unix seconds. Naive datetimes from WinRT are UTC."""
    if v is None:
        return None
    if hasattr(v, "timestamp"):
        if getattr(v, "tzinfo", None) is None:
            return calendar.timegm(v.timetuple()) + v.microsecond / 1e6
        return v.timestamp()
    return float(v) / 1e7 - 11644473600  # FILETIME ticks


def _report_age(lu, duration):
    """Seconds since the app last reported its position, or 0 if we can't trust it.
    Also tolerates the time-zone mix-ups some players / Python bindings produce."""
    if lu is None:
        return 0.0
    raw = time.time() - lu
    off = -time.timezone if time.localtime().tm_isdst == 0 else -time.altzone
    limit = (duration or 600) + 2
    for a in (raw, raw - off, raw + off):
        if 0 <= a <= limit:
            return a
    return 0.0


# ═══════════════════════════════ Media worker ═════════════════════════════════
class MediaWorker(QObject):
    """Polls Windows' system-wide 'now playing' session (Spotify, browsers,
    Media Player, etc.) on a background asyncio loop."""
    changed = Signal(object)  # dict | None

    def __init__(self):
        super().__init__()
        self.available = MediaManager is not None
        self._manager = None
        self._last_key = None
        self._thumb = None
        self._lyrics = None
        self._sig = None
        self._anchor_pos, self._anchor_t = 0.0, time.monotonic()
        if self.available:
            self._loop = asyncio.new_event_loop()
            threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._poll_forever())

    _OWN = (os.path.basename(sys.executable).lower(), "qtwebengine", "dynamicisland")

    async def _session(self, app=None):
        if self._manager is None:
            self._manager = await MediaManager.request_async()
        cur = self._manager.get_current_session()
        own = lambda x: any(o and o in (x.source_app_user_model_id or "").lower() for o in self._OWN)

        def playing(x):
            try:
                return int(x.get_playback_info().playback_status) == PLAYING
            except Exception:
                return False
        if app is None and cur is not None and not own(cur) and playing(cur):
            return cur        # Windows' "current" app is playing: use it
        try:
            sessions = list(self._manager.get_sessions())
        except Exception:
            return cur
        if app is not None:
            for x in sessions:
                if x.source_app_user_model_id == app:
                    return x
            return None
        others = [x for x in sessions if not own(x)]
        for x in others:     # otherwise whichever app really is playing (never the island's own player)
            if playing(x):
                return x
        if cur is not None and not own(cur):
            return cur
        return others[0] if others else None

    async def _read_thumb(self, ref):
        if ref is None:
            return None
        try:
            stream = await ref.open_read_async()
            size = int(stream.size)
            if size <= 0:
                return None
            buf = await stream.read_async(Buffer(size), size, InputStreamOptions.READ_AHEAD)
            reader = DataReader.from_buffer(buf)
            n = int(buf.length)
            data = bytearray(n)
            try:
                reader.read_bytes(data)          # pywinrt style
            except TypeError:
                data = bytearray(reader.read_bytes(n))  # older winsdk style
            return bytes(data)
        except Exception:
            return None

    async def _fetch_lyrics(self, key, title, artist, album, duration):
        for attempt, wait in enumerate((0, 15, 45, 120)):
            if wait:
                await asyncio.sleep(wait)
                if key != self._last_key:
                    return                          # the song changed meanwhile
            try:
                lines = await self._loop.run_in_executor(None, fetch_lyrics, title, artist, album, duration)
            except LyricsOffline as e:
                log(f"lyrics: can't reach lrclib.net for '{title}' (try {attempt + 1}/4): {e}")
                continue
            except Exception as e:
                log(f"lyrics: lookup failed for '{title}': {e!r}")
                lines = []
            if key == self._last_key:
                self._lyrics = lines
                if not lines:
                    log(f"lyrics: none found for '{title}' by '{artist}'")
            return
        if key == self._last_key:
            self._lyrics = []

    async def _poll_forever(self):
        while True:
            info = None
            try:
                s = await self._session()
                if s is not None:
                    props = await s.try_get_media_properties_async()
                    status = int(s.get_playback_info().playback_status)
                    playing = status in (PLAYING, 2)          # 2 = changing track
                    tl = s.get_timeline_properties()
                    dur = max(0.0, _secs(tl.end_time) - _secs(tl.start_time))
                    raw = _secs(tl.position)
                    key = (props.title, props.artist, s.source_app_user_model_id)

                    # Apps like Spotify only report the position when something happens
                    # (play, pause, seek). Anchor each new report and run our own clock.
                    sig = (key, round(raw, 2), playing)
                    if sig != self._sig:
                        self._sig = sig
                        age = _report_age(_epoch(tl.last_updated_time), dur) if playing else 0.0
                        self._anchor_pos, self._anchor_t = raw + age, time.monotonic()
                    pos = self._anchor_pos + ((time.monotonic() - self._anchor_t) if playing else 0.0)
                    if dur > 0:
                        pos = min(pos, dur)

                    if key != self._last_key:
                        self._last_key = key
                        self._lyrics = None
                        self._thumb = await self._read_thumb(props.thumbnail)
                        if SHOW_LYRICS and props.title:
                            self._loop.create_task(self._fetch_lyrics(
                                key, props.title, props.artist or "",
                                getattr(props, "album_title", "") or "", dur))
                    if props.title:
                        info = {"title": props.title, "artist": props.artist or "",
                                "playing": playing, "thumb": self._thumb, "key": key,
                                "pos": pos, "duration": dur, "timeline": dur > 0,
                                "lyrics": self._lyrics}
            except Exception:
                self._manager = None  # re-acquire on next poll
            self.changed.emit(info)
            await asyncio.sleep(0.5)

    def control(self, action, value=None, app=None):
        if not self.available:
            return

        async def go():
            try:
                s = await self._session(app)
                if s is None:
                    return
                if action == "toggle":
                    await s.try_toggle_play_pause_async()
                elif action == "pause":
                    await s.try_pause_async()
                elif action == "play":
                    await s.try_play_async()
                elif action == "seek":
                    await s.try_change_playback_position_async(int(float(value) * 10_000_000))
                elif action == "seek_play":
                    try:
                        await s.try_change_playback_position_async(int(float(value) * 10_000_000))
                    except Exception:
                        pass
                    await s.try_play_async()
                elif action == "next":
                    await s.try_skip_next_async()
                elif action == "prev":
                    await s.try_skip_previous_async()
            except Exception:
                pass

        asyncio.run_coroutine_threadsafe(go(), self._loop)


class DemoMedia(QObject):
    """Fake media source for previewing the UI on any OS (--demo)."""
    changed = Signal(object)
    SONGS = [("Midnight City", "M83"), ("Blinding Lights", "The Weeknd"),
             ("Kesariya", "Arijit Singh")]
    LYRICS = [(0.5, "This is a demo of synced lyrics"), (3.5, "Each line slides in on time"),
              (6.5, "Right inside your Dynamic Island"), (9.5, ""),
              (11, "Play a real song to see the magic")]

    def __init__(self):
        super().__init__()
        self.available = True
        self.i, self.playing = 0, True
        self.pos, self.t0 = 0.0, time.monotonic()
        QTimer.singleShot(1500, self._emit)
        t = QTimer(self)
        t.timeout.connect(self._emit)
        t.start(1000)

    def _thumb(self):
        from PySide6.QtCore import QBuffer, QByteArray
        img = QImage(120, 120, QImage.Format.Format_ARGB32)
        p = QPainter(img)
        g = QLinearGradient(0, 0, 120, 120)
        c = [(255, 64, 129), (124, 77, 255), (255, 145, 0)][self.i % 3]
        g.setColorAt(0, QColor(*c))
        g.setColorAt(1, QColor(20, 20, 60))
        p.fillRect(img.rect(), g)
        p.end()
        ba = QByteArray()
        b = QBuffer(ba)
        b.open(QBuffer.OpenModeFlag.WriteOnly)
        img.save(b, "PNG")
        return bytes(ba)

    def _emit(self):
        now = time.monotonic()
        if self.playing:
            self.pos = (self.pos + now - self.t0) % 14
        self.t0 = now
        t, a = self.SONGS[self.i % len(self.SONGS)]
        self.changed.emit({"title": t, "artist": a, "playing": self.playing,
                           "thumb": self._thumb(), "key": (t, a, "demo"), "pos": self.pos,
                           "duration": 14, "timeline": True, "lyrics": self.LYRICS})

    def control(self, action, value=None, app=None):
        if action in ("toggle", "pause"):
            self._emit()
            self.playing = False if action == "pause" else not self.playing
        elif action in ("next", "prev"):
            self.i += 1 if action == "next" else -1
            self.pos = 0
        elif action == "seek":
            self.pos = float(value)
        self._emit()


# ═══════════════════════════════ The island ═══════════════════════════════════
class Island(QWidget):
    def __init__(self, media):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.media = media
        media.changed.connect(self.on_media)
        self.m = None            # current media dict
        self.art = None          # QPixmap
        self.art_color = GREEN   # accent pulled from album art
        self.art_key = None

        self.mode = "compact"    # compact | expanded | alert
        self.alert = None        # (kind, title, sub, color)
        self.hovering = False
        self.pinned = False      # kept open with the hotkey
        self.buttons = {}
        self.pressed = None
        self.menu = None         # set by main()

        # position: None = default top-center; otherwise the top-center point you dragged to
        self.anchor = None
        a = _settings.get("anchor")
        if isinstance(a, list) and len(a) == 2 and QGuiApplication.screenAt(QPoint(*map(int, a))):
            self.anchor = QPoint(*map(int, a))
        self._drag_start = None
        self._anchor_start = None
        self.dragging = False

        # search
        self.search = None       # SearchProvider, set by main()
        self.spotify = None      # SpotifyClient, set by main()
        self.search_kind = "all"     # all | music | clip
        self.qid = 0
        self._pending_song = ""
        self._art = {}
        self._sp_timer = QTimer(self)
        self._sp_timer.setSingleShot(True)
        self._sp_timer.setInterval(260)
        self._sp_timer.timeout.connect(self._spotify_search)
        self.results, self.sel, self.result_rects = [], 0, []
        self._prev_fg = None
        self._search_was_hidden = False
        self._icons = {}
        self._icon_provider = QFileIconProvider()
        self.edit = QLineEdit(self)
        self.edit.hide()
        self.edit.setFrame(False)
        self.edit.setFont(font(17))
        self.edit.setPlaceholderText("Search apps, files, maths or the web")
        self.edit.setStyleSheet("QLineEdit{background:transparent;color:#F5F5F7;border:none;"
                                "selection-background-color:#0A84FF;}")
        pal = self.edit.palette()
        pal.setColor(QPalette.ColorRole.PlaceholderText, DIM)
        self.edit.setPalette(pal)
        self.edit.textChanged.connect(self._on_query)
        self.edit.installEventFilter(self)

        # visibility: auto (full-screen windows) + manual (hotkey)
        self._full = False
        self._full_pending, self._full_since = None, 0.0
        self.user_hidden = False
        self.force_show = False

        # playback position + lyrics
        self.pos_base, self.pos_stamp = 0.0, time.monotonic()
        self._lyr_src = None
        self.lyric_times = []
        self.line_idx = -2
        self.cur_line, self.prev_line = "", ""
        self.line_changed_at = 0.0

        self.bars = [0.3] * 4
        self.bar_targets = [0.5] * 4

        # extras: themes, glow, weather, volume, timer, clipboard, shelf, downloads, calendar
        self.fx = X.Effects()
        self._fx_last = time.monotonic()
        self.weather = None
        self.audio = X.AudioWatcher()
        self._vol_last = None
        self.level = 0.0
        self.level_info = None
        self._stop_seen = None
        self._user_toggle_at = -10.0
        # video in island
        self.vmode = False
        self.yt = None
        self._vwin = None
        self._video_ok = None
        self._vt_left = self._vt_back = None
        self._vfinder = V.VideoFinder(log)
        self._vfinder.found.connect(self._on_video_found)
        self._cal_announce = False
        self.beat = 0.0                  # flash that jumps to 1 on each beat and fades
        self.ripples = []                # [start time, strength] per beat
        self._beat_hist = []
        self._last_beat = 0.0
        self._prev_raw = 0.0
        self.alert_action = None
        self.timer = None
        self.focus = None                # a focus session: notifications wait, Momo studies
        self._focus_held = []
        self.clips = []
        self._ignore_clip = None
        self.shelf = [f for f in (_settings.get("shelf") or []) if os.path.exists(f)]
        self.drop_hover = False
        self._shelf_rects = []
        self._shelf_press = None
        self.events = []
        self._event_alerted = set()
        # Gemini
        self.ai = None                   # AI.Gemini, set by main()
        self.ai_hist = []                # [(role, text)] of this conversation
        self.ai_image = None             # PNG the conversation is about (Circle to Search)
        self._circle = None
        self.ai_text, self.ai_state, self.ai_rid = "", "idle", 0
        self.ai_scroll, self.ai_follow = 0.0, True
        self.ai_buttons = {}
        self._ai_doc, self._ai_doc_src = None, None
        self.ai_pulse = QTimer(self)
        self.ai_pulse.setInterval(40)
        self.ai_pulse.timeout.connect(self.update)
        self.tr = {"key": None, "lines": None, "status": "off"}   # lyric translation
        self.cur_tr = ""
        self._tr_cache = {}
        self._scrub = None               # 0..1 while you drag the song's progress bar
        # mirror + earbuds
        self.mirror = D.Mirror(lambda: pref("camera_name"))
        self.mirror.frame.connect(self._on_mirror_frame)
        self.mirror.failed.connect(self._on_mirror_failed)
        self.mirror_img, self.mirror_err, self._mirror_at = None, "", 0.0
        self.mirror_timer = QTimer(self)
        self.mirror_timer.setSingleShot(True)
        self.mirror_timer.timeout.connect(self.close_mirror)
        self.buds = None                 # (name, battery %) while earbuds are the sound output
        # calls + messages
        self.phone = None                # CALL.Phone, set by main()
        self.callst = None               # {"dir","code","name","state","known"} during a call
        self.call_big = False
        self.msg_to = None               # (code, name) while typing a message
        self.last_msgs = {}              # code -> (text, from_me, time)
        self._msg_queue = []
        self._later = []                 # alerts waiting until the island is free (updates, news)
        self.reminders = REM.Reminders(os.path.join(DATA_DIR, "reminders.json"), log)
        self._rem_rang = set()           # due reminders we've beeped for while the island was busy
        self.notifs = []                 # unread notifications from other apps, newest first
        self._notif_cur = None           # the one on screen
        self.privacy = {"camera": [], "mic": []}     # apps using the camera / microphone now
        self.cricket = None              # live match of a team you follow (island_cricket.summarize)
        self.pet = None                  # Momo's window (island_pet.PetWindow), set up in main()
        self.updater = self.news = None
        self.listen = None               # TOG.Listen
        self.files = None                # TOG.Files
        self._ext_lyrics, self._ext_thumbs = {}, {}
        self._host_uri_key = None
        self.update_info = None
        self._msg_id = 0
        self._ring_stop = threading.Event()
        self.ring_timer = QTimer(self)
        self.ring_timer.setSingleShot(True)
        self.ring_timer.timeout.connect(self._ring_missed)
        self._buds_warned = set()
        self._seek_rect = None
        self._seek_hold = None           # (target seconds, time) - ignore stale positions after a seek
        self.saver = False
        self._snow_done = False
        self._text_cache = {}
        self.line_t0, self.line_t1 = 0.0, 5.0
        self.downloads = X.DownloadWatcher(
            [os.path.join(os.path.expanduser("~"), "Downloads")] + list(DOWNLOAD_FOLDERS))
        self.dl_active = []
        self.setAcceptDrops(True)
        QGuiApplication.clipboard().dataChanged.connect(self._on_clipboard)
        self.vol_timer = QTimer(self)
        self.vol_timer.timeout.connect(self._poll_volume)
        self.vol_timer.start(150)

        self.batt = psutil.sensors_battery()
        self._plugged = self.batt.power_plugged if self.batt else None
        self._low_warned = False
        psutil.cpu_percent(None)
        self.cpu = 0.0
        self.ram = psutil.virtual_memory().percent

        # size animation
        self._from = QSize(SIZE_COMPACT)
        self._to = QSize(SIZE_COMPACT)
        self.fade = 1.0
        # expanded pages: Home (clock, weather, stats) above Music; scroll to switch
        self.page = "music"
        self._page_t = 1.0                       # 0 = Home on screen, 1 = Music
        self._page_anim = QVariantAnimation(self)
        self._page_anim.setDuration(300)
        self._page_anim.setEasingCurve(QEasingCurve(QEasingCurve.Type.OutCubic))
        self._page_anim.valueChanged.connect(self._on_page_anim)
        self._wheel_acc, self._wheel_at = 0.0, 0.0
        self._vol_flash = None                   # (volume, muted, when) after Ctrl+scroll
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(ANIM_MS)
        curve = QEasingCurve(QEasingCurve.Type.OutBack)
        curve.setOvershoot(BOUNCE)
        self._spring = curve                     # width and height spring separately (liquid feel)
        self.anim.setEasingCurve(QEasingCurve(QEasingCurve.Type.Linear))
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.valueChanged.connect(self._on_anim)
        self.anim.finished.connect(lambda: (self._place_video(), self._place_call()))

        self.collapse_timer = QTimer(self)
        self.collapse_timer.setSingleShot(True)
        self.collapse_timer.setInterval(COLLAPSE_DELAY_MS)
        self.collapse_timer.timeout.connect(self._collapse)

        self.alert_timer = QTimer(self)
        self.alert_timer.setSingleShot(True)
        self.alert_timer.timeout.connect(self._end_alert)

        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self.tick)
        self.tick_timer.start(1000)

        self.full_timer = QTimer(self)        # fast check so hiding feels instant
        self.full_timer.timeout.connect(self._fullscreen_check)
        self.full_timer.start(200)

        self.vis_timer = QTimer(self)
        self.vis_timer.timeout.connect(self.vis_tick)
        self.vis_timer.start(33)

        self._place(SIZE_COMPACT.width(), SIZE_COMPACT.height())

    # ── geometry & animation ──────────────────────────────────────────────
    def default_anchor(self):
        g = QGuiApplication.primaryScreen().geometry()
        return QPoint(g.x() + g.width() // 2, g.y() + TOP_MARGIN)

    def anchor_point(self):
        return QPoint(self.anchor) if self.anchor is not None else self.default_anchor()

    def _screen_for(self, pt):
        return (QGuiApplication.screenAt(pt) or QGuiApplication.screenAt(self.geometry().center())
                or QGuiApplication.primaryScreen())

    def _place(self, w, h):
        """Island grows out from its anchor (top-center point) and never leaves the screen."""
        a = self.anchor_point()
        g = self._screen_for(a).geometry()
        w, h = max(1, int(round(w))), max(1, int(round(h)))
        x = max(g.left(), min(a.x() - w // 2, g.right() - w + 1))
        y = max(g.top(), min(a.y(), g.bottom() - h + 1))
        self.setGeometry(x, y, w, h)
        self._place_video()
        self._place_call()
        self.update()

    def reset_position(self):
        self.anchor = None
        save_settings(anchor=None)
        self._place(self.width(), self.height())

    def playing(self):
        return bool(self.m and self.m.get("playing"))

    def has_lyrics(self):
        return bool(SHOW_LYRICS and self.m and self.m.get("lyrics") and self.m.get("timeline"))

    def cur_pos(self):
        if self.playing():
            return self.pos_base + (time.monotonic() - self.pos_stamp)
        return self.pos_base

    @property
    def music_only(self):
        return self.search_kind == "music"

    def target_size(self):
        if self.mode == "video":
            return SIZE_VIDEO
        if self.mode == "mirror":
            return SIZE_MIRROR
        if self.mode == "ring":
            return SIZE_RING
        if self.mode == "call":
            return SIZE_CALL_BIG if self.call_big else SIZE_CALL
        if self.mode == "search":
            if self.search_kind == "ai" and self.ai_hist:
                return QSize(SEARCH_WIDTH, int(54 + 30 + self._ai_view_h() + 44))
            n = len(self.results)
            return QSize(SEARCH_WIDTH, 64 + 46 * n if n else 54)
        if self.mode == "level":
            return SIZE_LEVEL
        if self.mode == "expanded":
            if self.m and not self._home_page():
                base = SIZE_EXPANDED_LYRICS if self.has_lyrics() else SIZE_EXPANDED
                if self.has_lyrics() and self._tr_under():
                    base = QSize(base.width(), base.height() + 20)
            else:
                extra_lines = sum(1 for x in (self._next_event() and not self.timer,
                                              self.notifs and not self.timer, self._in_use_text(),
                                              self.cricket and not self.timer) if x)
                base = QSize(SIZE_EXPANDED.width() + (20 if self.m else 0),
                             SIZE_EXPANDED.height() + 20 * extra_lines
                             + (NOWPLAY_H if self.m else 0))
            if self.shelf or self.drop_hover:
                base = QSize(base.width(), base.height() + SHELF_H)
            return base
        if self.mode == "notif":
            return self._notif_size()
        if self.mode == "alert" and self.alert and self.alert[0] == "notif":
            return SIZE_NOTIF_ALERT
        if self.mode == "alert":
            if self.alert and self.alert[0] not in ("music",) and self.alert[2]:
                kind, title, sub, _ = self.alert
                need = (59 + QFontMetrics(font(14, QFont.Weight.DemiBold)).horizontalAdvance(title) + 14
                        + QFontMetrics(font(13, QFont.Weight.DemiBold)).horizontalAdvance(sub) + 22)
                if not (self.batt and kind in ("charge", "battery", "low")):
                    return QSize(int(max(SIZE_ALERT.width(), min(560, need))), SIZE_ALERT.height())
            return SIZE_ALERT
        dots = self._dots_w() + self._cricket_w()
        if self.playing():
            extra = (self._timer_chip_width() if self.timer else 0) + dots
            if self.has_lyrics():
                tw = QFontMetrics(font(13, QFont.Weight.DemiBold)).horizontalAdvance(self.cur_line or "♪")
                w = max(SIZE_COMPACT_MEDIA.width(), min(LYRICS_PILL_MAX, 6 + 24 + 10 + tw + 22)) + extra
                return QSize(int(w), SIZE_COMPACT_LYRICS.height())
            return QSize(SIZE_COMPACT_MEDIA.width() + extra, SIZE_COMPACT_MEDIA.height())
        return QSize(self._compact_width() + dots, SIZE_COMPACT.height())

    def _right_item(self):
        """What the compact pill shows next to the battery: timer, download or weather."""
        if self.timer:
            return ("timer", X.fmt_duration(self._timer_value()), ORANGE)
        if self.dl_active:
            return ("download", X.human_size(sum(sz for _, sz in self.dl_active)), BLUE)
        if self.weather:
            return ("weather", f"{self.weather['temp']}°", FG)
        return None

    @staticmethod
    def _steady_width(fnt, text):
        """Width of text with all digits as 0, so a ticking number doesn't resize the pill."""
        return QFontMetrics(fnt).horizontalAdvance(re.sub(r"\d", "0", text))

    def _compact_width(self):
        item = self._right_item()
        w = SIZE_COMPACT.width()
        if item:
            w += 22 + self._steady_width(font(12.5, QFont.Weight.DemiBold), item[1])
        if self.fx.theme == "diwali":
            w += 18
        return w

    def animate(self, keep_fade=False):
        to = QSize(self.target_size())
        if to == self.size() and self.anim.state() != QVariantAnimation.State.Running:
            self._to = to
            self.update()
            return
        if to == self._to and self.anim.state() == QVariantAnimation.State.Running:
            return
        self.anim.stop()
        self._from, self._to = QSize(self.size()), to
        self._keep_fade = keep_fade
        if not keep_fade:
            self.fade = 0.0
        self.anim.start()

    def _on_anim(self, t):
        t = float(t)
        ew = self._spring.valueForProgress(t)
        eh = self._spring.valueForProgress(max(0.0, min(1.0, (t - 0.08) / 0.92)))   # height lags a bit
        w = self._from.width() + (self._to.width() - self._from.width()) * ew
        h = self._from.height() + (self._to.height() - self._from.height()) * eh
        self.fade = 1.0 if getattr(self, "_keep_fade", False) else max(0.0, min(1.0, (ew - 0.3) / 0.6))
        self._place(w, h)

    # ── state changes ─────────────────────────────────────────────────────
    def enterEvent(self, e):
        self.hovering = True
        if self.mode in ("search", "video", "mirror", "ring", "call"):
            return
        if self.mode == "alert" and self.alert and self.alert[0] == "notif" and self._notif_cur:
            self.alert_timer.stop()                  # hover a notification: open it up to read it all
            self.mode = "notif"
            self.animate()
            return
        if self.mode == "notif":
            self.alert_timer.stop()
            return
        if self.mode == "alert" and self.alert_action:
            # a clickable alert (install update, join, accept a file...): keep it while you aim for it
            self.alert_timer.stop()
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.update()
            return
        self.collapse_timer.stop()
        if self.mode != "expanded":
            self.alert_timer.stop()
            self._reset_page()
            self.mode = "expanded"
            self.animate()
            if self.fx.theme == "winter" or any(self.fx.pile):
                self.fx.shake()
            elif self.fx.drops:
                self.fx.wipe()

    def leaveEvent(self, e):
        self.hovering = False
        self.pressed = None
        self.unsetCursor()
        if self.mode == "alert" and self.alert_action:
            self.alert_timer.start(4000)        # you moved away: let it go after a moment
            self.update()
            return
        if self.mode == "notif":
            self.alert_timer.start(2500)
            return
        if self.mode != "search":
            self.collapse_timer.start()

    def _collapse(self):
        if self.dragging:
            return
        if not self.hovering and not self.pinned and self.mode == "expanded":
            self.mode = "compact"
            self.animate()

    def show_alert(self, kind, title, sub="", color=GREEN, ms=ALERT_MS, action=None):
        if self.mode in ("expanded", "search", "video", "mirror", "ring", "call", "notif") or not self.isVisible():
            return
        self.alert_action = action
        self.alert = (kind, title, sub, color)
        self.mode = "alert"
        self.animate()
        self.alert_timer.start(ms)

    def _end_alert(self):
        self.alert_action = None
        if self.mode in ("alert", "level", "notif"):
            self._notif_cur = None
            self.mode = "compact"
            self.animate()

    def on_media(self, info):
        ext = self.listen.external_info() if self.listen else None
        if ext:                                  # Listen together via YouTube: show the shared song
            info = self._external_media(ext)
        now = time.monotonic()
        if info and self.m and now - self._user_toggle_at < 2.0 and info["playing"] != self.m.get("playing") \
                and info.get("key") == self.m.get("key"):
            info = dict(info, playing=self.m["playing"])     # trust your click until the player catches up
        elif info and not info["playing"] and self.m and self.m.get("playing"):
            # players report "paused" for a split second when changing track or buffering
            if self._stop_seen is None:
                self._stop_seen = now
            if now - self._stop_seen < 1.6:
                info = dict(info, playing=True, pos=self.cur_pos())
        else:
            self._stop_seen = None
        if info and self._seek_hold and self.m and info.get("key") == self.m.get("key"):
            target, at = self._seek_hold
            if abs(info.get("pos", 0) - (target + (now - at if self.playing() else 0))) < 2.0 or now - at > 3.0:
                self._seek_hold = None           # the player has caught up
            else:
                info = dict(info, pos=self.cur_pos())    # player still reports the old spot
        prev = self.m
        was_playing, had_lyrics = self.playing(), self.has_lyrics()
        est = self.cur_pos()
        self.m = info
        if info:
            new_song = prev is None or prev.get("key") != info["key"]
            # keep our smooth local clock unless the app's position really moved
            if new_song or info["playing"] != was_playing or abs(est - info.get("pos", 0)) > 0.4:
                self.pos_base, self.pos_stamp = info.get("pos", 0.0), time.monotonic()
            if info.get("lyrics") is not self._lyr_src:
                self._lyr_src = info.get("lyrics")
                self.lyric_times = [t for t, _ in (self._lyr_src or [])]
                self.line_idx = -2
                self._tr_request()
            if new_song:
                self.cur_line = self.prev_line = ""
        if info and info["key"] != self.art_key:
            self.art_key = info["key"]
            self.art, self.art_color = None, GREEN
            if info.get("thumb"):
                img = QImage.fromData(info["thumb"])
                if not img.isNull():
                    self.art = QPixmap.fromImage(img)
                    avg = img.scaled(1, 1, Qt.AspectRatioMode.IgnoreAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation).pixelColor(0, 0)
                    h, s, l, _ = avg.getHslF()
                    self.art_color = QColor.fromHslF(max(h, 0.0), min(1.0, s * 1.3 + 0.2),
                                                     max(0.62, l))
            if info["playing"] and (prev is None or prev.get("key") != info["key"]):
                self.show_alert("music", info["title"], info["artist"], self.art_color)
                if self.fx.theme == "diwali":
                    QTimer.singleShot(250, lambda: self.fx.firework(2))
        if (self.playing() != was_playing or self.has_lyrics() != had_lyrics) \
                and self.mode in ("compact", "expanded"):
            self.animate()
        self.update()

    def tick(self):
        if self.listen and self.listen.role == "host":
            self._after_host_media()
        if self._msg_queue and self.mode == "compact" and self.isVisible():
            self._show_msg(*self._msg_queue.pop(0))
        elif self._later and self.mode == "compact" and self.isVisible():
            self._later.pop(0)()
        b = psutil.sensors_battery()
        self.batt = b
        if b:
            pct = f"{b.percent:.0f}%"
            if self._plugged is not None and b.power_plugged != self._plugged:
                if b.power_plugged:
                    self.show_alert("charge", "Charging", pct, GREEN)
                else:
                    self.show_alert("battery", "On battery", pct, FG)
            self._plugged = b.power_plugged
            if not b.power_plugged and b.percent <= 20 and not self._low_warned:
                self._low_warned = True
                self.show_alert("low", "Low battery", pct, RED)
            if b.power_plugged or b.percent > 25:
                self._low_warned = False
        self.cpu = psutil.cpu_percent(None)
        self.ram = psutil.virtual_memory().percent
        self._tick_extras()
        self.update()

    # ── visibility: auto-hide + hotkeys ───────────────────────────────────
    def _fullscreen_check(self):
        if self.mode == "search":
            return
        self._video_tick()
        if IS_WINDOWS:
            full = active_window_is_full(int(self.winId()))
            if full is not None:
                if not full and pref("hide_fullscreen"):
                    try:  # exclusive full-screen games / presentations
                        state = ctypes.c_int(0)
                        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
                        full = state.value in (3, 4)
                    except Exception:
                        pass
                now = time.monotonic()
                if full != self._full:
                    if self._full_pending != full:
                        self._full_pending, self._full_since = full, now
                    elif now - self._full_since >= 0.5:          # ignore brief popups / tooltips
                        self._full = full
                        self._full_pending = None
                        if not full:
                            self.force_show = False
                else:
                    self._full_pending = None
            # stay above other windows (taskbar clicks, other "always on top" apps can push it down)
            self._top_n = getattr(self, "_top_n", 0) + 1
            if self._top_n % 5 == 0 and self.isVisible() and not self.dragging:
                keep_on_top(int(self.winId()))
                self._raise_overlays()
        self._apply_visibility()

    def _apply_visibility(self):
        hidden = self.user_hidden or (self._full and not self.force_show)
        if hidden and self.isVisible():
            if self.vmode:
                self._video_close(resume=False)
            self.anim.stop()
            self.alert_timer.stop()
            self.collapse_timer.stop()
            self.mode, self.hovering, self.pressed, self.pinned = "compact", False, None, False
            self.drop_hover, self.level_info, self.alert_action = False, None, None
            self.edit.hide()
            self.results = []
            self._to = QSize(self.target_size())
            self.fade = 1.0
            self._place(self._to.width(), self._to.height())
            self.hide()
        elif not hidden and not self.isVisible():
            self.show()

    def toggle_visible(self):
        if self.isVisible():
            self.user_hidden, self.force_show = True, False
        else:
            self.user_hidden, self.force_show = False, self._full
        self._apply_visibility()

    def toggle_pinned(self):
        if self.mode == "search":
            self.close_search()
        if not self.isVisible():
            self.user_hidden, self.force_show = False, self._full
            self._apply_visibility()
        self.pinned = not self.pinned
        if self.pinned:
            self.alert_timer.stop()
            self._reset_page()
            self.mode = "expanded"
            self.animate()
        elif not self.hovering:
            self.mode = "compact"
            self.animate()

    def on_hotkey(self, name):
        if name == "toggle":
            self.toggle_visible()
        elif name == "expand":
            self.toggle_pinned()
        elif name == "search":
            self.toggle_search()
        elif name == "mirror":
            self.close_mirror() if self.mode == "mirror" else self.open_mirror()
        elif name == "friends":
            if self.mode == "search" and self.search_kind == "friends":
                self.close_search()
            else:
                self.open_friends()
        elif name == "ai":
            if self.mode == "search" and self.search_kind == "ai":
                self.close_search()
            else:
                self.open_search(kind="ai")
        elif name == "music":
            if self.mode == "search" and self.music_only:
                self.close_search()
            else:
                self.open_search(music=True)
        elif name == "video":
            on = not pref("video_pip")
            set_pref("video_pip", on)
            if not on and self.vmode:
                self._video_close(resume=True)
            self.show_alert("ok" if on else "error", "Video in island", "On" if on else "Off",
                            GREEN if on else RED, 1600)
            if on:
                self.video_feature_check()
        elif name == "clip":
            if self.mode == "search" and self.search_kind == "clip":
                self.close_search()
            else:
                self.open_search(kind="clip")
        elif name == "sooner":
            self.nudge_lyrics(+0.25)
        elif name == "later":
            self.nudge_lyrics(-0.25)

    def nudge_lyrics(self, delta):
        global LYRICS_OFFSET
        LYRICS_OFFSET = round(LYRICS_OFFSET + delta, 2)
        save_settings()
        self.line_idx = -2
        if self.mode == "expanded":
            return
        self.show_alert("sync", "Lyrics timing", f"{LYRICS_OFFSET:+.2f}s", self.art_color, 1300)

    # ── search ────────────────────────────────────────────────────────────
    def toggle_search(self):
        if self.mode == "search":
            self.close_search()
        else:
            self.open_search()

    def open_search(self, music=False, kind=None):
        if self.mode in ("ring", "call"):
            return
        if self.mode == "mirror":
            self.close_mirror(animate=False)
        kind = kind or ("music" if music else "all")
        if self.mode == "search":
            if kind != self.search_kind:
                self.search_kind = kind
                self._set_placeholder()
                self._on_query(self.edit.text())
            return
        self.search_kind = kind
        if IS_WINDOWS:
            fg = _user32.GetForegroundWindow()
            self._prev_fg = fg if fg and fg != int(self.winId()) else None
        self._search_was_hidden = not self.isVisible()
        if self._search_was_hidden:
            self.user_hidden, self.force_show = False, True
            self._apply_visibility()
        self.pinned = False
        self.alert_timer.stop()
        self.collapse_timer.stop()
        self.results, self.sel = [], 0
        self.mode = "search"
        self._set_placeholder()
        self.edit.blockSignals(True)
        self.edit.clear()
        self.edit.blockSignals(False)
        self._layout_edit()
        self.edit.show()
        if kind in ("clip", "ai", "friends", "msg", "notifs"):
            self._on_query("")
        self.animate()
        self._force_foreground()
        self.edit.setFocus()
        QTimer.singleShot(250, self._ensure_focus)

    def _set_placeholder(self):
        if self.search_kind == "friends":
            self.edit.setPlaceholderText("Call or message a friend…  (type a name or a friend code)")
        elif self.search_kind == "msg":
            self.edit.setPlaceholderText(f"Message {self.msg_to[1] if self.msg_to else ''}…  (Enter sends)")
        elif self.search_kind == "ai":
            self.edit.setPlaceholderText("Ask a follow-up…" if self.ai_hist else
                                         "Ask Gemini anything - it knows your song & what you copied")
        elif self.search_kind == "clip":
            self.edit.setPlaceholderText("Clipboard history - type to filter")
        elif self.search_kind == "notifs":
            self.edit.setPlaceholderText("Notifications  ·  Enter opens the app")
        elif self.music_only:
            self.edit.setPlaceholderText("Search songs on Spotify")
        elif self.playing():
            self.edit.setPlaceholderText("Type a song to play, or search anything")
        else:
            self.edit.setPlaceholderText("Search apps, files, maths or the web")

    def open_music_search(self):
        self.open_search(music=True)

    def _ensure_focus(self):
        if self.mode == "search" and not self.isActiveWindow():
            self._force_foreground()
            self.edit.setFocus()

    def _force_foreground(self):
        self.raise_()
        self.activateWindow()
        if IS_WINDOWS:
            try:
                hwnd = int(self.winId())
                fg = _user32.GetForegroundWindow()
                if fg and fg != hwnd:
                    me = _kernel32.GetCurrentThreadId()
                    other = _user32.GetWindowThreadProcessId(fg, None)
                    _user32.AttachThreadInput(me, other, True)
                    _user32.SetForegroundWindow(hwnd)
                    _user32.AttachThreadInput(me, other, False)
                else:
                    _user32.SetForegroundWindow(hwnd)
            except Exception:
                pass

    def close_search(self, restore=True):
        if self.mode != "search":
            return
        self.edit.clearFocus()
        self.edit.hide()
        self.results = []
        self.mode = "compact"
        self.search_kind = "all"
        self._ai_reset()
        self.animate()
        if restore and IS_WINDOWS and self._prev_fg:
            try:
                _user32.SetForegroundWindow(self._prev_fg)
            except Exception:
                pass
        self._prev_fg = None
        if self._search_was_hidden:
            self.user_hidden, self.force_show = True, False
            self._apply_visibility()
        else:
            self.force_show = self.force_show and self._full

    def _layout_edit(self):
        self.edit.setGeometry(48, 9, max(40, (self._to.width() if self.mode == "search" else self.width())
                                         - 48 - 18), 36)

    def resizeEvent(self, e):
        self._layout_edit()
        super().resizeEvent(e)

    def _spotify_ready(self):
        return bool(self.spotify and self.spotify.connected())

    def _on_query(self, text):
        self.qid += 1
        self._sp_timer.stop()
        t = text.strip()
        song = t[5:].strip() if t.lower().startswith("play ") else t
        self._pending_song = song
        sp = self._spotify_ready()
        if self.search_kind == "friends":
            self.results = self._friend_rows(t, full=True)
        elif self.search_kind == "msg":
            code = self.msg_to[0] if self.msg_to else ""
            last = self.last_msgs.get(code)
            self.results = [{"kind": "lastmsg", "title": (("You: " if last[1] else "") + last[0]) if last else
                             f"Say hi to {self.msg_to[1] if self.msg_to else ''}",
                             "sub": "Last message" if last else "Messages go straight to their island",
                             "target": ""}]
        elif self.search_kind == "ai":
            self.results = ([] if self.ai_hist or (self.ai and self.ai.has_key()) else
                            [{"kind": "ai_setup", "title": "Set up Gemini - it's free",
                              "sub": "Get a key from Google AI Studio  ·  press Enter"}])
        elif self.search_kind == "all" and t.startswith("?"):
            self.results = [self._ai_row(t[1:].strip())] if t[1:].strip() else []
        elif self.search_kind == "clip":
            self.results = self._clip_results(t)
        elif self.search_kind == "notifs":
            self.results = self._notif_rows()
        elif self.music_only:
            if not song:
                self.results = []
            elif sp:
                self.results = [{"kind": "loading", "title": "Searching Spotify…", "sub": song}]
                self._sp_timer.start()
            else:
                half = bool(self.spotify and self.spotify.client_id())
                self.results = [{"kind": "connect",
                                 "title": ("Finish connecting Spotify" if half
                                           else "Connect Spotify to search songs here"),
                                 "sub": ("Press Enter, then click Agree in the browser" if half
                                         else "One-time setup  ·  press Enter")},
                                {"kind": "yt", "title": f'Play "{song}"', "target": song,
                                 "sub": "YouTube · plays the top result"}]
        else:
            player = self.m["key"][2] if self.m and self.m.get("key") else ""
            self.results = (self.search.query(text, playing=self.playing(), player=player or "",
                                              spotify=sp) if self.search else [])
            if sp and len(song) >= 2 and (self.playing() or t.lower().startswith("play ")) \
                    and calc(t) is None:
                self._sp_timer.start()
            tp = X.parse_timer(t)
            rem_rows = self._reminder_rows(t)
            if rem_rows:
                tp = None                        # "remind me in 10 min" is a reminder, not a timer
            if tp == "stopwatch":
                self.results.insert(0, {"kind": "stopwatch", "title": "Start stopwatch",
                                        "sub": "Counts up in the island"})
            elif tp:
                self.results.insert(0, {"kind": "timer", "title": f"Start {X.nice_duration(tp)} timer",
                                        "sub": "Countdown in the island  ·  alarm when it ends", "value": tp})
            if self.timer and t.lower() in ("stop", "cancel", "stop timer", "cancel timer", "stop stopwatch"):
                self.results.insert(0, {"kind": "timer_stop", "title": "Stop the " + self.timer["kind"],
                                        "sub": X.fmt_duration(self._timer_value())})
            tl = t.lower()
            if tl:
                self.results[0:0] = self._friend_rows(t, full=False)
            if rem_rows:
                self.results[0:0] = rem_rows
            if len(tl) >= 4 and any(w.startswith(tl) for w in ("notifications", "messages")):
                self.results[0:0] = self._notif_rows()
            if tl and any(w.startswith(tl) for w in ("calendar", "today", "tomorrow", "events", "schedule",
                                                     "agenda", "classes", "meetings")) and len(tl) >= 3:
                self.results[0:0] = self._calendar_rows(tl)
            if len(tl) >= 3 and any(w.startswith(tl) or tl in w for w in ("mirror", "camera", "selfie")):
                self.results.insert(0, {"kind": "mirror", "title": "Mirror", "target": "",
                                        "sub": "Check how you look before a call  ·  " + pretty_hotkey(
                                            current_hotkeys().get("mirror", HOTKEY_MIRROR))})
            if len(tl) >= 3 and any(w.startswith(tl) for w in ("earbuds", "earphones", "headphones",
                                                                 "buds", "battery", "airpods", "bluetooth")):
                if self.buds:
                    n, b = self.buds
                    self.results.insert(0, {"kind": "buds", "title": n, "target": "",
                                            "sub": f"Battery {b}%" if b >= 0 else
                                            "Connected  ·  Windows doesn't share this one's battery"})
                elif tl.startswith(("ear", "head", "buds", "air")):
                    self.results.insert(0, {"kind": "buds", "title": "No earbuds connected", "target": "",
                                            "sub": "Connect them and the island shows their battery"})
            if len(t) >= 3 and calc(t) is None and not tp:
                row = self._ai_row(t)
                if AI.looks_like_question(t) and not rem_rows:
                    self.results.insert(0, row)
                else:
                    idx = next((i for i, r in enumerate(self.results) if r["kind"] in ("web", "url")),
                               len(self.results))
                    self.results.insert(idx, row)
        self.sel = 0
        self.animate()
        self.update()

    def _spotify_search(self):
        if self.mode == "search" and self._pending_song and self.spotify:
            self.spotify.search(self.qid, self._pending_song)

    def on_tracks(self, qid, tracks):
        if qid != self.qid or self.mode != "search":
            return
        if self.music_only:
            self.results = tracks or [{"kind": "empty", "title": "No songs found",
                                       "sub": self._pending_song}]
        elif tracks:
            self.results = [r for r in self.results if r["kind"] != "sptrack"]
            idx = next((i for i, r in enumerate(self.results) if r["kind"] in ("yt", "web", "url")),
                       len(self.results))
            if self.edit.text().strip().lower().startswith("play "):
                idx = 0
            self.results = self.results[:idx] + tracks[:3] + self.results[idx:]
            self.sel = 0
        self.animate()
        self.update()

    def on_art(self, url, data):
        pm = QPixmap()
        if pm.loadFromData(data):
            if len(self._art) > 60:                 # search covers: keep the recent ones only
                for old in list(self._art)[:30]:
                    self._art.pop(old, None)
            self._art[url] = pm
            if self.mode == "search":
                self.update()

    def on_spotify_status(self, title, detail, ok):
        if self.mode == "search":
            self.close_search(restore=False)
        self.show_alert("ok" if ok else "low", title, detail, GREEN if ok else RED, 2200)

    def connect_spotify(self):
        if self.mode == "search":
            self.close_search(restore=False)
        if not self.spotify:
            return
        cid = spotify_connect_dialog(self.spotify.client_id())
        if cid:
            self.spotify.connect(cid)

    def activate_result(self, i, ctrl=False):
        if not (0 <= i < len(self.results)):
            return
        r = self.results[i]
        kind = r["kind"]
        if kind == "ai":
            self.start_ai(r["target"])
            return
        if kind == "mirror":
            self.close_search(restore=False)
            self.open_mirror()
            return
        if kind == "fcall":
            self.close_search(restore=False)
            self.start_call(r["target"], r["name"])
            return
        if kind in ("flisten", "flisten_stop", "fjoin", "fsend", "faccept"):
            self.close_search(restore=False)
            if kind == "flisten":
                self.start_listen(r["target"], r["name"])
            elif kind == "flisten_stop":
                self.stop_listen()
            elif kind == "fjoin":
                self.listen.join(r["target"])
            elif kind == "fsend":
                QTimer.singleShot(50, lambda: self.send_file_to(r["target"], r["name"]))
            elif kind == "faccept":
                self.files.accept(r["target"])
            return
        if kind == "fmsg":
            self.open_message(r["target"], r["name"])
            return
        if kind == "mycode":
            QGuiApplication.clipboard().setText(CALL.pretty_code(pref("my_code")))
            self.close_search(restore=False)
            self.show_alert("ok", "Your code is copied", CALL.pretty_code(pref("my_code")), GREEN, 2200)
            return
        if kind == "addfriend":
            self.close_search(restore=False)
            self.add_friend(r.get("target", ""))
            return
        if kind == "lastmsg":
            return
        if kind == "notifitem":
            n = next((x for x in self.notifs if x["id"] == r["target"]), None)
            self.close_search(restore=False)
            if n:
                self._open_notif(n)
            return
        if kind == "notifclear":
            self.notifs = []
            self.close_search(restore=False)
            return
        if kind == "notifinfo":
            return
        if kind == "remind":
            r2 = self.reminders.add(r["when"], r["value"])
            self.close_search(restore=False)
            self.show_alert("remind", "Reminder set", REM.when_label(r["when"]), ORANGE, 2600)
            log(f"reminders: added {r2['id']}")
            return
        if kind == "remitem":
            self.reminders.remove(r["target"])
            self._on_query(self.edit.text())     # refresh the list
            return
        if kind == "remhint":
            return
        if kind == "calrefresh":
            w = getattr(self, "cal_watcher", None)
            if w:
                self._cal_announce = True
                w.refresh()
                self.close_search(restore=False)
                self.show_alert("event", "Checking your calendar…", "", BLUE, 8000)
            return
        if kind in ("calevent", "calinfo"):
            return
        if kind == "buds":
            self.close_search(restore=False)
            return
        if kind == "ai_setup":
            self.connect_gemini()
            return
        if kind == "calc":
            QGuiApplication.clipboard().setText(r["value"])
            self.close_search()
            self.show_alert("ok", "Copied", r["value"], GREEN, 1200)
            return
        if kind in ("loading", "empty"):
            return
        if kind == "clip":
            if ctrl:
                self._ignore_clip = r["value"]
                QGuiApplication.clipboard().setText(r["value"])
                self.close_search()
                self.show_alert("ok", "Copied", "", GREEN, 1000)
            else:
                self._ignore_clip = r["value"]
                QGuiApplication.clipboard().setText(r["value"])
                self.close_search(restore=True)
                QTimer.singleShot(180, X.send_paste)       # paste into the app you were using
            return
        if kind in ("timer", "stopwatch", "timer_stop"):
            if kind == "timer":
                self.timer = {"kind": "timer", "end": time.monotonic() + r["value"], "total": r["value"]}
            elif kind == "stopwatch":
                self.timer = {"kind": "stopwatch", "start": time.monotonic()}
            else:
                self.timer = None
            self.close_search(restore=True)
            return
        if kind == "connect":
            if self.spotify and self.spotify.client_id():
                self.close_search(restore=False)
                self.spotify.connect(self.spotify.client_id())   # straight to the Spotify login page
            else:
                self.connect_spotify()
            return
        if kind == "sptrack":
            if ctrl:
                self.spotify.queue(r["target"], r["title"])
            else:
                self.spotify.play(r["target"], r["title"])
            self.close_search(restore=True)
            return
        try:
            if kind == "app":
                launch_app(r["target"])
            elif kind == "file":
                (open_folder if ctrl else open_path)(r["target"])
            elif kind == "yt":
                if self.playing():
                    self.media.control("pause")      # don't play two songs at once
                play_on_youtube(r["target"])
            elif kind == "spotify":
                find_on_spotify(r["target"], self.search.has_app("spotify") if self.search else False)
            elif kind == "web":
                webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote_plus(r["target"]))
            elif kind == "url":
                webbrowser.open(r["target"])
        except Exception:
            pass
        self.close_search(restore=False)

    def eventFilter(self, obj, e):
        if obj is self.edit and e.type() == QEvent.Type.KeyPress:
            k = e.key()
            if k == Qt.Key.Key_Escape:
                if self.edit.text():
                    self.edit.clear()
                else:
                    self.close_search()
                return True
            if self.search_kind == "msg" and k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self.edit.text().strip():
                    self.send_message(self.edit.text().strip())
                return True
            if self.search_kind == "ai" and not self.results:
                if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    if self.edit.text().strip():
                        self.start_ai(self.edit.text().strip())
                    return True
                if k in (Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
                    self._ai_scroll_by(120 if k == Qt.Key.Key_PageDown else -120)
                    return True
                if k == Qt.Key.Key_C and e.modifiers() & Qt.KeyboardModifier.ControlModifier \
                        and not self.edit.hasSelectedText() and self.ai_text:
                    self._ai_copy()
                    return True
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Tab) and self.results:
                self.sel = (self.sel + 1) % len(self.results)
                self.update()
                return True
            if k == Qt.Key.Key_Up and self.results:
                self.sel = (self.sel - 1) % len(self.results)
                self.update()
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.activate_result(self.sel, bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier))
                return True
        return super().eventFilter(obj, e)

    def changeEvent(self, e):
        if e.type() == QEvent.Type.ActivationChange and self.mode == "search" and not self.isActiveWindow():
            QTimer.singleShot(150, self._maybe_close_search)
        super().changeEvent(e)

    def _maybe_close_search(self):
        if self.mode == "search" and not self.isActiveWindow():
            self.close_search(restore=False)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.mode != "search" \
                and not any(r.contains(e.position()) for r in self.buttons.values()):
            self.open_search()

    # ── listen together ──────────────────────────────────────────────────
    def _external_media(self, ext):
        key = ext["key"]
        if key not in self._ext_lyrics:
            self._ext_lyrics[key] = None

            def fetch():
                try:
                    self._ext_lyrics[key] = fetch_lyrics(ext["title"], ext["artist"], "", ext.get("duration") or 0)
                except Exception:
                    self._ext_lyrics[key] = []
                eng = self.listen.engine if self.listen else None
                vid = getattr(eng, "vid", None)
                if vid:
                    try:
                        with urllib.request.urlopen(f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg", timeout=8) as r:
                            self._ext_thumbs[key] = r.read()
                    except Exception:
                        pass
            threading.Thread(target=fetch, daemon=True).start()
        return {"title": ext["title"], "artist": ext["artist"], "playing": ext["playing"],
                "thumb": self._ext_thumbs.get(key), "key": key, "pos": ext["pos"],
                "duration": ext["duration"], "timeline": ext["duration"] > 0, "lyrics": self._ext_lyrics.get(key)}

    def host_now(self):
        m = self.m
        if not m or not m.get("title") or (m.get("key") or ("", "", ""))[2] == "listen":
            return None
        return {"title": m["title"], "artist": m.get("artist", ""), "playing": bool(m.get("playing")),
                "pos": self.cur_pos(), "duration": m.get("duration") or 0, "app": m["key"][2]}

    def local_now(self):
        m = self.m
        if not m:
            return None
        return {"title": m["title"], "artist": m.get("artist", ""), "playing": bool(m.get("playing")),
                "pos": self.cur_pos(), "app": (m.get("key") or ("", "", ""))[2]}

    def _host_control(self, action, value):
        app = (self.m or {}).get("key", (None, None, None))[2] if self.m else None
        self.media.control(action, value, app=app)
        if action == "seek" and self._spotify_ready() and app and "spotify" in str(app).lower():
            self.spotify.seek(value)

    def _media_control(self, action, value=None, app=None):
        """Play/pause/skip/seek from the island. While you're a Listen-together guest, the host does it."""
        if self.listen and self.listen.guest_control(action, value):
            return
        self.media.control(action, value, app=app)

    def _after_host_media(self):
        if not self.listen or self.listen.role != "host":
            return
        self.listen.on_host_media()
        m = self.m
        if m and self._spotify_ready() and "spotify" in str(m["key"][2]).lower():
            k = (m["title"], m.get("artist", ""))
            if k != self._host_uri_key:
                self._host_uri_key = k

                def run():
                    try:
                        uri = self.spotify.now_uri()
                        if uri:
                            QTimer.singleShot(0, lambda: self.listen.set_host_uri(k[0], k[1], uri))
                    except Exception:
                        pass
                threading.Thread(target=run, daemon=True).start()

    def make_engine(self, kind):
        if kind == "spotify":
            return TOG.SpotifyEngine(self.spotify, self.local_now, log)
        return TOG.YouTubeEngine(V.VideoWindow, V.youtube_find_video, log)

    def start_listen(self, code, name):
        if not self.phone or not self.phone.online:
            self.show_alert("low", "Not connected yet", "Check your internet and try again", RED, 3000)
            return
        if self.listen.invite(code, name, pref("my_name") or default_name()):
            self.show_alert("listen", f"Invited {name}", "to listen together", BLUE, 2600)

    def on_listen(self, kind, info):
        name = info.get("name", "")
        if kind == "invited":
            play_notify()
            song = info.get("title", "")
            sub = (song + ("  ·  " + info["artist"] if info.get("artist") else "")) if song else "Click to join"
            self._when_free(lambda: self.show_alert(
                "listen", f"{name} wants to listen together", sub + "  ·  click to join", BLUE, 15000,
                action=lambda: self.listen.join(info["code"])))
        elif kind == "joined":
            self._pet_earn("listen", 1, daily_cap=2)
            how = "on your Spotify" if info.get("engine") == "spotify" else "here in the island"
            self._when_free(lambda: self.show_alert("listen", f"Listening with {name}", how, GREEN, 3000))
        elif kind == "guest_joined":
            self._pet_earn("listen", 1, daily_cap=2)
            self._when_free(lambda: self.show_alert("listen", f"{name} joined", "You're listening together", GREEN, 3000))
        elif kind == "guest_declined":
            self._when_free(lambda: self.show_alert("listen", f"{name} can't listen now", "", ORANGE, 2600))
        elif kind == "guest_left":
            self._when_free(lambda: self.show_alert("listen", f"{name} left", "Listening together ended", DIM, 2600))
        elif kind in ("host_ended", "lost"):
            sub = "They stopped sharing" if kind == "host_ended" else "Lost the connection"
            self._when_free(lambda: self.show_alert("listen", "Listening together ended", sub, DIM, 3000))
        elif kind == "error":
            self._when_free(lambda: self.show_alert("low", info.get("title", ""), info.get("sub", ""), ORANGE, 3000))
        self.update()

    def stop_listen(self):
        if self.listen and self.listen.active():
            self.listen.leave()
            self.show_alert("listen", "Stopped listening together", "", DIM, 2200)

    # ── send files ───────────────────────────────────────────────────────
    def send_file_to(self, code, name, path=None):
        if not self.files:
            return
        if path is None:
            from PySide6.QtWidgets import QFileDialog
            path, _ = QFileDialog.getOpenFileName(None, f"Send a file to {name}")
            if not path:
                return
        if not self.phone.online:
            self.show_alert("low", "Not connected yet", "Check your internet and try again", RED, 3000)
            return
        self.files.offer(code, path, name)

    def on_files(self, kind, info):
        nm = info.get("name", "")
        short = nm if len(nm) <= 28 else nm[:18] + "…" + nm[-8:]
        if kind == "offered":
            play_notify()
            self._when_free(lambda: self.show_alert(
                "file", f"{info['from_name']} wants to send you a file",
                f"{short}  ·  {TOG.human_size(info['size'])}  ·  click to accept", BLUE, 30000,
                action=lambda: self.files.accept(info["id"])))
        elif kind == "waiting":                  # progress messages show only if the island is free right now
            self.show_alert("file", f"Waiting for {info['to_name']} to accept", short, BLUE, 4000)
        elif kind in ("accepted", "sending"):
            who = info.get("from_name") or info.get("to_name") or ""
            verb = "Receiving" if kind == "accepted" else "Sending"
            self.show_alert("file", f"{verb} {short}", f"{who}  ·  0%", BLUE, 120000)
        elif kind == "progress":
            if self.mode == "alert" and self.alert and self.alert[0] == "file":
                verb = "Receiving" if info["dir"] == "in" else "Sending"
                self.alert = ("file", f"{verb} {short}", f"{info.get('who', '')}  ·  {info['pct']}%", BLUE)
                self.update()
        elif kind == "received":
            path = info["path"]
            if path not in self.shelf:
                self.shelf = (self.shelf + [path])[-8:]
                self._save_shelf()
            self._finish_file_alert()
            self._when_free(lambda: self.show_alert(
                "file", f"{short} from {info['from_name']}", "Saved to Downloads  ·  click to open", GREEN, 7000,
                action=lambda: os.startfile(path) if IS_WINDOWS else None))
        elif kind == "sent":
            self._finish_file_alert()
            self._when_free(lambda: self.show_alert("file", f"Sent {short} ✓", f"to {info['to_name']}", GREEN, 3000))
        elif kind == "declined":
            self._finish_file_alert()
            why = "isn't accepting files from you yet" if info.get("why") == "not_friend" else (
                "didn't accept it" if info.get("why") != "size" else "can't take a file that big")
            self._when_free(lambda: self.show_alert("file", f"{info.get('to_name') or 'They'} {why}", short,
                                                    ORANGE, 3500))
        elif kind == "failed":
            self._finish_file_alert()
            self._when_free(lambda: self.show_alert("low", f"{short} not sent" if nm else "File", info.get("msg", ""),
                                                    RED, 3500))

    def _finish_file_alert(self):
        if self.mode == "alert" and self.alert and self.alert[0] == "file":
            self.alert_timer.stop()
            self.mode = "compact"
            self.animate(keep_fade=True)

    def shelf_menu(self, f, gpos):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(self)
        fr = self.friends()
        if fr and self.files:
            sub = menu.addMenu("Send to a friend")
            for x in fr:
                sub.addAction(x["name"], lambda x=x: self.send_file_to(x["code"], x["name"], f))
        rm = menu.addAction("Remove from shelf")
        act = menu.exec(gpos)
        if act is rm:
            if f in self.shelf:
                self.shelf.remove(f)
                self._save_shelf()
                self.animate()


    # ── notifications from other apps ────────────────────────────────────
    def on_notification(self, n):
        if not pref("notif_on") or n["key"] not in (pref("notif_apps") or []):
            return
        if (pref("notif_mute") or {}).get(n["key"], 0) > time.time():
            return
        n = dict(n, seen_at=time.time())
        self.notifs.insert(0, n)
        del self.notifs[20:]
        log(f"notify: {n['app']} notification")
        if self.focus:                              # silenced: shown as one summary when focus ends
            self._focus_held.append(n)
            self.update()
            return
        self._when_free(lambda n=n: self._show_notif(n))
        aumid = n.get("aumid", "")
        asked = pref("notif_banner_asked") or []
        if aumid and n["key"] not in NOTE.BROWSERS and aumid not in asked and NOTE.windows_banner_on(aumid):
            set_pref("notif_banner_asked", asked + [aumid])
            self._when_free(lambda n=n: self._offer_only_island(n))
        self.update()

    def _show_notif(self, n):
        if n not in self.notifs or time.time() - n["seen_at"] > 600:
            return                                  # read/dismissed already, or too old to pop up now
        if pref("notif_sound"):
            NOTE.play_chime()
        self._notif_cur = n
        self.show_alert("notif", n["title"] or n["app"], self._notif_line(n), GREEN, 5000,
                        action=lambda n=n: self._open_notif(n))

    def _notif_line(self, n):
        if not pref("notif_text"):
            return "New message"
        return n["body"] or n["title"] or ""

    def _offer_only_island(self, n):
        aumid = n["aumid"]

        def do():
            ok = NOTE.set_windows_banner(aumid, False)
            log(f"notify: Windows pop-up for {n['app']} {'off' if ok else 'could not be changed'}")
            self.show_alert("ok" if ok else "error", f"{n['app']} shows only in the island" if ok else
                            "Couldn't change that setting", "Right-click > Notifications to undo" if ok else "",
                            GREEN if ok else RED, 3500)
        self.show_alert("notif_ask", f"Show {n['app']} only here?", "Click to hide its Windows pop-up",
                        BLUE, 9000, action=do)

    def _open_notif(self, n):
        self.notifs = [x for x in self.notifs if x["id"] != n["id"]]
        try:
            site = (n.get("site") or "").strip()
            if n["key"] in NOTE.BROWSERS or (site and "." in site and " " not in site and
                                                n.get("aumid", "").lower().startswith(("chrome", "msedge", "firefox", "brave"))):
                if site and "." in site and " " not in site:
                    webbrowser.open("https://" + site.split("/")[0])
                    return
            aumid = n.get("aumid", "")
            if IS_WINDOWS and aumid:
                if os.path.isabs(aumid) and os.path.exists(aumid):
                    os.startfile(aumid)
                else:
                    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + aumid])
        except Exception as e:
            log(f"notify: couldn't open {n['app']} ({e!r})")

    @staticmethod
    def _ago(dt):
        s = (datetime.now() - dt).total_seconds()
        if s < 60:
            return "now"
        if s < 3600:
            return f"{int(s // 60)} min"
        return dt.strftime("%H:%M")

    def _notif_size(self):
        n = self._notif_cur
        if not n:
            return SIZE_NOTIF_ALERT
        text = n["body"] if pref("notif_text") else "New message"
        f = font(13.5)
        br = QFontMetrics(f).boundingRect(QRect(0, 0, 420, 200), int(Qt.TextFlag.TextWordWrap), text or " ")
        lines = max(1, min(4, round(br.height() / QFontMetrics(f).lineSpacing())))
        return QSize(460, int(18 + 40 + 10 + lines * QFontMetrics(f).lineSpacing() + 12 + 32 + 18))

    def _app_tile(self, p, rect, n):
        hue = (sum(map(ord, n["key"])) * 47) % 360
        col = {"whatsapp": QColor(42, 157, 92), "discord": QColor(91, 110, 225),
               "gmail": QColor(217, 72, 59), "telegram": QColor(42, 151, 214)}.get(n["key"],
                                                                                   QColor.fromHsv(hue, 150, 190))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawEllipse(rect)
        p.setPen(QColor(255, 255, 255))
        p.setFont(font(rect.height() * 0.42, QFont.Weight.Bold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, (n["app"][:1] or "?").upper())

    def draw_notif(self, p, r):
        """A notification opened up by hovering: whole message + Open / Dismiss / Mute."""
        n = self._notif_cur
        self.buttons = {}
        if not n:
            return
        pad = 20
        tile = QRectF(r.left() + pad, r.top() + 18, 40, 40)
        self._app_tile(p, tile, n)
        tx = tile.right() + 12
        f1, f2 = font(15, QFont.Weight.DemiBold), font(12)
        p.setFont(f1)
        p.setPen(FG)
        p.drawText(QRectF(tx, tile.top(), r.right() - pad - tx, 22), Qt.AlignmentFlag.AlignVCenter
                   | Qt.AlignmentFlag.AlignLeft, QFontMetrics(f1).elidedText(n["title"] or n["app"],
                                                                         Qt.TextElideMode.ElideRight,
                                                                         int(r.right() - pad - tx)))
        p.setFont(f2)
        p.setPen(DIM)
        p.drawText(QRectF(tx, tile.top() + 22, 300, 18), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   f"{n['app']}  ·  {self._ago(n['when'])}")
        text = n["body"] if pref("notif_text") else "New message"
        f3 = font(13.5)
        p.setFont(f3)
        p.setPen(QColor(242, 242, 247))
        body_h = r.bottom() - 18 - 32 - 12 - (tile.bottom() + 10)
        p.drawText(QRectF(r.left() + pad, tile.bottom() + 10, r.width() - 2 * pad, body_h),
                   int(Qt.TextFlag.TextWordWrap) | int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop), text)
        x = r.left() + pad
        y = r.bottom() - 18 - 32
        for name, label, bg in (("notif_open", f"Open {n['app']}", QColor(10, 132, 255)),
                                ("notif_dismiss", "Dismiss", QColor(44, 44, 46)),
                                ("notif_mute", f"Mute {n['app']} 1 h", QColor(44, 44, 46))):
            fb = font(12.5, QFont.Weight.DemiBold)
            w = QFontMetrics(fb).horizontalAdvance(label) + 30
            b = QRectF(x, y, w, 32)
            self.buttons[name] = b
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg.lighter(130) if self.pressed == name else bg)
            p.drawRoundedRect(b, 16, 16)
            p.setPen(FG)
            p.setFont(fb)
            p.drawText(b, Qt.AlignmentFlag.AlignCenter, label)
            x += w + 8

    def _notif_rows(self):
        rows = [{"kind": "notifitem", "title": f"{n['title'] or n['app']}  ·  {n['app']}", "target": n["id"],
                 "sub": f"{self._notif_line(n)}  ·  {self._ago(n['when'])}"} for n in self.notifs]
        if rows:
            rows.append({"kind": "notifclear", "title": "Clear all", "target": "", "sub": f"{len(rows)} notifications"})
        else:
            rows = [{"kind": "notifinfo", "title": "No new notifications", "target": "",
                     "sub": "Right-click the island > Notifications to choose apps"}]
        return rows

    # ── Momo, the pet ────────────────────────────────────────────────────
    def _pet_earn(self, reason, n=1, daily_cap=None):
        if not self.pet or not pref("pet_on"):
            return 0
        got = self.pet.state.earn(reason, n, daily_cap)
        if got:
            self.pet.celebrate(got)
        return got

    def _reminder_done(self, rid):
        if self.reminders.remove(rid):
            self._pet_earn("reminder", 1, daily_cap=10)

    # ── Circle to Search ─────────────────────────────────────────────────
    def start_circle(self):
        """Freeze the screen so something can be circled. The island steps out of the picture first."""
        if self._circle:
            return
        if self.mode in ("expanded", "alert", "level", "notif"):
            self.mode = "compact"
            self.pinned = False
            self.animate()
        self.setWindowOpacity(0.0)
        if self.pet:
            self.pet.setWindowOpacity(0.0)
        self._circle = True
        QTimer.singleShot(320, self._circle_grab)

    def _circle_grab(self):
        try:
            ov = CIRCLE.CircleOverlay(log, font_fn=font)
        except Exception as e:
            log(f"circle: couldn't capture the screen ({e!r})")
            self._circle_closed()
            return
        self._circle = ov
        ov.chosen.connect(self._on_circle)
        ov.closed.connect(self._circle_closed)
        ov.start()

    def _circle_closed(self):
        self._circle = None
        self.setWindowOpacity(1.0)
        if self.pet:
            self.pet.setWindowOpacity(1.0)

    def _on_circle(self, action, img):
        self._circle_closed()
        if action == "lens":
            CIRCLE.open_in_lens(img, DATA_DIR, webbrowser.open)
            self.show_alert("download", "Opening Google Lens", "in your browser", BLUE, 3000)
            return
        if not (self.ai and self.ai.has_key()):
            self.connect_gemini()
            return
        self._ai_reset()
        self.ai_image = CIRCLE.png_bytes(img)
        self.open_search(kind="ai")
        self.start_ai("What's this? Explain what I circled on my screen.")

    # ── focus ────────────────────────────────────────────────────────────
    def start_focus(self, minutes=None):
        """Start focusing, with a timer (minutes) or open-ended (None)."""
        if self.focus:
            self.end_focus()
        now = time.monotonic()
        secs = int(minutes * 60) if minutes else None
        self.focus = {"start": now, "end": now + secs if secs else None, "total": secs, "marks": 0, "earned": 0}
        self._focus_held = []
        log(f"focus: started ({minutes or 'no'} timer)")
        self.show_alert("focus", "Focus on", (f"{minutes} min" if minutes else "No timer")
                        + " · notifications will wait", PURPLE, 3500)
        self.animate(keep_fade=True)
        self.update()

    def focus_status(self):
        if not self.focus:
            return ""
        if self.focus["end"]:
            left = max(0, self.focus["end"] - time.monotonic())
            return f"{int(left // 60) + (1 if left % 60 else 0)} min left"
        return f"{int((time.monotonic() - self.focus['start']) // 60)} min so far"

    def _tick_focus(self):
        f = self.focus
        if not f:
            return
        now = time.monotonic()
        due = int((now - f["start"]) // 1500)          # +1 banana for every 25 focused minutes
        if due > f["marks"]:
            f["marks"] = due
            f["earned"] += self._pet_earn("focus", 1, daily_cap=16)
        if f["end"] and now >= f["end"]:
            self.end_focus(finished=True)

    def end_focus(self, finished=False):
        f = self.focus
        if not f:
            return
        self.focus = None
        spent = time.monotonic() - f["start"]
        if not f["earned"] and spent >= 600:            # 10+ minutes still earns one
            f["earned"] += self._pet_earn("focus", 1, daily_cap=16)
        if self.pet and spent >= 600:
            self.pet.break_until = time.time() + 600     # step away now: a bonus banana
        mins = max(1, int(round(spent / 60)))
        log(f"focus: ended after {mins} min ({'done' if finished else 'stopped'}), +{f['earned']}")
        held, self._focus_held = self._focus_held, []
        got = f"  ·  +{PET.banana_count(f['earned'])}" if f["earned"] else ""
        if finished:
            NOTE.play_chime()
            self.show_alert("focus", "Focus done", f"Click for a 5-min break{got}",
                            PURPLE, 15000, action=self.start_break)
        else:
            self.show_alert("focus", "Focus ended", f"{mins} min{got}", PURPLE, 4000)
        if held:
            self._when_free(lambda held=held: self._show_held_notifs(held))
        self.animate(keep_fade=True)
        self.update()

    def start_break(self):
        self.timer = {"kind": "timer", "end": time.monotonic() + 300, "total": 300, "break": True}
        self.show_alert("timer", "Break · 5 min", "Stretch, drink some water, look away from the screen",
                        ORANGE, 4000)
        self.animate(keep_fade=True)

    def _show_held_notifs(self, held):
        held = [n for n in held if n in self.notifs]
        if not held:
            return
        apps = {}
        for n in held:
            apps[n["app"]] = apps.get(n["app"], 0) + 1
        sub = ", ".join(f"{a} ({c})" if c > 1 else a for a, c in list(apps.items())[:3])
        word = "notification" if len(held) == 1 else "notifications"
        self.show_alert("notifsum", f"{len(held)} {word} while you focused", sub, GREEN, 8000,
                        action=lambda: self.open_search(kind="notifs"))

    def pet_context(self):
        hour = datetime.now().hour
        idle = self.pet.idle_seconds() if self.pet else 0
        hidden = (not pref("pet_on") or not self.isVisible() or self.mode in ("video", "mirror", "search")
                  or self.windowOpacity() < 0.05)
        return {"visible": not hidden, "playing": self.playing(), "level": float(self.level),
                "beat": float(self.beat),
                "focus": bool(self.focus) or bool(self.timer and not self.timer.get("break")),
                "away": idle > 600, "night_idle": (hour < 6 and idle > 60),
                "temp": self.weather.get("temp") if self.weather else None}

    def pet_anchor(self):
        return self.geometry()

    # ── cricket ──────────────────────────────────────────────────────────
    def on_cricket(self, s):
        self.cricket = s if pref("cricket_on") else None
        self.animate(keep_fade=True)
        self.update()

    def _cricket_text(self):
        return (self.cricket or {}).get("chip") or ""

    def _cricket_w(self):
        t = self._cricket_text()
        if not t:
            return 0
        return 30 + self._steady_width(font(12.5, QFont.Weight.DemiBold), t)

    def _draw_cricket_ball(self, p, c, r):
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(214, 56, 48))
        p.drawEllipse(c, r, r)
        pen = QPen(QColor(255, 235, 220, 200), max(1.0, r * 0.18))
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(QRectF(c.x() - r * 1.55, c.y() - r * 0.9, r * 1.6, r * 1.8), -60 * 16, 120 * 16)
        p.drawArc(QRectF(c.x() - r * 0.05, c.y() - r * 0.9, r * 1.6, r * 1.8), 120 * 16, 120 * 16)
        p.restore()

    def _draw_cricket_chip(self, p, rect):
        t = self._cricket_text()
        f = font(12.5, QFont.Weight.DemiBold)
        tw = QFontMetrics(f).horizontalAdvance(t)
        x = rect.right() - 8 - tw
        self._draw_cricket_ball(p, QPointF(x - 11, rect.center().y()), 5.5)
        p.setFont(f)
        p.setPen(FG if (self.cricket or {}).get("status") == "live" else DIM)
        p.drawText(QRectF(x, rect.top(), tw + 2, rect.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, t)

    # ── camera / microphone in use ───────────────────────────────────────
    def on_privacy(self, d):
        before = {a for a, _ in self.privacy.get("camera", [])}
        self.privacy = d or {"camera": [], "mic": []}
        new_cam = [a for a, _ in self.privacy.get("camera", []) if a not in before]
        if new_cam and pref("privacy_dots") and self.mode not in ("call", "ring", "mirror"):
            self.show_alert("camera", "Camera on", new_cam[0], GREEN, 3000)
        log(f"privacy: camera={[a for a, _ in self.privacy.get('camera', [])]} "
            f"mic={[a for a, _ in self.privacy.get('mic', [])]}")
        self.animate(keep_fade=True)
        self.update()

    def _dots_w(self):
        n = 0
        if pref("privacy_dots"):
            n = bool(self.privacy.get("camera")) + bool(self.privacy.get("mic"))
        w = 10 + 12 * n if n else 0
        if self.focus:
            w += 20 if n else 26
        return w

    def _draw_privacy_dots(self, p, left_center, small=False, focus=False):
        r = 3 if small else 4
        x = left_center.x() + r
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        if focus and self.focus:                    # focus: a little purple moon
            c = QPointF(x + 3, left_center.y())
            moon = QPainterPath()
            moon.addEllipse(c, 6, 6)
            bite = QPainterPath()
            bite.addEllipse(QPointF(c.x() + 3.6, c.y() - 2.6), 5, 5)
            p.setBrush(PURPLE)
            p.drawPath(moon.subtracted(bite))
            x += 18
        for key, col in (("camera", QColor(48, 209, 88)), ("mic", QColor(255, 159, 10))):
            if self.privacy.get(key):
                p.setBrush(col)
                p.drawEllipse(QPointF(x, left_center.y()), r, r)
                x += 2 * r + 4
        p.restore()

    def _in_use_text(self):
        if not pref("privacy_dots"):
            return ""
        cams = [a for a, _ in self.privacy.get("camera", [])]
        mics = [a for a, _ in self.privacy.get("mic", [])]
        if not cams and not mics:
            return ""
        parts = []
        for a in dict.fromkeys(cams + mics):
            what = "camera and mic" if a in cams and a in mics else ("camera" if a in cams else "mic")
            since = dict(self.privacy.get("camera", []) + self.privacy.get("mic", [])).get(a)
            parts.append(f"{a}: {what}" + (f" since {since:%H:%M}" if since else ""))
        return "In use · " + "  ·  ".join(parts)

    # ── reminders ────────────────────────────────────────────────────────
    def _reminder_rows(self, t):
        tl = t.lower().strip()
        if len(tl) >= 4 and "reminders".startswith(tl) or tl in ("my reminders", "show reminders",
                                                                  "list reminders", "reminder list"):
            rows = [{"kind": "remitem", "title": x["text"], "target": x["id"],
                     "sub": f"{REM.when_label(datetime.fromtimestamp(x['at']))}  ·  "
                            f"{REM.in_label(datetime.fromtimestamp(x['at']))}  ·  Enter to delete"}
                    for x in self.reminders.upcoming()]
            return rows or [{"kind": "remhint", "title": "No reminders yet",
                             "sub": "Type: remind me to call mom in 20 min"}]
        parsed = REM.parse(t)
        if not parsed:
            return []
        when, what = parsed
        if when is None:
            return [{"kind": "remhint", "title": f"Remind me: {what}" if what else "Remind me…",
                     "sub": "Add when: in 20 min  ·  at 5pm  ·  tomorrow 9am  ·  on friday"}]
        return [{"kind": "remind", "title": f"Remind me: {what or 'Reminder'}", "value": what,
                 "when": when, "sub": f"{REM.when_label(when)}  ·  {REM.in_label(when)}  ·  press Enter"}]

    def _check_reminders(self):
        due = self.reminders.due()
        if not due:
            return
        x = due[0]
        free = self.isVisible() and self.mode in ("compact", "alert", "level")
        if not free:                             # busy (call, search, fullscreen...): beep once, show later
            if x["id"] not in self._rem_rang:
                self._rem_rang.add(x["id"])
                X.play_alarm(2)
            return
        late = time.time() - x["at"] > 120
        sub = ("Was due " + REM.when_label(datetime.fromtimestamp(x["at"]))) if late and x.get("shows", 0) == 0 \
            else "Click when done"
        self.reminders.shown(x["id"])            # comes back in 5 min unless you click it
        if x["id"] not in self._rem_rang:
            X.play_alarm(3)
        self._rem_rang.discard(x["id"])
        self.alert_timer.stop()
        self.mode = "compact"                    # let it replace a passing alert
        self.show_alert("remind", x["text"], sub, ORANGE, 30000,
                        action=lambda rid=x["id"]: self._reminder_done(rid))
        log(f"reminders: showing {x['id']} (time {x.get('shows', 0) + 1})")

    # ── updates + announcements ──────────────────────────────────────────
    def _when_free(self, fn):
        """Run fn now if the island is idle, else as soon as it is (after a call, search, etc.)."""
        if self.mode == "compact" and self.isVisible():
            fn()
        else:
            self._later.append(fn)

    def on_update(self, info, manual=False):
        if getattr(self, "_manual_check", False):  # "Check for updates" from the menu: just install
            self._manual_update_found(info)
            return
        self.update_info = info
        if not manual and pref("update_skip") == info["version"]:
            return
        set_pref("update_skip", info["version"])        # auto-checks mention each version once a day max
        self._when_free(lambda: self.show_alert(
            "update", f"Update available · {info['version']}",
            "Click to install" if UPD.frozen() else "Click to open the download page",
            BLUE, 10000, action=self.install_update))

    def install_update(self):
        info = self.update_info
        if not info:
            return
        if not UPD.frozen():                # running from source: just show the release
            webbrowser.open(info.get("page") or UPD.RELEASES_PAGE)
            return
        self._downloading = True
        self.show_alert("update", "Downloading update…", "0%", BLUE, 3600000)
        self.updater.download(info)

    def _update_line(self, title, sub):
        """Keep the download visible: if another alert took the island meanwhile, bring it back."""
        if self.mode == "alert" and self.alert and self.alert[0] == "update":
            self.alert = ("update", title, sub, BLUE)
            self.update()
        elif not getattr(self, "_update_reshow", False):
            self._update_reshow = True
            def back():
                self._update_reshow = False
                if getattr(self, "_downloading", False):
                    self.show_alert("update", title, sub, BLUE, 3600000)
            self._when_free(back)

    def on_update_progress(self, pct):
        if getattr(self, "_downloading", False) and self.update_info:
            self._update_line(f"Downloading {self.update_info['version']}…", f"{pct}%")

    def on_update_retrying(self, pct):
        if getattr(self, "_downloading", False):
            self._update_line("Connection dropped · resuming…", f"{pct}%")

    def on_update_ready(self, path):
        if self.mode == "alert":
            self.alert = ("update", "Installing update…", "The island will restart", BLUE)
            self.update()
        if self.updater.install(path):
            QTimer.singleShot(400, QApplication.instance().quit)
        else:
            self.on_update_failed("Couldn't replace the app - opening the download page")
            webbrowser.open((self.update_info or {}).get("page") or UPD.RELEASES_PAGE)

    def on_update_failed(self, msg):
        if self.mode == "alert" and self.alert and self.alert[0] == "update":
            self.alert_timer.stop()
            self.mode = "compact"
        if getattr(self, "_manual_check", False) or getattr(self, "_downloading", False):
            self._manual_check = self._downloading = False
            self._when_free(lambda: self.show_alert("low", "Update", msg, RED, 4000))

    def _manual_update_found(self, info):
        if getattr(self, "_manual_check", False):
            self._manual_check = False
            self.update_info = info
            self.install_update()

    def on_up_to_date(self, latest):
        if getattr(self, "_manual_check", False):
            self._manual_check = False
            self.show_alert("ok", "You're up to date", f"Dynamic Island {APP_VERSION}", GREEN, 3000)

    def check_updates(self):
        self._manual_check = True
        if self.update_info and UPD.newer(self.update_info["version"], APP_VERSION):
            self._manual_check = False
            self.install_update()            # you asked from the menu: install it right away
            return
        self.show_alert("update", "Checking for updates…", "", BLUE, 8000)
        self.updater.check()

    def on_news(self, m):
        if not pref("news_on"):
            return

        def show():
            seen = list(pref("news_seen") or [])
            if m["id"] in seen:
                return
            set_pref("news_seen", (seen + [m["id"]])[-200:])
            play_notify()
            act = (lambda: webbrowser.open(m["link"])) if m.get("link") else None
            self.show_alert("news", m["title"] or "Dynamic Island", m["text"], ORANGE, 9000, action=act)
            log(f"news: showed {m['id']}")
        self._when_free(show)

    def _draw_megaphone(self, p, c, s, color):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([QPointF(c.x() - s * 0.45, c.y() - s * 0.16), QPointF(c.x() + s * 0.32, c.y() - s * 0.5),
                                 QPointF(c.x() + s * 0.32, c.y() + s * 0.5), QPointF(c.x() - s * 0.45, c.y() + s * 0.16)]))
        p.drawRoundedRect(QRectF(c.x() - s * 0.55, c.y() - s * 0.2, s * 0.22, s * 0.4), s * 0.05, s * 0.05)
        p.drawRoundedRect(QRectF(c.x() - s * 0.32, c.y() + s * 0.1, s * 0.14, s * 0.4), s * 0.05, s * 0.05)

    # ── friends, calls, messages ─────────────────────────────────────────
    def friends(self):
        return [f for f in (pref("friends") or []) if isinstance(f, dict) and f.get("code")]

    def friend_name(self, code, fallback=""):
        for f in self.friends():
            if f["code"] == code:
                return f["name"]
        return fallback or CALL.pretty_code(code)

    def _save_friend(self, code, name):
        fr = [f for f in self.friends() if f["code"] != code]
        fr.append({"code": code, "name": name.strip() or CALL.pretty_code(code)})
        fr.sort(key=lambda f: f["name"].lower())
        set_pref("friends", fr)

    def _calendar_rows(self, tl):
        """What the island sees in your calendar - handy to check that your events come through."""
        rows = []
        w = getattr(self, "cal_watcher", None)
        if not pref("calendar_url") or w is None:
            return [{"kind": "calinfo", "title": "No calendar connected", "target": "",
                     "sub": "Right-click the island > Calendar… to add your Google Calendar link"}]
        now = datetime.now()
        evs = sorted((e for e in self.events if e.get("end", e["start"]) > now), key=lambda e: e["start"])
        if tl.startswith("tod"):
            evs = [e for e in evs if e["start"].date() <= now.date()]
        elif tl.startswith("tom"):
            evs = [e for e in evs if e["start"].date() == (now + timedelta(days=1)).date()]
        for e in evs[:7]:
            st = e["start"]
            days = (st.date() - now.date()).days
            when = "Today" if days <= 0 else ("Tomorrow" if days == 1 else f"{st:%A %d %b}")
            if not e.get("all_day"):
                hm = f"{st:%H:%M}" if CLOCK_24H else f"{st.hour % 12 or 12}:{st.minute:02d} {st:%p}"
                when += f"  ·  {hm}"
            else:
                when += "  ·  all day"
            if e.get("cal"):
                when += f"  ·  {e['cal']}"
            rows.append({"kind": "calevent", "title": e["title"], "sub": when, "target": "",
                         "day": f"{st.day}"})
        info = w.info or {}
        links = info.get("links") or []
        at = info.get("at")
        if links:
            parts = [(f"{l['name']}: {l['count']}" if not l["error"] else f"{l['name']}: problem")
                     for l in links]
            sub = "  ·  ".join(parts)
        else:
            sub = "Not checked yet"
        title = (f"{len(evs)} event{'s' if len(evs) != 1 else ''}" + (" today" if tl.startswith("tod") else
                 " tomorrow" if tl.startswith("tom") else f" in the next {X.HORIZON_DAYS} days")
                 + (f"  ·  checked {at:%H:%M}" if at else ""))
        rows.append({"kind": "calinfo", "title": title, "sub": sub, "target": ""})
        rows.append({"kind": "calrefresh", "title": "Check my calendar again now", "target": "",
                     "sub": "Google can take a few minutes to update the link after you add an event"})
        return rows

    def _friend_rows(self, t, full):
        t = (t or "").strip()
        tl = t.lower()
        rows, fr = [], self.friends()
        words = ("call", "video", "message", "msg", "text", "friend", "chat", "listen", "send", "file")
        cmd = next((w for w in words if tl == w or tl.startswith(w + " ")), None)
        rest = tl[len(cmd):].strip() if cmd else tl
        if not full and not cmd:
            match = [f for f in fr if rest and len(rest) >= 2 and f["name"].lower().startswith(rest)]
        else:
            match = [f for f in fr if not rest or rest in f["name"].lower()]
        for f in match[:5]:
            last = self.last_msgs.get(f["code"])
            if cmd in (None, "call", "video", "friend"):
                rows.append({"kind": "fcall", "title": f"Video call {f['name']}", "target": f["code"],
                             "name": f["name"], "sub": "Dynamic Island call  ·  " + CALL.pretty_code(f["code"])})
            for fid, i in (self.files.pending_from(f["code"]) if self.files else []):
                rows.insert(0, {"kind": "faccept", "title": f"Accept {i['name']} from {f['name']}",
                                "target": fid, "name": f["name"], "sub": TOG.human_size(i["size"])})
            inv = self.listen.pending_invite(f["code"]) if self.listen else None
            if inv:
                rows.insert(0, {"kind": "fjoin", "title": f"Join {f['name']}'s music", "target": f["code"],
                                "name": f["name"], "sub": f"{inv[1]}  ·  {inv[2]}" if inv[1] else "Listen together"})
            if cmd in (None, "message", "msg", "text", "chat", "friend") and cmd not in ("call", "video"):
                rows.append({"kind": "fmsg", "title": f"Message {f['name']}", "target": f["code"],
                             "name": f["name"], "sub": ((("You: " if last[1] else "") + last[0]) if last
                                                        else "Pops up in their island")})
            if (full and cmd is None) or cmd == "listen":
                if self.listen and self.listen.with_code(f["code"]):
                    rows.append({"kind": "flisten_stop", "title": f"Stop listening with {f['name']}",
                                 "target": f["code"], "name": f["name"], "sub": "Listening together now"})
                elif not inv:
                    now = self.host_now()
                    rows.append({"kind": "flisten", "title": f"Listen together with {f['name']}",
                                 "target": f["code"], "name": f["name"],
                                 "sub": (f"Share {now['title']}" if now else "Play a song, then invite them")})
            if (full and cmd is None) or cmd in ("send", "file"):
                rows.append({"kind": "fsend", "title": f"Send a file to {f['name']}", "target": f["code"],
                             "name": f["name"], "sub": "Up to 500 MB  ·  straight to their laptop"})
        if full or cmd:
            if CALL.looks_like_code(t) and CALL.norm_code(t) != pref("my_code") \
                    and CALL.norm_code(t) not in {f["code"] for f in fr}:
                rows.insert(0, {"kind": "addfriend", "title": f"Add {CALL.pretty_code(t)} as a friend",
                                "target": CALL.norm_code(t), "sub": "Then you can call and message them"})
            if full:
                if not fr:
                    rows.append({"kind": "addfriend", "title": "Add your first friend", "target": "",
                                 "sub": "Ask them for their code (they find it here too)"})
                elif not t:
                    rows.append({"kind": "addfriend", "title": "Add a friend", "target": "",
                                 "sub": "With their friend code"})
                online = self.phone is not None and self.phone.online
                if not t:
                    rows.insert(0, {"kind": "mycode", "title": f"Your code: {CALL.pretty_code(pref('my_code'))}",
                                    "target": "", "sub": ("Share it so friends can add you  ·  Enter copies"
                                                          if online else "Connecting…  ·  Enter copies")})
        return rows

    def open_friends(self):
        if not pref("calls_on"):
            set_pref("calls_on", True)
            self.start_phone()
        if not pref("my_name"):
            self.change_name()
            if not pref("my_name"):
                return
        self.open_search(kind="friends")

    def open_message(self, code, name):
        self.msg_to = (code, name)
        self.search_kind = "msg"
        self.edit.blockSignals(True)
        self.edit.clear()
        self.edit.blockSignals(False)
        self._set_placeholder()
        self._on_query("")
        self.animate(keep_fade=True)

    def send_message(self, text):
        if not self.msg_to or not self.phone:
            return
        code, name = self.msg_to
        if code not in {f["code"] for f in self.friends()}:
            self._save_friend(code, name)            # you replied: keep them as a friend
        self._msg_id += 1
        self.phone.send(code, text[:2000], self._msg_id)
        self.last_msgs[code] = (text, True, time.time())
        self.close_search(restore=False)
        self.show_alert("msg", name, "Sending…", BLUE, 6000)

    def _show_msg(self, code, name, text):
        self.show_alert("msg", name, text, BLUE, 7000, action=lambda: self.open_reply(code, name))

    def open_reply(self, code, name):
        self.msg_to = (code, name)
        self.open_search(kind="msg")

    def start_phone(self):
        if not self.phone or not pref("calls_on"):
            return
        if not pref("my_code"):
            set_pref("my_code", CALL.new_code())
        self.phone.set_relay(self._relays())
        self.phone.set_camera(pref("camera_name"))
        self.phone.start(pref("my_code"), pref("my_name") or default_name())
        if not hasattr(self, "_relay_refresh"):       # relay passwords last a day: renew twice a day
            self._relay_refresh = QTimer(self)
            self._relay_refresh.timeout.connect(self._restart_phone_quietly)
            self._relay_refresh.start(12 * 3600 * 1000)
        if not getattr(self, "_relay_fetching", False):
            self._relay_fetching = True
            threading.Thread(target=self._fetch_shared_relay, daemon=True).start()

    def _relays(self):
        """Your own relay (menu) plus the project's shared relay, so calls get through blocked networks."""
        own = pref("relay")
        own = own if isinstance(own, list) else ([own] if own else [])
        return own + (getattr(self, "_shared_relays", None) or []) + [CALL.open_relay()]

    def _fetch_shared_relay(self):
        try:
            cfg = UPD._get_json(UPD.CONFIG_URL + f"?t={int(time.time() // 300)}")
            relays = CALL.fetch_relays(cfg.get("turn_credentials_url", "")) + [
                r for r in cfg.get("turn_servers", []) if isinstance(r, dict) and r.get("urls")]
        except Exception as e:
            log(f"call: shared relay not available ({e!r})")
            relays = []
        finally:
            self._relay_fetching = False
        if relays and relays != getattr(self, "_shared_relays", None):
            self._shared_relays = relays
            log(f"call: shared relay ready ({len(relays)} servers)")
            QTimer.singleShot(0, self._restart_phone_quietly)

    def _restart_phone_quietly(self):
        if self.phone and pref("calls_on") and not self.callst:
            self.phone.set_relay(self._relays())
            self.phone.start(pref("my_code"), pref("my_name") or default_name())

    def start_call(self, code, name):
        if not self.phone or self.callst:
            return
        if not self.phone.online:
            self.show_alert("low", "Not connected yet", "Check your internet and try again", RED, 3000)
            return
        if self.mode == "mirror":
            self.close_mirror(animate=False)
        if self.vmode:
            self._video_close(resume=False)
        self.callst = {"dir": "out", "code": code, "name": name, "state": "calling", "known": True}
        self.call_big = False
        self.mode = "call"
        self.phone.call(code, name)
        log(f"call: calling {code}")
        self.animate()

    def accept_call(self):
        if not self.callst or self.callst["state"] != "ringing":
            return
        self._ring_off()
        if not self.callst["known"]:
            self._save_friend(self.callst["code"], self.callst["name"])
        self.callst["state"] = "connecting"
        self.call_big = False
        self.mode = "call"
        self.phone.answer(self.callst["name"])
        self.animate()

    def decline_call(self):
        if not self.callst:
            return
        self._ring_off()
        self.phone.decline()
        self.callst = None
        self.mode = "compact"
        self.animate()

    def _ring_missed(self):
        if self.callst and self.callst["state"] == "ringing":
            name = self.callst["name"]
            self.decline_call()
            self.show_alert("call", "Missed call", name, RED, 6000)

    def _ring_on(self):
        self._ring_stop.clear()
        if not IS_WINDOWS:
            return

        def run():
            try:
                import winsound
                wav = ring_wav()
                while not self._ring_stop.is_set():
                    winsound.PlaySound(wav, winsound.SND_MEMORY)
                    self._ring_stop.wait(1.6)
            except Exception as e:
                log(f"call: ringtone {e!r}")
        threading.Thread(target=run, daemon=True).start()

    def _ring_off(self):
        self._ring_stop.set()
        self.ring_timer.stop()

    def on_phone(self, ev):
        t = ev.get("t")
        if t == "file_chunk":
            if self.files:
                self.files.on_chunk(ev.get("from", ""), ev.get("id", ""), int(ev.get("seq", -1)), ev.get("b64", ""))
            return
        if t == "data":
            code, dd = ev.get("from", ""), ev.get("d") or {}
            known = code in {f["code"] for f in self.friends()}
            name = self.friend_name(code, "") if known else ""
            kind = str(dd.get("t", ""))
            if kind.startswith("listen_") and self.listen:
                self.listen.on_data(code, dd, name)
            elif kind.startswith("file_") and self.files:
                self.files.on_data(code, dd, name)
            return
        if t == "data_failed":
            tag, to = ev.get("tag", ""), ev.get("to", "")
            if self.files:
                self.files.on_failed(to, tag)
            if tag == "listen_invite":
                self.show_alert("low", f"{self.friend_name(to)} is offline", "Their island isn't open", ORANGE, 3000)
            return
        if t == "data_sent":
            return
        if t == "ring":
            code = ev.get("from", "")
            known = code in {f["code"] for f in self.friends()}
            name = self.friend_name(code, ev.get("name") or "")
            if self.mode == "search":
                self.close_search(restore=False)
            if self.mode == "mirror":
                self.close_mirror(animate=False)
            if self.vmode:
                self._video_close(resume=False)
            self.alert_timer.stop()
            self.callst = {"dir": "in", "code": code, "name": name, "state": "ringing", "known": known,
                           "their_name": ev.get("name") or ""}
            self.mode = "ring"
            self._ring_on()
            self.ring_timer.start(40000)
            self.animate()
        elif t == "ring_cancel":
            if self.callst and self.callst["state"] == "ringing":
                name = self.callst["name"]
                self._ring_off()
                self.callst = None
                self.mode = "compact"
                self.animate()
                self.show_alert("call", "Missed call", name, RED, 6000)
        elif t == "connected":
            if self.callst:
                self.callst["state"] = "active"
        elif t == "ended":
            self._ring_off()
            st, self.callst = self.callst, None
            name = (st or {}).get("name") or self.friend_name(ev.get("who", ""))
            if self.mode in ("call", "ring"):
                self.mode = "compact"
                self._place_call()
                self.animate()
            why, secs = ev.get("why"), int(ev.get("secs") or 0)
            msgs = {"declined": ("Call declined", f"{name} can't talk right now", ORANGE),
                    "busy": ("Busy", f"{name} is on another call", ORANGE),
                    "unavailable": (f"{name} is offline", "Their island isn't open right now", ORANGE),
                    "noanswer": ("No answer", name, ORANGE),
                    "media": ("Camera or mic unavailable", "Another app may be using them", RED),
                    "blocked": ("Couldn't connect to " + name, "Your networks are blocking the call", RED),
                    "failed": (("Couldn't connect", "A network is blocking calls - see Call relay in the menu")
                               if not secs else ("Call dropped", "The connection was lost")) + (RED,),
                    "offline_me": ("You're offline", "Check your internet", RED)}
            if why in msgs:
                title, sub, col = msgs[why]
            else:
                title, sub, col = "Call ended", (X.fmt_duration(secs) if secs else name), DIM
            QTimer.singleShot(450, lambda: self.show_alert("call", title, sub, col, 3500))
        elif t == "ice" and ev.get("state") == "failed" and self.callst:
            self.callst["ice_failed"] = True
        elif t == "cam_switched":
            set_pref("camera_name", ev.get("name", ""))      # remember it for next time
        elif t == "big":
            self.call_big = not self.call_big
            self._place_call()
            self.animate()
        elif t == "msg":
            code, text = ev.get("from", ""), ev.get("text", "")
            name = self.friend_name(code, ev.get("name") or "")
            self.last_msgs[code] = (text, False, time.time())
            play_notify()
            if self.mode in ("compact", "alert", "level", "expanded"):
                if self.mode == "expanded":
                    self.mode = "compact"
                self._show_msg(code, name, text)
            else:
                self._msg_queue.append((code, name, text))
        elif t == "msg_sent":
            if self.mode == "alert" and self.alert and self.alert[0] == "msg" and self.alert[2] == "Sending…":
                self.alert = ("msg", self.alert[1], "Sent ✓", GREEN)
                self.alert_timer.start(1600)
                self.update()
        elif t == "msg_failed":
            name = self.friend_name(ev.get("to", ""))
            if self.mode == "alert":
                self.alert_timer.stop()
                self.mode = "compact"
            self.show_alert("low", f"{name} is offline", "Message not delivered", RED, 3500)
        elif t == "error" and ev.get("type") == "unavailable-id":
            self.show_alert("low", "Calls", "Your code is in use on another PC", RED, 4000)

    def _raise_overlays(self):
        """The video player and the call screen sit ON the island as separate windows. Whenever the
        island is pushed back to the top, push them above it again - otherwise the island covers them
        (you'd hear the call but only see "Calling…" / "Connecting…")."""
        for win in (self._vwin, self.phone.win if self.phone else None):
            if win is not None and win.isVisible():
                keep_on_top(int(win.winId()))

    def _place_call(self):
        win = self.phone.win if self.phone else None
        if win is None:
            return
        ready = (self.mode == "call" and self.isVisible() and self.size() == self.target_size()
                 and self.anim.state() != QVariantAnimation.State.Running)
        if ready:
            g = self.geometry()
            win.setGeometry(g.x() + CALL_INSET, g.y() + CALL_INSET,
                            g.width() - 2 * CALL_INSET, g.height() - 2 * CALL_INSET)
            if not win.isVisible():
                win.show()
            win.raise_()
            if IS_WINDOWS:
                keep_on_top(int(win.winId()))
        elif win.isVisible():
            win.hide()

    def draw_call(self, p, r):
        self.buttons = {}
        area = QRectF(r.left() + CALL_INSET, r.top() + CALL_INSET, r.width() - 2 * CALL_INSET,
                      r.height() - 2 * CALL_INSET)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(11, 11, 14))
        p.drawRoundedRect(area, 16, 16)
        p.setPen(DIM)
        p.setFont(font(13))
        who = self.callst["name"] if self.callst else ""
        p.drawText(area, Qt.AlignmentFlag.AlignCenter, f"Calling {who}…" if self.callst and
                   self.callst["dir"] == "out" else "Connecting…")

    def draw_ring(self, p, r):
        self.buttons = {}
        st = self.callst or {"name": "", "code": "", "known": True}
        cy = r.center().y()
        # avatar with initials, gently pulsing
        av = QRectF(r.left() + 14, cy - 24, 48, 48)
        pulse = 0.5 + 0.5 * math.sin(time.monotonic() * 4)
        col = avatar_color(st["code"])
        p.setPen(Qt.PenStyle.NoPen)
        glow = QColor(col)
        glow.setAlpha(int(60 + 60 * pulse))
        p.setBrush(glow)
        p.drawEllipse(av.adjusted(-4 - 2 * pulse, -4 - 2 * pulse, 4 + 2 * pulse, 4 + 2 * pulse))
        p.setBrush(col)
        p.drawEllipse(av)
        p.setPen(FG)
        p.setFont(font(17, QFont.Weight.DemiBold))
        p.drawText(av, Qt.AlignmentFlag.AlignCenter, initials(st["name"]))
        # text
        tx = av.right() + 14
        tw = r.right() - 130 - tx
        f1 = font(15, QFont.Weight.DemiBold)
        p.setFont(f1)
        p.drawText(QRectF(tx, cy - 20, tw, 20), Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(f1).elidedText(st["name"], Qt.TextElideMode.ElideRight, int(tw)))
        f2 = font(12)
        p.setFont(f2)
        p.setPen(DIM)
        sub = "Video call" if st["known"] else "Video call  ·  not in your friends"
        p.drawText(QRectF(tx, cy + 1, tw, 18), Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(f2).elidedText(sub, Qt.TextElideMode.ElideRight, int(tw)))
        # buttons
        for name, cx, color in (("c_decline", r.right() - 96, RED), ("c_accept", r.right() - 38, GREEN)):
            c = QPointF(cx, cy)
            pressed = self.pressed == name
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color.darker(130) if pressed else color)
            p.drawEllipse(c, 22, 22)
            if name == "c_accept":
                self._draw_camera_icon(p, c, 20, FG)
            else:
                self._draw_phone_down(p, c, 20, FG)
            self.buttons[name] = QRectF(c.x() - 24, c.y() - 24, 48, 48)
        QTimer.singleShot(40, self.update)          # keep the pulse moving

    def _draw_phone_down(self, p, c, s, color):
        p.save()
        p.translate(c)
        p.setPen(QPen(color, s * 0.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        path.moveTo(-s * 0.42, s * 0.08)
        path.cubicTo(-s * 0.2, -s * 0.18, s * 0.2, -s * 0.18, s * 0.42, s * 0.08)
        p.drawPath(path)
        p.restore()

    def _draw_bubble_icon(self, p, c, s, color):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QRectF(c.x() - s * 0.5, c.y() - s * 0.42, s, s * 0.78))
        p.drawPolygon(QPolygonF([QPointF(c.x() - s * 0.3, c.y() + s * 0.2), QPointF(c.x() - s * 0.42, c.y() + s * 0.5),
                                 QPointF(c.x() - s * 0.05, c.y() + s * 0.3)]))

    def add_friend(self, code=""):
        res = add_friend_dialog(code, pref("my_code"))
        if not res:
            return
        code, name = res
        self._save_friend(code, name)
        self.show_alert("ok", f"{name} added", "Ctrl+Alt+F to call or message", GREEN, 2600)

    def remove_friend(self):
        from PySide6.QtWidgets import QInputDialog
        fr = self.friends()
        if not fr:
            return
        labels = [f"{f['name']}  ({CALL.pretty_code(f['code'])})" for f in fr]
        item, ok = QInputDialog.getItem(None, "Remove a friend", "Remove:", labels, 0, False)
        if ok and item:
            gone = fr[labels.index(item)]
            set_pref("friends", [f for f in fr if f["code"] != gone["code"]])

    def change_name(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(None, "Your name", "The name your friends see when you call or message:",
                                        text=pref("my_name") or default_name())
        if ok and name.strip():
            set_pref("my_name", name.strip()[:40])
            if self.phone:
                self.phone.set_name(pref("my_name"))

    def set_camera(self, name):
        set_pref("camera_name", name)
        if self.phone:
            self.phone.set_camera(name)
        if self.mode == "mirror":                      # show the new camera straight away
            self.mirror.stop()
            self.mirror_img, self.mirror_err = None, ""
            self.mirror.start()
        self.show_alert("ok", "Camera", name or "Windows default", GREEN, 2000)

    def set_relay(self):
        res = relay_dialog(pref("relay"))
        if res is None:
            return
        set_pref("relay", res or None)
        if self.phone and pref("calls_on") and not self.callst:
            self.start_phone()                        # reconnect with the new relay
        self.show_alert("ok", "Call relay", "Saved" if res else "Using the free PeerJS relay", GREEN, 2200)

    def set_calls(self, on):
        set_pref("calls_on", bool(on))
        if on:
            self.start_phone()
        elif self.phone:
            self.phone.stop()

    # ── mirror ───────────────────────────────────────────────────────────
    def open_mirror(self):
        if self.mode in ("video", "ring", "call"):
            return
        if self.mode == "search":
            self.close_search(restore=False)
        self.alert_timer.stop()
        self.mirror_img, self.mirror_err = None, ""
        self._mirror_at = time.monotonic()
        self.mode = "mirror"
        self.mirror.start()
        self.mirror_timer.start(MIRROR_MINUTES * 60 * 1000)
        log("mirror: on")
        self.animate()

    def close_mirror(self, animate=True):
        self.mirror.stop()
        self.mirror_timer.stop()
        self.mirror_img = None
        if self.mode == "mirror":
            self.mode = "expanded" if (self.hovering and animate) else "compact"
            log("mirror: off")
            if animate:
                self.animate()

    def _on_mirror_frame(self, img):
        if self.mode == "mirror":
            self.mirror_img = img
            self.update()

    def _on_mirror_failed(self, msg):
        log(f"mirror: {msg}")
        self.mirror_err = msg
        self.mirror.stop()
        self.update()

    def draw_mirror(self, p, r):
        area = QRectF(r.left() + 8, r.top() + 8, r.width() - 16, r.height() - 16)
        clip = QPainterPath()
        clip.addRoundedRect(area, 18, 18)
        p.save()
        p.setClipPath(clip)
        p.fillRect(area, QColor(18, 18, 22))
        img = self.mirror_img
        if img is not None:
            # fill the area (cut the edges off rather than leave bars)
            s = max(area.width() / img.width(), area.height() / img.height())
            w, h = img.width() * s, img.height() * s
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(QRectF(area.center().x() - w / 2, area.center().y() - h / 2, w, h), img)
        p.restore()
        if img is None:
            p.setPen(RED if self.mirror_err else DIM)
            p.setFont(font(13))
            p.drawText(area, Qt.AlignmentFlag.AlignCenter, self.mirror_err or "Starting camera…")
            if not self.mirror_err:
                self._draw_camera_icon(p, QPointF(area.center().x(), area.center().y() - 30), 22, DIM)
        # "camera on" dot, so it's always clear the camera is running
        if img is not None:
            pill = QRectF(area.left() + 10, area.top() + 10, 92, 22)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 120))
            p.drawRoundedRect(pill, 11, 11)
            p.setBrush(GREEN)
            p.drawEllipse(QPointF(pill.left() + 12, pill.center().y()), 4, 4)
            p.setPen(FG)
            p.setFont(font(11, QFont.Weight.Medium))
            p.drawText(QRectF(pill.left() + 21, pill.top(), pill.width() - 24, pill.height()),
                       Qt.AlignmentFlag.AlignVCenter, "Camera on")
        # close button
        c = QPointF(area.right() - 21, area.top() + 21)
        hit = QRectF(c.x() - 15, c.y() - 15, 30, 30)
        self.buttons["m_close"] = hit
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 150 if self.pressed != "m_close" else 210))
        p.drawEllipse(c, 13, 13)
        p.setPen(QPen(FG, 2))
        p.drawLine(c + QPointF(-4.5, -4.5), c + QPointF(4.5, 4.5))
        p.drawLine(c + QPointF(4.5, -4.5), c + QPointF(-4.5, 4.5))

    def _draw_camera_icon(self, p, c, s, color):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        body = QRectF(c.x() - s * 0.55, c.y() - s * 0.33, s * 0.8, s * 0.66)
        p.drawRoundedRect(body, s * 0.14, s * 0.14)
        p.drawPolygon(QPolygonF([QPointF(body.right() + s * 0.04, c.y()),
                                 QPointF(c.x() + s * 0.55, c.y() - s * 0.28),
                                 QPointF(c.x() + s * 0.55, c.y() + s * 0.28)]))

    def _draw_buds_icon(self, p, c, s, color):
        """A pair of earbuds: round heads with stems pointing down and out."""
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        for side in (-1, 1):
            hx, hy = c.x() + side * s * 0.25, c.y() - s * 0.2
            p.drawEllipse(QPointF(hx, hy), s * 0.21, s * 0.21)
            p.save()
            p.translate(hx + side * s * 0.1, hy + s * 0.05)
            p.rotate(-side * 12)
            p.drawRoundedRect(QRectF(-s * 0.075, 0, s * 0.15, s * 0.52), s * 0.075, s * 0.075)
            p.restore()

    # ── earbuds ──────────────────────────────────────────────────────────
    @staticmethod
    def _buds_color(pct):
        return DIM if pct < 0 else (RED if pct <= 20 else ORANGE if pct <= 40 else GREEN)

    def on_buds_connected(self, name, pct):
        self.buds = (name, pct)
        self._buds_warned = set()
        self.show_alert("buds", name, f"{pct}%" if pct >= 0 else "Connected", self._buds_color(pct), 3500)

    def on_buds_battery(self, name, pct):
        self.buds = (name, pct)
        for level in (20, 10):
            if pct <= level and level not in self._buds_warned:
                self._buds_warned.add(level)
                self.show_alert("buds", name, f"Low battery · {pct}%", RED, 4500)
                break

    def on_buds_gone(self, name):
        self.buds = None
        self.show_alert("buds", name, "Disconnected", DIM, 2200)

    # ── seeking (drag the progress bar) ───────────────────────────────────
    def _scrub_to(self, x):
        t = self._seek_rect
        if t is None or not t.width():
            return
        self._scrub = max(0.0, min(1.0, (x - t.left()) / t.width()))
        self.update()

    def _seek_to(self, frac):
        self._scrub = None
        dur = (self.m or {}).get("duration") or 0
        if not dur:
            return
        pos = max(0.0, min(dur - 0.5, frac * dur))
        app = self.m["key"][2] if self.m.get("key") else None
        if self.listen and self.listen.guest_control("seek", pos):
            app = None                           # the host seeks; everyone follows
        else:
            self.media.control("seek", pos, app=app)
        if self._spotify_ready() and app and "spotify" in str(app).lower():
            self.spotify.seek(pos)           # Spotify's own API too, in case Windows' seek is ignored
        self.pos_base, self.pos_stamp = pos, time.monotonic()
        self._seek_hold = (pos, time.monotonic())
        self.line_idx = -2                   # lyrics jump to the new spot straight away
        log(f"seek: {X.fmt_duration(pos)} in {app}")
        self.update()

    # ── Gemini ────────────────────────────────────────────────────────────
    def _ai_row(self, q):
        if not (self.ai and self.ai.has_key()):
            return {"kind": "ai_setup", "title": "Ask Gemini: " + q, "target": q,
                    "sub": "Set up Gemini first - free key from Google AI Studio  ·  Enter"}
        bits = []
        if self.m and (AI.wants_song(q) or self.playing()):
            bits.append(f"knows {self.m.get('title') or 'your song'}")
        if AI.wants_clip(q) and QGuiApplication.clipboard().text().strip():
            bits.append("reads what you copied")
        return {"kind": "ai", "title": "Ask Gemini: " + q, "target": q,
                "sub": "Gemini" + ("  ·  " + "  ·  ".join(bits) if bits else "  ·  AI answer right here")}

    def _ai_context(self):
        now = datetime.now()
        asked = " ".join(t for role, t in self.ai_hist if role == "user")
        out = [f"Now: {now:%A %d %B %Y, %H:%M} (user's local time)."]
        if self.m:
            state = "playing" if self.playing() else "paused"
            out.append(f'Song {state} now: "{self.m.get("title", "")}" by {self.m.get("artist", "") or "unknown"}'
                       + (f' (album: {self.m["album"]})' if self.m.get("album") else "")
                       + f" at {X.fmt_duration(self.cur_pos())}.")
            lyr = self.m.get("lyrics") or []
            if lyr and AI.wants_song(asked):
                lines, last = [], None
                for _, ln in lyr:
                    ln = (ln or "").strip()
                    if ln and ln != last:
                        lines.append(ln)
                    last = ln
                out.append("Its lyrics:\n" + "\n".join(lines)[:6000])
                if self.cur_line and self.cur_line != "♪":
                    out.append(f'The line being sung right now: "{self.cur_line}"')
            elif AI.wants_song(asked):
                out.append("(No lyrics were found for this song.)")
        else:
            out.append("No music is playing.")
        if AI.wants_clip(asked):
            clip = QGuiApplication.clipboard().text().strip()
            if clip:
                out.append("Text the user copied (clipboard):\n<<<\n" + clip[:8000] + "\n>>>")
        if AI.DAY_WORDS.search(asked) and self.events:
            evs = sorted(self.events, key=lambda e: e["start"])[:15]
            out.append("User's calendar (next 7 days):\n" + "\n".join(
                f"- {e['start']:%a %d %b}" + ("" if e.get("all_day") else f" {e['start']:%H:%M}")
                + f": {e['title']}" for e in evs))
        return "\n\n".join(out)

    def start_ai(self, q):
        if not q:
            return
        if not (self.ai and self.ai.has_key()):
            self.connect_gemini()
            return
        if self.ai_state in ("thinking", "streaming"):
            return
        if self.ai_text and self.ai_state == "done":
            self.ai_hist.append(("model", self.ai_text))
        self.search_kind = "ai"
        self.results = []
        self.ai_hist = [(role, t) for role, t in self.ai_hist if t]
        self.ai_hist.append(("user", q))
        self.ai_hist = self.ai_hist[-12:]
        while self.ai_hist and self.ai_hist[0][0] != "user":
            self.ai_hist.pop(0)
        self.ai_text, self.ai_state = "", "thinking"
        self.ai_scroll, self.ai_follow = 0.0, True
        self.ai_rid += 1
        self.edit.blockSignals(True)
        self.edit.clear()
        self.edit.blockSignals(False)
        self._set_placeholder()
        self.ai_pulse.start()
        self.ai.ask(self.ai_rid, list(self.ai_hist), self._ai_context(), image=self.ai_image)
        log(f"gemini: asked ({len(q)} chars, turn {len(self.ai_hist) // 2 + 1})")
        self.animate(keep_fade=True)
        self.update()

    def _ai_reset(self):
        self.ai_rid += 1                     # ignore answers still on their way
        self.ai_hist, self.ai_text, self.ai_state = [], "", "idle"
        self.ai_image = None
        self._ai_doc_src = None
        self.ai_pulse.stop()

    def on_ai_chunk(self, rid, text):
        if rid != self.ai_rid:
            return
        self.ai_text, self.ai_state = text, "streaming"
        self.ai_pulse.stop()
        self._ai_refresh()

    def on_ai_done(self, rid, text):
        if rid != self.ai_rid:
            return
        self.ai_text = text or self.ai_text or "Gemini didn't send an answer - try asking again."
        self.ai_state = "done"
        self.ai_pulse.stop()
        self._ai_refresh()

    def on_ai_failed(self, rid, msg):
        if rid != self.ai_rid:
            return
        self.ai_text, self.ai_state = msg, "error"
        if self.ai_hist and self.ai_hist[-1][0] == "user":
            self._ai_failed_q = self.ai_hist[-1][1]
            self.ai_hist[-1] = ("user", "")        # placeholder: keeps the panel, not sent again
        self.ai_pulse.stop()
        self._ai_refresh()

    def _ai_refresh(self):
        if self.mode != "search" or self.search_kind != "ai":
            return
        if self.ai_follow:
            self.ai_scroll = max(0.0, self._ai_doc_h() - AI_PANEL_MAX) if self.ai_state == "streaming" else \
                self.ai_scroll
        self.animate(keep_fade=True)
        self.update()

    def _ai_document(self):
        src = (self.ai_text, self.ai_state)
        if self._ai_doc is None or self._ai_doc_src != src:
            doc = QTextDocument()
            doc.setDocumentMargin(0)
            doc.setDefaultFont(font(13.5))
            doc.setTextWidth(SEARCH_WIDTH - 44)
            if self.ai_state == "error":
                doc.setPlainText(self.ai_text)
            else:
                doc.setMarkdown(self.ai_text)
                blk = doc.begin()               # a little air between paragraphs and list items
                cur = QTextCursor(doc)
                while blk.isValid():
                    fmt = blk.blockFormat()
                    fmt.setLineHeight(118, 1)   # 1 = proportional height
                    fmt.setBottomMargin(2 if blk.textList() and blk.next().isValid() and blk.next().textList() else 7)
                    cur.setPosition(blk.position())
                    cur.setBlockFormat(fmt)
                    blk = blk.next()
            self._ai_doc, self._ai_doc_src = doc, src
        return self._ai_doc

    def _ai_doc_h(self):
        if not self.ai_text:
            return 22.0
        return self._ai_document().size().height()

    def _ai_view_h(self):
        return min(AI_PANEL_MAX, max(22.0, self._ai_doc_h()))

    def _ai_scroll_by(self, dy):
        top = max(0.0, self._ai_doc_h() - self._ai_view_h())
        self.ai_scroll = max(0.0, min(top, self.ai_scroll + dy))
        self.ai_follow = self.ai_scroll >= top - 2
        self.update()

    def wheelEvent(self, e):
        if self.mode == "search" and self.search_kind == "ai" and self.ai_hist:
            self._ai_scroll_by(-e.angleDelta().y() / 2)
            return
        dy = e.angleDelta().y() or e.angleDelta().x()
        if not dy or self.mode not in ("expanded", "compact", "level", "alert"):
            super().wheelEvent(e)
            return
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:      # Ctrl + scroll: volume
            self._wheel_acc += dy
            steps = int(self._wheel_acc / 120)
            if steps:
                self._wheel_acc -= steps * 120
                self._volume_step(2 * steps)
            e.accept()
            return
        if self.mode != "expanded" or not self.m:
            e.accept()
            return
        now = time.monotonic()                    # scroll: switch pages (one page per gesture)
        if now - self._wheel_at > 0.45:
            self._wheel_acc = 0.0
        self._wheel_acc += dy
        if abs(self._wheel_acc) >= 60 and now - getattr(self, "_page_flip_at", 0) > 0.45:
            self.set_page("home" if self._wheel_acc > 0 else "music")
            self._page_flip_at = now
            self._wheel_acc = 0.0
        self._wheel_at = now
        e.accept()

    def _volume_step(self, pct):
        v = self.audio.step(pct) if self.audio else None
        if v is None:
            return
        self._vol_last = v                        # our own change: don't also pop the level pill
        if self.mode == "expanded":
            self._vol_flash = (v[0], v[1], time.monotonic())
            self.update()
            QTimer.singleShot(1500, self.update)
        else:
            self.show_level("volume", v[0], v[1])

    def _ai_copy(self):
        doc = self._ai_document()
        QGuiApplication.clipboard().setText(doc.toPlainText())
        self._ai_copied_at = time.monotonic()
        QTimer.singleShot(1300, self.update)
        self.update()

    def _ai_button(self, name):
        if name == "copy" and self.ai_text and self.ai_state != "error":
            self._ai_copy()
        elif name == "new":
            self._ai_reset()
            self._set_placeholder()
            self._on_query("")
            self.edit.setFocus()
            self.animate(keep_fade=True)
        elif name == "retry":
            q = getattr(self, "_ai_failed_q", "")
            self.ai_text, self.ai_state = "", "idle"
            if q:
                self.start_ai(q)
        elif name == "key":
            self.connect_gemini()

    def _draw_sparkle(self, p, c, s, color=None):
        """Gemini-style four-point star."""
        path = QPainterPath()
        path.moveTo(c.x(), c.y() - s)
        path.quadTo(c.x(), c.y(), c.x() + s, c.y())
        path.quadTo(c.x(), c.y(), c.x(), c.y() + s)
        path.quadTo(c.x(), c.y(), c.x() - s, c.y())
        path.quadTo(c.x(), c.y(), c.x(), c.y() - s)
        if color is None:
            g = QLinearGradient(QPointF(c.x() - s, c.y() - s), QPointF(c.x() + s, c.y() + s))
            g.setColorAt(0, QColor(66, 133, 244))
            g.setColorAt(0.5, QColor(155, 114, 203))
            g.setColorAt(1, QColor(217, 101, 112))
            p.fillPath(path, QBrush(g))
        else:
            p.fillPath(path, color)

    def draw_ai(self, p, r):
        pad = 22
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.drawLine(QPointF(r.left() + 16, r.top() + 54), QPointF(r.right() - 16, r.top() + 54))
        # the question
        q = next((t for role, t in reversed(self.ai_hist) if role == "user"), "") \
            or getattr(self, "_ai_failed_q", "")
        turns = sum(1 for role, t in self.ai_hist if role == "user" and t)
        fq = font(12, QFont.Weight.DemiBold)
        p.setFont(fq)
        p.setPen(DIM)
        lead = ("Follow-up: " if turns > 1 else "") + q
        p.drawText(QRectF(r.left() + pad, r.top() + 60, r.width() - 2 * pad, 20),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(fq).elidedText(lead, Qt.TextElideMode.ElideRight, int(r.width() - 2 * pad)))
        # the answer
        area = QRectF(r.left() + pad, r.top() + 86, r.width() - 2 * pad, self._ai_view_h())
        if not self.ai_text:
            t = time.monotonic()
            for i in range(3):
                a = 0.35 + 0.65 * max(0.0, math.sin(t * 5 - i * 0.7))
                col = QColor.fromHslF((0.6 + 0.05 * i) % 1, 0.7, 0.65, a)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawEllipse(QPointF(area.left() + 5 + i * 14, area.top() + 11), 4, 4)
            p.setPen(DIM)
            p.setFont(font(12.5))
            p.drawText(QRectF(area.left() + 48, area.top(), 300, 22), Qt.AlignmentFlag.AlignVCenter, "Thinking…")
        else:
            doc = self._ai_document()
            p.save()
            p.setClipRect(area)
            p.translate(area.left(), area.top() - self.ai_scroll)
            ctx = QAbstractTextDocumentLayout.PaintContext()
            pal = ctx.palette
            pal.setColor(QPalette.ColorRole.Text, RED if self.ai_state == "error" else FG)
            pal.setColor(QPalette.ColorRole.Link, BLUE)
            ctx.palette = pal
            ctx.clip = QRectF(0, self.ai_scroll, area.width(), area.height())
            doc.documentLayout().draw(p, ctx)
            p.restore()
            if self._ai_doc_h() > area.height() + 1:       # fades + scroll hint
                for top, edge in ((self.ai_scroll > 1, area.top()), (self.ai_scroll < self._ai_doc_h()
                                                                       - area.height() - 1, area.bottom())):
                    if not top:
                        continue
                    down = edge == area.bottom()
                    g = QLinearGradient(QPointF(0, edge - (18 if down else 0)), QPointF(0, edge + (0 if down else 18)))
                    bg = QColor(BG) if not pref("glass") else QColor(16, 16, 20)
                    clear = QColor(bg)
                    clear.setAlpha(0)
                    g.setColorAt(0, clear if down else bg)
                    g.setColorAt(1, bg if down else clear)
                    p.fillRect(QRectF(r.left(), edge - (18 if down else 0), r.width(), 18), QBrush(g))
        # bottom bar
        by = area.bottom() + 10
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))
        p.drawLine(QPointF(r.left() + 16, by), QPointF(r.right() - 16, by))
        fb = font(11.5, QFont.Weight.Medium)
        p.setFont(fb)
        status = {"thinking": "Gemini is thinking…", "streaming": "Gemini is writing…",
                  "error": "Something went wrong",
                  "done": ("Gemini Flash" if pref("ai_speed") == "smart" else "Gemini Flash-Lite")
                  + "  ·  can make mistakes"}.get(self.ai_state, "Gemini")
        if self.ai_state == "done" and self._ai_doc_h() > self._ai_view_h() + 1:
            status = "Scroll for more  ·  Gemini"
        p.setPen(DIM)
        p.drawText(QRectF(r.left() + pad, by + 4, 260, 26), Qt.AlignmentFlag.AlignVCenter, status)
        x = r.right() - pad
        copied = time.monotonic() - getattr(self, "_ai_copied_at", -9) < 1.2
        buttons = []
        if self.ai_state == "error":
            if "key" in self.ai_text.lower():
                buttons.append(("key", "Change key"))
            buttons.append(("retry", "Try again"))
        elif self.ai_state == "done":
            buttons += [("new", "New chat"), ("copy", "Copied ✓" if copied else "Copy")]
        for name, label in reversed(buttons):
            w = QFontMetrics(fb).horizontalAdvance(label) + 22
            rect = QRectF(x - w, by + 6, w, 22)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 34 if name != "copy" or not copied else 20))
            p.drawRoundedRect(rect, 11, 11)
            p.setPen(GREEN if (name == "copy" and copied) else FG)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
            self.ai_buttons[name] = rect
            x -= w + 8

    def connect_gemini(self):
        if self.mode == "search":
            self.close_search(restore=False)
        key = gemini_dialog(pref("gemini_key"))
        if key is None:
            return
        set_pref("gemini_key", key)
        if key and self.ai:
            self.show_alert("event", "Checking your Gemini key…", "", BLUE, 20000)
            self.ai.check_key()
            self._tr_request()

    def on_ai_key(self, ok, msg):
        if self.mode == "alert":
            self.alert_timer.stop()
            self.mode = "compact"
        self.show_alert("ok" if ok else "low", "Gemini connected" if ok else "Gemini", msg,
                        GREEN if ok else RED, 2600 if ok else 4000)

    # ── lyric translation ────────────────────────────────────────────────
    def _tr_under(self):
        return pref("lyrics_translate") == "under" and self.tr["status"] in ("pending", "done") \
            and self.tr["key"] == self._tr_key()

    def _tr_key(self):
        if not self.m:
            return None
        return (self.m.get("title", ""), self.m.get("artist", ""), pref("translate_to"))

    def _tr_line(self, idx):
        if idx < 0 or self.tr["status"] not in ("done", "pending") or self.tr["key"] != self._tr_key():
            return ""
        lines = self.tr["lines"] or []
        return lines[idx].strip() if idx < len(lines) else ""

    def _tr_request(self):
        """Translate this song's lyrics once (when the option is on)."""
        key = self._tr_key()
        lyr = (self.m or {}).get("lyrics") or []
        if pref("lyrics_translate") == "off" or not key or not lyr or not (self.ai and self.ai.has_key()):
            if self.tr["key"] != key:
                self.tr = {"key": key, "lines": None, "status": "off"}
            return
        if self.tr["key"] == key and self.tr["status"] in ("pending", "done", "same"):
            return
        cached = self._tr_cache.get(key)
        if cached is None:
            cached = load_translation(key)
        if cached is not None:
            self._apply_translation(key, cached, save=False)
            return
        self.tr = {"key": key, "lines": [""] * len(lyr), "status": "pending"}
        now_idx = bisect.bisect_right([t for t, _ in lyr], self.cur_pos() + LYRICS_OFFSET) - 1
        self.ai.translate_lyrics(key, key[0], key[1], [ln for _, ln in lyr], key[2], start=max(0, now_idx))
        log(f"gemini: translating lyrics of {key[0]!r} to {key[2]}")
        self.line_idx = -2
        if self.mode == "expanded":
            self.animate(keep_fade=True)

    def on_tr_part(self, key, part):
        """Lines arriving one by one: show each as soon as it's there."""
        if self.tr["key"] != key or self.tr["status"] != "pending" or self.tr["lines"] is None:
            return
        for i, text in part.items():
            if 0 <= i < len(self.tr["lines"]):
                self.tr["lines"][i] = text
        if self.line_idx in part:
            self.line_idx = -2             # the line being sung just got its translation

    def on_translated(self, key, result):
        if result is None:
            if self.tr["key"] == key:
                self.tr = {"key": key, "lines": None, "status": "failed"}
                if self.mode == "expanded":
                    self.animate(keep_fade=True)
            return
        lyr = (self.m or {}).get("lyrics") or [] if key == self._tr_key() else []
        complete = isinstance(result, str) or not lyr or all(
            t or not (ln or "").strip() or ln.strip() == "♪" for t, (_, ln) in zip(result, lyr))
        self._apply_translation(key, result, save=complete)   # half-finished ones are retried next time

    def _apply_translation(self, key, result, save):
        if len(self._tr_cache) > 30:
            for old in list(self._tr_cache)[:15]:
                self._tr_cache.pop(old, None)
        self._tr_cache[key] = result
        if save:
            save_translation(key, result)
        if key != self._tr_key():
            return
        if result == "same":
            self.tr = {"key": key, "lines": None, "status": "same"}
        else:
            self.tr = {"key": key, "lines": list(result), "status": "done"}
        self.line_idx = -2                 # redraw the current line with its translation
        if self.mode in ("expanded", "compact"):
            self.animate(keep_fade=True)

    def set_translate(self, mode=None, lang=None):
        if mode is not None:
            set_pref("lyrics_translate", mode)
        if lang is not None:
            set_pref("translate_to", lang)
        self.cur_tr = ""
        self.line_idx = -2
        if pref("lyrics_translate") != "off" and not (self.ai and self.ai.has_key()):
            self.connect_gemini()
            return
        self._tr_request()
        self.animate(keep_fade=True)

    # ── extras ────────────────────────────────────────────────────────────
    def _timer_value(self):
        if not self.timer:
            return 0
        if self.timer["kind"] == "timer":
            return max(0.0, self.timer["end"] - time.monotonic())
        return time.monotonic() - self.timer["start"]

    def _next_event(self):
        """What to show: a meeting happening now or later today first, then today's all-day
        events, then whatever comes next this week."""
        now = datetime.now()
        live = [e for e in self.events if e.get("end", e["start"] + timedelta(hours=1)) > now
                and e["start"] <= now + timedelta(days=7)]
        if not live:
            return None
        today_timed = [e for e in live if not e.get("all_day") and e["start"].date() <= now.date()]
        if today_timed:
            return min(today_timed, key=lambda e: e["start"])
        today_all = [e for e in live if e.get("all_day") and e["start"].date() <= now.date()]
        if today_all:
            return today_all[0]
        return min(live, key=lambda e: e["start"])

    def _event_label(self, ev, now):
        st = ev["start"]
        days = (st.date() - now.date()).days
        if ev.get("all_day"):
            day = "Today" if days <= 0 else ("Tomorrow" if days == 1 else f"{st:%a %d %b}")
            extra = sum(1 for e in self.events if e.get("all_day") and e is not ev
                        and e["start"].date() == st.date())
            return f"{day}  ·  {ev['title']}" + (f"  +{extra} more" if extra else "")
        if st <= now < ev.get("end", st):
            return f"Now  ·  {ev['title']}"
        hm = f"{st:%H:%M}" if CLOCK_24H else f"{st.hour % 12 or 12}:{st.minute:02d} {st:%p}"
        day = "" if days == 0 else ("Tomorrow " if days == 1 else f"{st:%a} ")
        return f"{day}{hm}  {ev['title']}"

    def _tick_extras(self):
        now = datetime.now()
        # theme
        th = pref("theme")
        th = X.auto_theme(now, self.weather["code"] if self.weather else None) if th == "auto" else \
            (None if th == "off" else th)
        old_theme = self.fx.theme
        self.fx.set_theme(th)
        # battery saver: fewer particles, slower frames, a lighter glow
        b = self.batt
        self.saver = bool(pref("battery_saver") and b and not b.power_plugged)
        self.fx.density = 0.45 if self.saver else 1.0
        want = 50 if self.saver else 33
        if self.vis_timer.interval() != want:
            self.vis_timer.setInterval(want)
        # dim a little late at night
        op = 0.82 if (pref("night_dim") and X.is_night(now) and not self.hovering
                      and self.mode == "compact") else 1.0
        if not self._circle and abs(self.windowOpacity() - op) > 0.01:   # (hidden during Circle to Search)
            self.setWindowOpacity(op)
        # downloads
        active, finished = self.downloads.check()
        was = bool(self.dl_active)
        self.dl_active = active
        for f in finished:
            self.show_alert("download", "Download complete", os.path.basename(f), BLUE, 4500,
                            action=lambda f=f: open_folder(f))
        # timer
        if self.timer and self.timer["kind"] == "timer" and self._timer_value() <= 0:
            total = self.timer["total"]
            was_break = self.timer.get("break")
            self.timer = None
            X.play_alarm()
            if self.mode == "expanded" and not self.pinned:
                self.mode = "compact"
            sub = X.nice_duration(total)
            got = self._pet_earn("focus", int(total // 1500) or (1 if total >= 600 else 0))
            if got:
                sub += f"  ·  +{PET.banana_count(got)} for {self.pet.state.name}"
                self.pet.break_until = time.time() + 600       # step away now: a bonus banana
            self.show_alert("timer", "Break's over" if was_break else "Time's up", sub, ORANGE, 8000,
                            action=lambda: None)
        # focus
        self._tick_focus()
        # reminders
        self._check_reminders()
        # calendar
        todays = [e for e in self.events if e.get("all_day") and e["start"].date() <= now.date() < e["end"].date()]
        if todays and now.hour >= 8 and ("day", now.date()) not in self._event_alerted:
            self._event_alerted.add(("day", now.date()))       # one morning heads-up for all-day events
            names = ", ".join(e["title"] for e in todays[:3]) + (f" +{len(todays) - 3}" if len(todays) > 3 else "")
            self.show_alert("event", "Today", names, ORANGE, 7000, action=lambda: None)
        for ev in self.events:
            if ev.get("all_day"):
                continue
            mins = (ev["start"] - now).total_seconds() / 60
            for stage, lo, hi, label in ((5, 4.0, 5.3, "In 5 min"), (0, -0.6, 0.6, "Starting now")):
                key = (ev["uid"], stage)
                if lo <= mins <= hi and key not in self._event_alerted:
                    self._event_alerted.add(key)
                    self.show_alert("event", label, ev["title"], ORANGE, 7000, action=lambda: None)
        # compact pill width follows what it shows
        if self.mode == "compact" and not self.playing() and \
                (self.target_size() != self.size() or old_theme != self.fx.theme or was != bool(active)) \
                and self.anim.state() != QVariantAnimation.State.Running:
            self.animate(keep_fade=True)

    def on_weather(self, data):
        self.weather = data
        if self.mode == "compact" and self.anim.state() != QVariantAnimation.State.Running:
            self.animate(keep_fade=True)
        self.update()

    def on_events(self, events):
        self.events = events or []
        self.update()

    def on_calendar_status(self, ok, msg):
        """Runs on the island's own thread (connected as a bound method, so Qt queues it)."""
        if not self._cal_announce and (ok or getattr(self, "_cal_failed_once", False)):
            return
        if not ok:
            self._cal_failed_once = True        # tell once, not every 10 minutes
        else:
            self._cal_failed_once = False
        self._cal_announce = False
        if self.mode == "search":
            self.close_search(restore=False)
        if self.mode == "expanded" and not self.pinned:
            self.mode = "compact"
        self.show_alert("event" if ok else "error", "Calendar connected" if ok else "Calendar problem",
                        msg, GREEN if ok else RED, 4500)

    def on_brightness(self, value):
        self.show_level("brightness", value, False)

    def _poll_volume(self):
        if not self.isVisible() or not self.audio.ok and not IS_WINDOWS:
            return
        v = self.audio.volume()
        if v is None:
            return
        if self._vol_last is not None and v != self._vol_last:
            self.show_level("volume", v[0], v[1])
        self._vol_last = v

    def show_level(self, kind, value, muted):
        if self.mode in ("search", "expanded", "video", "mirror", "ring", "call") or not self.isVisible():
            return
        self.level_info = (kind, int(value), bool(muted))
        if self.mode != "level":
            self.alert_action = None
            self.mode = "level"
            self.animate()
        else:
            self.update()
        self.alert_timer.start(1500)

    def _on_clipboard(self):
        try:
            md = QGuiApplication.clipboard().mimeData()
            if md is None or not md.hasText():
                return
            if any("ExcludeClipboardContentFromMonitorProcessing" in f or "CanIncludeInClipboardHistory" in f
                   for f in md.formats()):
                return                       # password managers ask apps not to record this
            text = md.text()
        except Exception:
            return
        if not text.strip() or len(text) > 20000:
            return
        if text == self._ignore_clip:
            self._ignore_clip = None
        self.clips = [c for c in self.clips if c["text"] != text]
        self.clips.insert(0, {"text": text, "t": time.time()})
        del self.clips[50:]

    def _clip_results(self, q):
        ql = q.lower()
        out = []
        for c in self.clips:
            if ql and ql not in c["text"].lower():
                continue
            one = " ".join(c["text"].split())
            out.append({"kind": "clip", "title": one[:300], "value": c["text"],
                        "sub": f"{_ago(c['t'])}  ·  {len(c['text'])} characters  ·  Enter pastes, Ctrl+Enter copies"})
            if len(out) >= 7:
                break
        if not out:
            out = [{"kind": "empty", "title": "No match" if self.clips else "Nothing copied yet",
                    "sub": "Copy some text (Ctrl+C) and it shows up here" if not self.clips else q}]
        return out

    def _snow_text(self, fnt, text, x, cy):
        """Tell the snow where the clock digits are, so flakes can settle on them."""
        if self.fx.theme != "winter" and not any(any(c) for c in self.fx.caps.values()):
            return
        if self.anim.state() == QVariantAnimation.State.Running:
            return
        fm = QFontMetrics(fnt)
        baseline = cy - fm.height() / 2 + fm.ascent()
        key = (text, fnt.pixelSize(), round(x), round(baseline))
        tops = self._text_cache.get(key)
        if tops is None:
            path = QPainterPath()
            path.addText(QPointF(x, baseline), fnt, text)
            b = path.boundingRect()
            tops = X.glyph_tops(path, b.left(), b.right(), b.top() - 1, b.bottom())
            if len(self._text_cache) > 20:
                self._text_cache.clear()
            self._text_cache[key] = tops
        self.fx.set_text(key, tops, max(1.6, fnt.pixelSize() * 0.09))
        self._snow_done = True

    # shelf (drag files onto the island)
    def _save_shelf(self):
        save_settings(shelf=self.shelf)

    def dragEnterEvent(self, e):
        md = e.mimeData()
        if e.source() is self or not md.hasUrls() or not any(u.isLocalFile() for u in md.urls()):
            return
        e.acceptProposedAction()
        self.drop_hover = True
        self.collapse_timer.stop()
        if self.mode in ("compact", "alert", "level"):
            self.alert_timer.stop()
            self.mode = "expanded"
        self.animate()

    def dragLeaveEvent(self, e):
        self.drop_hover = False
        self.animate()
        if not self.hovering:
            self.collapse_timer.start()

    def dropEvent(self, e):
        added = 0
        for u in e.mimeData().urls():
            f = u.toLocalFile()
            if f and f not in self.shelf:
                self.shelf.append(f)
                added += 1
        self.shelf = self.shelf[-8:]
        self._save_shelf()
        self.drop_hover = False
        e.acceptProposedAction()
        self.animate()
        self.collapse_timer.start()

    def _start_shelf_drag(self, i):
        f = self.shelf[i]
        md = QMimeData()
        md.setUrls([QUrl.fromLocalFile(f)])
        drag = QDrag(self)
        drag.setMimeData(md)
        pm = self._file_icon(f)
        if pm:
            drag.setPixmap(pm)
        drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, Qt.DropAction.CopyAction)
        self._shelf_press = None

    # ── video in island ───────────────────────────────────────────────────
    def video_ok(self):
        if self._video_ok is None:
            self._video_ok = IS_WINDOWS and V.webengine_available()
            log(f"video: player available = {self._video_ok}")
        return self._video_ok

    def video_feature_check(self):
        """Called when you switch the feature on: say right away if it can't work."""
        if not IS_WINDOWS:
            return
        if not self.video_ok():
            QTimer.singleShot(1800, lambda: self.show_alert(
                "error", "Video player missing", "Run build_exe.bat again", RED, 4000))

    def _video_tick(self):
        """Watch which window you're in: leave a playing YouTube tab -> video moves into the island,
        come back to it -> the video goes back to the tab."""
        if not IS_WINDOWS:
            return
        if not pref("video_pip"):
            if self.vmode:
                self._video_close(resume=True)
            return
        if self.mode in ("mirror", "ring", "call"):
            return
        title, hwnd, pid = V.foreground_info()
        if pid == os.getpid():
            return                                      # you clicked the island itself
        now = time.monotonic()
        if self.vmode:
            if self.yt and V.title_in_window(self.yt["title"], title):
                if self._vt_back is None:
                    self._vt_back = now
                elif now - self._vt_back >= 0.25:     # back on the YouTube tab
                    self._vt_back = None
                    self._video_close(resume=True)
            else:
                self._vt_back = None
            return
        m = self.m
        if not (m and m.get("playing") and V.is_browser(m["key"][2])):
            self._vt_left = None
            return
        t = m["title"]
        if V.title_in_window(t, title):              # you're watching it
            self._vt_left = None
            if "youtube" in title.lower():
                if not self.yt or self.yt["title"] != t:
                    self.yt = {"title": t, "artist": m.get("artist", ""), "app": m["key"][2],
                               "vid": None, "hwnd": hwnd, "suppress": False, "bad": False, "looked": False}
                    log(f"video: watching YouTube: '{t[:60]}' ({m['key'][2]})")
                    if self.video_ok():
                        self._vfinder.find(t, m.get("artist", ""))
                else:
                    self.yt["hwnd"], self.yt["suppress"] = hwnd, False
            return
        y = self.yt
        if y and y["title"] == t and not y.get("why_logged"):
            why = ("still looking it up" if not y.get("looked") else "not found" if not y["vid"] else
                   "closed with x" if y["suppress"] else "can't play outside YouTube" if y["bad"] else "")
            if why:
                y["why_logged"] = True
                log(f"video: left the tab but not opening: {why}")
        if y and y["title"] == t and not y["vid"] and y.get("looked") and not y.get("told"):
            y["told"] = True                     # left the tab but we never found the video
            self.show_alert("error", "Video not found", "Couldn't match it on YouTube", RED, 3000)
        if y and y["title"] == t and y["vid"] and not y["suppress"] and not y["bad"] \
                and self.mode not in ("search",) and not self.dragging:
            if self._vt_left is None:
                self._vt_left = now
            elif now - self._vt_left >= 0.5:          # you've left the tab
                self._vt_left = None
                self._video_open()

    def _on_video_found(self, title, vid):
        if not (self.yt and self.yt["title"] == title):
            return
        self.yt["vid"] = vid or None
        self.yt["looked"] = True
        if vid and self.video_ok() and not self.vmode:    # load it quietly so the hand-over is quick
            try:
                if self._vwin is None:
                    self._vwin = V.VideoWindow()
                if self._vwin.vid != vid:
                    self._vwin.load(vid, max(0.0, self.cur_pos()))
            except Exception as e:
                log(f"video: {e}")
                self._video_ok = False

    def _video_open(self):
        y = self.yt
        if not y or not self.video_ok():
            return
        log(f"video: you left the tab, playing '{y['title'][:50]}' ({y['vid']}) in the island")
        try:
            if self._vwin is None:
                self._vwin = V.VideoWindow()
        except Exception as e:
            log(f"video: {e}")
            self._video_ok = False
            return
        pos = max(0.0, self.cur_pos())
        self.show_hint = False
        self.media.control("pause", app=y["app"])
        if self._vwin.vid != y["vid"]:
            self._vwin.load(y["vid"], pos)
        self.vmode = True
        self._v_start = pos
        self.alert_timer.stop()
        self.collapse_timer.stop()
        self.pinned = False
        self.mode = "video"
        self.animate()
        self._v_try_play(0)

    def _v_try_play(self, tries):
        """Ask the player to play every half second until it really is playing (up to ~12 s)."""
        if not self.vmode or self._vwin is None:
            return
        if tries == 0:
            self._v_play_at = time.monotonic()
            self._v_started = False

        def cb(res):
            if not self.vmode:
                return
            if res == "error":
                self._v_fail()
                return
            if res == "playing":
                if not self._v_started:
                    self._v_started = True
                    self._v_play_at = time.monotonic()
                    log(f"video: playing in the island after {tries} tries")
                    QTimer.singleShot(1200, lambda: self._v_verify_pos(0))
                    QTimer.singleShot(4000, self._v_check_error)
                return
            if tries < 24:
                QTimer.singleShot(500, lambda: self._v_try_play(tries + 1))
            else:
                log("video: player didn't start by itself")
                self.show_hint = True
                self.update()
        # until it starts, keep asking for the moment you left the tab
        self._vwin.js("play", self._v_start, cb)

    def _v_verify_pos(self, n):
        """A second after starting, make sure the island really is at the right moment."""
        if not self.vmode or self._vwin is None:
            return

        def cb(st):
            if not self.vmode:
                return
            try:
                st = json.loads(st) if isinstance(st, str) else st
                t = float(st[0])
            except Exception:
                return
            expected = self._v_start + (time.monotonic() - self._v_play_at)
            if abs(t - expected) > 3 and n < 4:
                self._vwin.js("play", expected)
                QTimer.singleShot(1200, lambda: self._v_verify_pos(n + 1))
        self._vwin.js("status", cb=cb)

    def _v_check_error(self):
        if self.vmode and self._vwin is not None:
            self._vwin.js("error", cb=lambda bad: self._v_fail() if bad is True else None)

    def _v_fail(self):
        log("video: YouTube won't play this one outside YouTube")
        if self.yt:
            self.yt["bad"] = True
        self._video_close(resume=True)
        QTimer.singleShot(700, lambda: self.show_alert("error", "Can't play here",
                                                       "This video only plays on YouTube", RED, 3000))

    def _video_close(self, resume=True, focus=False, play=True):
        if not self.vmode:
            return
        self.vmode = False
        y = self.yt
        win = self._vwin

        def finish(st):
            try:
                st = json.loads(st) if isinstance(st, str) else st
                t, was_playing = float(st[0]), bool(st[1])
            except Exception:
                t, was_playing = -1.0, True
            if win is not None:
                win.js("pause")
                win.hide()
            if resume and y:
                if t > 0:
                    act = "seek_play" if (play and was_playing) else "seek"
                    self.media.control(act, t, app=y["app"])
                    self.pos_base, self.pos_stamp = t, time.monotonic()
                elif play:
                    self.media.control("play", app=y["app"])
            if focus and y:
                V.bring_to_front(y.get("hwnd"))
        if win is not None:
            win.js("status", cb=finish)
        else:
            finish(None)
        self.mode = "compact"
        self.animate()

    def _place_video(self):
        win = self._vwin
        if win is None:
            return
        ready = (self.vmode and self.mode == "video" and self.isVisible() and self.size() == SIZE_VIDEO
                 and self.anim.state() != QVariantAnimation.State.Running)
        if ready:
            g = self.geometry()
            win.setGeometry(g.x() + 16, g.y() + 14, VIDEO_W, VIDEO_H)
            if not win.isVisible():
                win.show()
                if IS_WINDOWS:
                    keep_on_top(int(win.winId()))
        elif win.isVisible():
            win.hide()

    def draw_video(self, p, r):
        self.buttons = {}
        vr = QRectF(r.left() + 16, r.top() + 14, VIDEO_W, VIDEO_H)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 20, 24))
        p.drawRoundedRect(vr, 12, 12)
        p.setPen(DIM)
        p.setFont(font(13))
        p.drawText(vr, Qt.AlignmentFlag.AlignCenter, "Loading video…")
        if getattr(self, "show_hint", False):
            p.setPen(ORANGE)
            p.setFont(font(12, QFont.Weight.DemiBold))
            p.drawText(QRectF(r.left() + 18, vr.bottom() + 22, r.width() - 110, 16),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Click the video to play")
        cy = vr.bottom() + 20
        title = self.yt["title"] if self.yt else ""
        f = font(13, QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(FG)
        tw = r.width() - 18 - 92
        p.drawText(QRectF(r.left() + 18, cy - 10, tw, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(f).elidedText(title, Qt.TextElideMode.ElideRight, int(tw)))
        for name, cx, glyph in (("v_back", r.right() - 60, "↩"), ("v_close", r.right() - 26, "✕")):
            c = QPointF(cx, cy)
            hit = QRectF(c.x() - 15, c.y() - 15, 30, 30)
            self.buttons[name] = hit
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 60 if self.pressed == name else 28))
            p.drawEllipse(hit)
            p.setPen(FG)
            p.setFont(font(14, QFont.Weight.DemiBold))
            p.drawText(hit, Qt.AlignmentFlag.AlignCenter, glyph)

    # ── per-frame updates ─────────────────────────────────────────────────
    def vis_tick(self):
        now_m = time.monotonic()
        dt, self._fx_last = now_m - self._fx_last, now_m
        if not self.isVisible():
            return
        if self.fx.active and self.mode != "search":
            self.fx.step(dt, self.width(), self.height())
            self.update()
        # music level for the glow (real output level if we can read it)
        meter = self.audio.level() if self.playing() else 0.0
        raw = meter
        if raw is None:
            raw = sum(self.bars) / len(self.bars) * 0.6 if self.playing() else 0.0
        self.level += (raw - self.level) * (0.55 if raw > self.level else 0.12)
        self._detect_beat(raw, meter is not None, now_m)
        self.beat *= 0.86 if not self.saver else 0.8
        if self.ripples:
            self.ripples = [rp for rp in self.ripples if now_m - rp[0] < 1.1]
            self.update()
        if self.timer and self.mode in ("compact", "expanded"):
            self.update()
        if self._glow_on() and (not self.playing() or glow_style() in ("breathe", "rainbow", "sweep", "steady")):
            self.update()
        if self.has_lyrics():
            idx = bisect.bisect_right(self.lyric_times, self.cur_pos() + LYRICS_OFFSET) - 1
            if idx != self.line_idx:
                self.line_idx = idx
                self.line_t0 = self.lyric_times[idx] if idx >= 0 else 0.0
                self.line_t1 = (self.lyric_times[idx + 1] if idx + 1 < len(self.lyric_times)
                                else self.line_t0 + 5.0)
                text = (self.m["lyrics"][idx][1] if idx >= 0 else "") or "♪"
                tr = self._tr_line(idx)
                self.cur_tr = tr if self._tr_under() else ""
                if tr and pref("lyrics_translate") == "replace":
                    text = tr
                if text != self.cur_line:
                    self.prev_line, self.cur_line = self.cur_line, text
                    self.line_changed_at = time.monotonic()
                    if self.mode == "compact" and self.anim.state() != QVariantAnimation.State.Running:
                        self.animate(keep_fade=True)       # pill resizes to fit the new line
        if self.playing():
            boost = 0.45 + 0.9 * min(1.0, self.level * 1.6) if self.audio.ok else 1.0
            for i in range(len(self.bars)):
                if random.random() < 0.25:
                    self.bar_targets[i] = min(1.0, random.uniform(0.2, 1.0) * boost)
                self.bars[i] += (self.bar_targets[i] - self.bars[i]) * 0.3
            self.update()
        elif any(abs(v - 0.25) > 0.01 for v in self.bars):
            self.bars = [v + (0.25 - v) * 0.3 for v in self.bars]
            self.update()

    # ── mouse ─────────────────────────────────────────────────────────────
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton and self.mode == "expanded":
            for i, (rect, f) in enumerate(self._shelf_rects):
                if rect.contains(e.position()):
                    self.shelf_menu(f, e.globalPosition().toPoint())   # send to a friend / remove
                    return
        if e.button() == Qt.MouseButton.RightButton and self.menu:
            self.menu.popup(e.globalPosition().toPoint())
            return
        if e.button() == Qt.MouseButton.LeftButton and self.mode == "alert" and self.alert_action:
            act = self.alert_action
            self.alert_timer.stop()
            self.unsetCursor()
            self._end_alert()
            act()
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.mode == "search":
            for i, row in enumerate(self.result_rects):
                if row.contains(e.position()):
                    self.activate_result(i, bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier))
                    return
            for name, rect in self.ai_buttons.items():
                if rect.contains(e.position()):
                    self._ai_button(name)
                    return
            return
        self._drag_start = e.globalPosition().toPoint()
        self._anchor_start = self.anchor_point()
        self.dragging = False
        if self.mode in ("expanded", "video", "mirror", "ring", "notif"):
            for i, (rect, f) in enumerate(self._shelf_rects if self.mode == "expanded" else []):
                if rect.contains(e.position()):
                    self._shelf_press = (i, e.position())
                    self._drag_start = None
                    return
            seek = self.buttons.get("seek")
            if self.mode == "expanded" and seek and self._seek_rect and seek.contains(e.position()):
                self._drag_start = None
                self._scrub_to(e.position().x())
                return
            for name, rect in self.buttons.items():
                if name == "seek":
                    continue
                if rect.contains(e.position()):
                    self.pressed = name
                    self.update()
                    return

    def mouseMoveEvent(self, e):
        if self.mode == "search":
            for i, row in enumerate(self.result_rects):
                if row.contains(e.position()) and i != self.sel:
                    self.sel = i
                    self.update()
            return
        if self._shelf_press and (e.buttons() & Qt.MouseButton.LeftButton):
            i, start = self._shelf_press
            if (e.position() - start).manhattanLength() > 6 and i < len(self.shelf):
                self._start_shelf_drag(i)      # drag the file out of the island
            return
        if self._scrub is not None:
            self._scrub_to(e.position().x())
            return
        if self.mode == "expanded" and self._seek_rect is not None:
            self.update()                       # show / hide the knob as you hover the bar
        if self._drag_start is None or not (e.buttons() & Qt.MouseButton.LeftButton):
            return
        d = e.globalPosition().toPoint() - self._drag_start
        if not self.dragging:
            if d.manhattanLength() < 6:
                return                      # tiny wobble: still a click
            self.dragging, self.pressed = True, None
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        new = self._anchor_start + d
        g = self._screen_for(e.globalPosition().toPoint()).geometry()
        new.setX(max(g.left(), min(new.x(), g.right())))
        new.setY(max(g.top(), min(new.y(), g.bottom() - 34)))
        home = self.default_anchor()
        self.anchor = None if (new - home).manhattanLength() < SNAP_DISTANCE else new
        self._place(self.width(), self.height())

    def mouseReleaseEvent(self, e):
        self._drag_start = None
        if self._scrub is not None:
            self._seek_to(self._scrub)
            if not self.rect().contains(e.position().toPoint()):
                self.hovering = False
                self.collapse_timer.start()
            return
        if self._shelf_press:
            i, _ = self._shelf_press
            self._shelf_press = None
            if i < len(self.shelf):
                try:
                    open_path(self.shelf[i])
                except Exception:
                    pass
            return
        if self.dragging:
            self.dragging = False
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            save_settings(anchor=None if self.anchor is None else [self.anchor.x(), self.anchor.y()])
            if not self.rect().contains(e.position().toPoint()):
                self.hovering = False
                self.collapse_timer.start()
            return
        if not self.pressed:
            return
        name, self.pressed = self.pressed, None
        rect = self.buttons.get(name)
        if rect and rect.contains(e.position()) and name == "msearch":
            self.update()
            self.open_search(music=True)
            return
        if rect and rect.contains(e.position()) and name in ("v_back", "v_close"):
            if name == "v_back":
                self._video_close(resume=True, focus=True)       # back to the YouTube tab
            else:
                if self.yt:
                    self.yt["suppress"] = True                  # don't pop up again until you revisit the tab
                self._video_close(resume=True, play=False)
            return
        if rect and rect.contains(e.position()) and name in ("c_accept", "c_decline"):
            self.accept_call() if name == "c_accept" else self.decline_call()
            return
        if rect and rect.contains(e.position()) and name == "m_close":
            self.close_mirror()
            return
        if rect and rect.contains(e.position()) and name in ("notif_open", "notif_dismiss", "notif_mute"):
            n = self._notif_cur
            self.alert_timer.stop()
            self._end_alert()
            if n:
                if name == "notif_open":
                    self._open_notif(n)
                elif name == "notif_mute":
                    mutes = dict(pref("notif_mute") or {})
                    mutes[n["key"]] = time.time() + 3600
                    set_pref("notif_mute", mutes)
                    self.notifs = [x for x in self.notifs if x["key"] != n["key"]]
                    QTimer.singleShot(450, lambda: self.show_alert("notif_mute", f"{n['app']} muted for 1 hour",
                                                                   "", DIM, 2200))
                else:
                    self.notifs = [x for x in self.notifs if x["id"] != n["id"]]
            return
        if rect and rect.contains(e.position()) and name in ("cricket_open", "cricket_credit"):
            url = CRK.SITE if name == "cricket_credit" or not self.cricket else self.cricket.get("url") or CRK.SITE
            webbrowser.open(url)
            return
        if rect and rect.contains(e.position()) and name == "circle":
            self.start_circle()
            return
        if rect and rect.contains(e.position()) and name == "notif_list":
            self.open_search(kind="notifs")
            return
        if rect and rect.contains(e.position()) and name in ("page_home", "page_music", "np_open"):
            self.set_page("home" if name == "page_home" else "music")
            return
        if rect and rect.contains(e.position()) and name == "timer_stop":
            self.timer = None
            self.animate()
            return
        if rect and rect.contains(e.position()) and name == "shelf_clear":
            self.shelf = []
            self._save_shelf()
            self.animate()
            return
        if rect and rect.contains(e.position()):
            self._media_control(name)
            if name == "toggle" and self.m:  # instant feedback
                self.pos_base, self.pos_stamp = self.cur_pos(), time.monotonic()
                self.m["playing"] = not self.m["playing"]
                self._user_toggle_at = time.monotonic()
        self.update()

    # ── painting ──────────────────────────────────────────────────────────
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing
                         | QPainter.RenderHint.SmoothPixmapTransform
                         | QPainter.RenderHint.TextAntialiasing)
        r = QRectF(self.rect())
        shape = rounded(r, min(r.height() / 2, 34))
        glass = pref("glass")
        if glass:   # see-through dark glass with a soft top highlight
            p.fillPath(shape, QColor(16, 16, 20, 196))
            hl = QLinearGradient(0, 0, 0, r.height())
            hl.setColorAt(0, QColor(255, 255, 255, 26))
            hl.setColorAt(0.45, QColor(255, 255, 255, 0))
            p.fillPath(shape, QBrush(hl))
        else:
            p.fillPath(shape, BG)
        p.setClipPath(shape)

        # glow around the inside edge (style / colour / strength from the Glow menu)
        if self._glow_on():
            self._draw_glow(p, shape, r)

        # lay content out at its final size, centred, so it is "revealed" as the pill grows
        t = self._to
        cr = QRectF((r.width() - t.width()) / 2, (r.height() - t.height()) / 2,
                    t.width(), t.height())
        if self.mode == "search":
            self.draw_search(p, r)
            if glass:
                self._glass_edge(p, shape)
            p.end()
            return
        fx_on = self.fx.active
        if fx_on:
            self.fx.draw_back(p, r.width(), r.height())
        self._snow_done = False
        p.setOpacity(self.fade)
        if self.mode == "expanded":
            self.draw_expanded(p, cr)
        elif self.mode == "alert":
            self.draw_alert(p, cr)
        elif self.mode == "level":
            self.draw_level(p, cr)
        elif self.mode == "video":
            self.draw_video(p, cr)
        elif self.mode == "mirror":
            self.draw_mirror(p, cr)
        elif self.mode == "ring":
            self.draw_ring(p, cr)
        elif self.mode == "call":
            self.draw_call(p, cr)
        elif self.mode == "notif":
            self.draw_notif(p, cr)
        else:
            dw, kw = self._dots_w(), self._cricket_w()
            self.draw_compact(p, cr.adjusted(0, 0, -(dw + kw), 0) if dw + kw else cr)
            if kw:
                self._draw_cricket_chip(p, QRectF(cr.right() - dw - kw, cr.top(), kw, cr.height()))
            if dw:
                self._draw_privacy_dots(p, QPointF(cr.right() - dw + 4, cr.center().y()), focus=True)
        p.setOpacity(1.0)
        if not self._snow_done:
            self.fx.clear_text()
        if fx_on:
            self.fx.draw_front(p, r.width(), r.height())
        if glass:
            self._glass_edge(p, shape)
        p.end()

    def _glow_on(self):
        st = glow_style()
        return (st != "off" and self.mode != "search"      # on battery it stays on, just lighter
                and (self.playing() or pref("glow_always")))

    def _glow_color(self, t):
        mode = pref("glow_color")
        if mode == "custom":
            c = QColor(pref("glow_custom"))
            return c if c.isValid() else QColor(BLUE)
        if mode == "theme" or not self.playing():
            th = self.fx.theme
            if th == "holi":
                return QColor.fromHsvF((t * 0.12) % 1.0, 0.75, 1.0)
            return QColor({"winter": "#9CC8FF", "diwali": "#FFBE50", "monsoon": "#5AA0FF",
                           "night": "#A08CFF"}.get(th, "#0A84FF"))
        return QColor(self.art_color)

    def _detect_beat(self, raw, real, now):
        """Simple beat finder: a sudden jump above the last second's average loudness."""
        if not self.playing():
            self._beat_hist.clear()
            return
        hist = self._beat_hist
        hist.append(raw)
        if len(hist) > 32:
            del hist[0]
        gap = now - self._last_beat
        hit = False
        if real and len(hist) >= 12:
            avg = sum(hist[:-1]) / (len(hist) - 1)
            sens = float(pref("beat_sens") or 1.32)
            hit = raw > avg * sens + 0.015 and raw - self._prev_raw > 0.03 and raw > 0.06 and gap > 0.24
        elif not real:
            hit = gap > 0.5                  # can't hear the music here: keep a steady 120 BPM
        self._prev_raw = raw
        if hit:
            self._last_beat = now
            strength = 1.0 if not real else max(0.45, min(1.0, raw * 1.6))
            self.beat = max(self.beat, strength)
            if glow_style() in ("ripple", "ripple_art") and len(self.ripples) < 6:
                self.ripples.append([now, strength])

    def _draw_ripples(self, p, shape, r, color, strength):
        now = time.monotonic()
        art = glow_style() == "ripple_art"
        if art:   # rings spread out from the album artwork
            if self.mode == "expanded" and self.m:
                cx, cy = r.left() + 18 + 30, r.top() + 18 + 30
            else:
                cx, cy = r.left() + 6 + (r.height() - 10) / 2, r.center().y()
            reach = math.hypot(max(cx - r.left(), r.right() - cx), max(cy - r.top(), r.bottom() - cy))
        for t0, st in self.ripples:
            k = (now - t0) / 1.0                       # 0 -> 1 over a second
            if not 0 <= k <= 1:
                continue
            ease = 1 - (1 - k) ** 2.2
            fade = (1 - k) ** 1.6
            c = QColor(color)
            if art:
                rad = 10 + ease * reach
                c.setAlpha(int(min(255, 210 * fade * st * strength)))
                p.setPen(QPen(c, 1.5 + 3.5 * (1 - k)))
                p.drawEllipse(QPointF(cx, cy), rad, rad)
                c.setAlpha(int(min(255, 45 * fade * st * strength)))
                p.setPen(QPen(c, 10 * (1 - k) + 2))
                p.drawEllipse(QPointF(cx, cy), rad, rad)
            else:     # rings travel in from the edge of the pill
                inset = ease * min(r.height() / 2 - 2, 46)
                rr = r.adjusted(inset, inset, -inset, -inset)
                if rr.width() <= 2 or rr.height() <= 2:
                    continue
                path = rounded(rr, max(2.0, min(rr.height() / 2, 34 - inset * 0.5)))
                c.setAlpha(int(min(255, 220 * fade * st * strength)))
                p.setPen(QPen(c, 1.5 + 3 * (1 - k)))
                p.drawPath(path)
                c.setAlpha(int(min(255, 50 * fade * st * strength)))
                p.setPen(QPen(c, 9 * (1 - k) + 2))
                p.drawPath(path)

    def _draw_glow(self, p, shape, r):
        t = time.monotonic()
        st = glow_style()
        strength = float(pref("glow_strength") or 1.0)
        music = self.playing()
        if st == "beat" and music:
            lv = min(1.0, max(self.level * 1.2, self.beat))      # punchy flash on every beat
        elif st in ("ripple", "ripple_art") and music:
            lv = 0.18 + 0.5 * self.beat
        elif st == "steady":
            lv = 0.55
        elif st in ("breathe", "beat"):          # beat with no music falls back to a slow breath
            lv = 0.25 + 0.5 * (0.5 + 0.5 * math.sin(t * 2 * math.pi / 4.0))
        else:                                      # rainbow / sweep: gentle, plus the beat if music plays
            lv = 0.4 + (0.55 * max(min(1.0, self.level), self.beat) if music else 0.0)
        lv = min(1.0, lv * strength)
        soft = min(30.0, r.height() * 0.6) * (0.75 + 0.25 * strength)
        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)
        if st in ("rainbow", "sweep"):
            g = QConicalGradient(r.center(), (t * (60 if st == "sweep" else 25)) % 360)
            if st == "rainbow":
                for k in range(7):
                    g.setColorAt(k / 6, QColor.fromHsvF((k / 6 + t * 0.05) % 1.0, 0.8, 1.0))
            else:
                base = self._glow_color(t)
                clear = QColor(base)
                clear.setAlpha(0)
                g.setColorAt(0.0, base)
                g.setColorAt(0.18, clear)
                g.setColorAt(0.5, clear)
                g.setColorAt(0.68, base)
                g.setColorAt(0.86, clear)
                g.setColorAt(1.0, base)
            brush = QBrush(g)
            steps = 3 if self.saver else 7
            for i in range(steps):
                p.setOpacity(min(1.0, 0.05 + 0.16 * lv))
                p.setPen(QPen(brush, soft * (i + 1) / steps))
                p.drawPath(shape)
            p.setOpacity(min(1.0, 0.35 + 0.6 * lv))
            p.setPen(QPen(brush, 2.2))
            p.drawPath(shape)
        else:
            c = self._glow_color(t)
            if st in ("ripple", "ripple_art") and music:
                self._draw_ripples(p, shape, r, QColor(c), strength)
            steps = 3 if self.saver else 7
            for i in range(steps):            # stacked strokes = smooth fade from the edge inwards
                c.setAlpha(int(min(255, 3 + 13 * lv)))
                p.setPen(QPen(c, soft * (i + 1) / steps))
                p.drawPath(shape)
            c.setAlpha(int(min(255, 40 + 150 * lv)))
            p.setPen(QPen(c, 2.2))
            p.drawPath(shape)
        p.restore()

    def _glass_edge(self, p, shape):
        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        p.drawPath(shape)

    # pieces
    def draw_art(self, p, rect, radius):
        p.save()
        p.setClipPath(rounded(rect, radius), Qt.ClipOperation.IntersectClip)
        if self.art:
            pm = self.art.scaled(rect.size().toSize() * self.devicePixelRatioF(),
                                 Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                 Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(self.devicePixelRatioF())
            p.drawPixmap(rect.topLeft(), pm)
        else:
            p.fillRect(rect, QColor(44, 44, 48))
            p.setPen(DIM)
            p.setFont(font(rect.height() * 0.55, QFont.Weight.Bold))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "♪")
        p.restore()

    def draw_bars(self, p, rect, color):
        n, gap = len(self.bars), 3.0
        bw = (rect.width() - gap * (n - 1)) / n
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        for i, v in enumerate(self.bars):
            h = max(bw, rect.height() * v)
            p.drawRoundedRect(QRectF(rect.left() + i * (bw + gap), rect.center().y() - h / 2,
                                     bw, h), bw / 2, bw / 2)

    def draw_lyric(self, p, rect, color, px, align=Qt.AlignmentFlag.AlignLeft):
        """Current lyric line; the previous one slides up and out when it changes."""
        k = min(1.0, (time.monotonic() - self.line_changed_at) / 0.32)
        k = 1 - (1 - k) ** 3
        shift = rect.height() * 0.75
        base = p.opacity()
        p.save()
        p.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        karaoke = pref("karaoke") and self.has_lyrics() and self.cur_line not in ("", "♪")
        for text, dy, op, current in ((self.prev_line, -k * shift, 1 - k, False),
                                      (self.cur_line, (1 - k) * shift, k, True)):
            if not text or op <= 0.01:
                continue
            f = font(px, QFont.Weight.DemiBold)
            fm = QFontMetrics(f)
            if fm.horizontalAdvance(text) > rect.width():
                f = font(px * 0.86, QFont.Weight.DemiBold)
                fm = QFontMetrics(f)
            p.setFont(f)
            p.setOpacity(base * op)
            d = max(0.6, self.line_t1 - self.line_t0)
            d_eff = min(d * 0.9, 0.085 * len(text) + 1.0)
            frac = max(0.0, min(1.0, (self.cur_pos() + LYRICS_OFFSET - self.line_t0) / d_eff))
            scroll = 0.0
            if current and fm.horizontalAdvance(text) > rect.width() and self.has_lyrics():
                shown = text                                     # too long: scroll with the singing
                full = fm.horizontalAdvance(text)
                scroll = max(0.0, min(full - rect.width(), full * frac - rect.width() * 0.55))
                align = (align & ~Qt.AlignmentFlag.AlignHCenter) | Qt.AlignmentFlag.AlignLeft
            else:
                shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, int(rect.width()))
            if current and karaoke:
                # light the line up from left to right as it is sung
                tw = fm.horizontalAdvance(shown)
                x0 = rect.left() - scroll if not (align & Qt.AlignmentFlag.AlignHCenter) \
                    else rect.center().x() - tw / 2
                xf = x0 + tw * frac
                dim = QColor(color)
                dim.setAlpha(105)
                g = QLinearGradient(QPointF(xf - 5, 0), QPointF(xf + 5, 0))
                g.setColorAt(0, color)
                g.setColorAt(1, dim)
                p.setPen(QPen(QBrush(g), 1))
            else:
                p.setPen(color)
            if scroll:
                wide = QRectF(rect.left() - scroll, rect.top() + dy, fm.horizontalAdvance(shown) + 4, rect.height())
                p.drawText(wide, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, shown)
            else:
                p.drawText(rect.translated(0, dy), align | Qt.AlignmentFlag.AlignVCenter, shown)
        p.restore()

    def draw_battery(self, p, right, cy, scale=1.0, text=True):
        b = self.batt
        if not b:
            return
        pct = b.percent
        color = GREEN if b.power_plugged else (RED if pct <= 20 else FG)
        w, h = 23 * scale, 11.5 * scale
        body = QRectF(right - w - 3 * scale, cy - h / 2, w, h)
        p.setPen(QPen(QColor(255, 255, 255, 120), 1.1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(body, 3.4 * scale, 3.4 * scale)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 120))
        p.drawRoundedRect(QRectF(body.right() + 1.2, cy - 2.2 * scale, 1.8 * scale, 4.4 * scale), 1, 1)
        fill = body.adjusted(2, 2, -2, -2)
        fill.setWidth(fill.width() * max(0.06, pct / 100))
        p.setBrush(color)
        p.drawRoundedRect(fill, 1.8 * scale, 1.8 * scale)
        if text:
            p.setPen(color if b.power_plugged or pct <= 20 else FG)
            p.setFont(font(12.5 * scale, QFont.Weight.DemiBold))
            p.drawText(QRectF(body.left() - 64 * scale, cy - 10 * scale, 58 * scale, 20 * scale),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{pct:.0f}%")

    def draw_icon(self, p, kind, c, s, color):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        x, y = c.x(), c.y()
        if kind == "play":
            p.drawPolygon(QPolygonF([QPointF(x - s * .38, y - s * .5), QPointF(x - s * .38, y + s * .5),
                                     QPointF(x + s * .52, y)]))
        elif kind == "pause":
            bw = s * .28
            p.drawRoundedRect(QRectF(x - s * .36, y - s * .48, bw, s * .96), 2, 2)
            p.drawRoundedRect(QRectF(x + s * .08, y - s * .48, bw, s * .96), 2, 2)
        elif kind in ("next", "prev"):
            d = 1 if kind == "next" else -1
            h = s * .36
            for off in (-s * .45, 0.0):
                x0 = x + d * off
                p.drawPolygon(QPolygonF([QPointF(x0, y - h), QPointF(x0, y + h),
                                         QPointF(x0 + d * s * .45, y)]))
        elif kind == "bolt":
            pts = [(.15, -1), (-.55, .12), (-.05, .12), (-.2, 1), (.55, -.15), (.05, -.15)]
            p.drawPolygon(QPolygonF([QPointF(x + px * s / 2, y + py * s / 2) for px, py in pts]))

    def draw_compact(self, p, r):
        cy = r.center().y()
        if self.playing():
            art = QRectF(r.left() + 6, r.top() + 5, r.height() - 10, r.height() - 10)
            self.draw_art(p, art, 7)
            right = r.right()
            if self.timer:            # timer keeps showing while music plays
                right -= self._timer_chip_width()
                self._draw_timer_text(p, QRectF(right + 2, r.top(), r.right() - right - 14, r.height()))
            if self.has_lyrics():
                self.draw_lyric(p, QRectF(art.right() + 10, r.top() + 2,
                                          right - 16 - art.right() - 10, r.height() - 4),
                                FG, 13)
            else:
                bc = self.fx.holi_color() if self.fx.theme == "holi" else self.art_color
                self.draw_bars(p, QRectF(right - 32, r.top() + 9, 20, r.height() - 18), bc)
            self._draw_progress_line(p, r)
            return
        x = r.left() + 16
        if self.fx.theme == "diwali":
            X.Effects.draw_diya(p, x + 5, cy + 1, self.fx.t, 0.9)
            x += 18
        fclock = font(13.5, QFont.Weight.DemiBold)
        text = clock_text(datetime.now())
        p.setPen(ICE if self.fx.theme == "winter" else FG)
        p.setFont(fclock)
        p.drawText(QRectF(x, r.top(), r.width(), r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        self._snow_text(fclock, text, x, cy)
        right = r.right() - 13
        if self.batt:
            self.draw_battery(p, right, cy)
            right -= 66
        item = self._right_item()
        if item:
            kind, label, col = item
            f = font(12.5, QFont.Weight.DemiBold)
            tw = QFontMetrics(f).horizontalAdvance(label)
            p.setFont(f)
            p.setPen(col)
            p.drawText(QRectF(right - tw, r.top(), tw + 2, r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
            ic = QPointF(right - tw - 10, cy)
            if kind == "weather":
                X.draw_weather_icon(p, self.weather["kind"], ic, 15, self.weather["is_day"])
            elif kind == "timer":
                self._draw_clock_icon(p, ic, 12, ORANGE)
            else:
                self._draw_arrow_icon(p, ic, 12, BLUE)
        elif not self.batt:
            p.setPen(DIM)
            p.setFont(font(12.5))
            p.drawText(r.adjusted(0, 0, -16, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       datetime.now().strftime("%a %d"))

    def _timer_chip_width(self):
        return 26 + self._steady_width(font(12.5, QFont.Weight.DemiBold), X.fmt_duration(self._timer_value()))

    def _draw_timer_text(self, p, rect):
        label = X.fmt_duration(self._timer_value())
        f = font(12.5, QFont.Weight.DemiBold)
        tw = QFontMetrics(f).horizontalAdvance(label)
        p.setFont(f)
        p.setPen(ORANGE if self.timer["kind"] == "timer" else FG)
        p.drawText(QRectF(rect.right() - tw, rect.top(), tw + 2, rect.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
        self._draw_clock_icon(p, QPointF(rect.right() - tw - 10, rect.center().y()), 12, ORANGE)

    def _draw_progress_line(self, p, r):
        dur = (self.m or {}).get("duration") or 0
        if not dur:
            return
        frac = max(0.0, min(1.0, self.cur_pos() / dur))
        track = QRectF(r.left() + 18, r.bottom() - 3.4, r.width() - 36, 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 34))
        p.drawRoundedRect(track, 1, 1)
        fill = QRectF(track)
        fill.setWidth(track.width() * frac)
        p.setBrush(self.art_color)
        p.drawRoundedRect(fill, 1, 1)

    def _draw_clock_icon(self, p, c, s, color):
        p.save()
        p.setPen(QPen(color, max(1.2, s * 0.13)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, s / 2, s / 2)
        p.drawLine(c, c + QPointF(0, -s * 0.3))
        p.drawLine(c, c + QPointF(s * 0.22, s * 0.05))
        p.restore()

    def _draw_bell(self, p, c, s, color):
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        path = QPainterPath()
        w, h = s * 0.78, s * 0.78
        top = c.y() - h * 0.55
        path.moveTo(c.x() - w / 2, c.y() + h * 0.28)
        path.cubicTo(c.x() - w * 0.36, c.y() + h * 0.1, c.x() - w * 0.4, top, c.x(), top)
        path.cubicTo(c.x() + w * 0.4, top, c.x() + w * 0.36, c.y() + h * 0.1, c.x() + w / 2, c.y() + h * 0.28)
        path.closeSubpath()
        p.drawPath(path)
        p.drawEllipse(QPointF(c.x(), c.y() + h * 0.42), s * 0.1, s * 0.1)
        p.drawEllipse(QPointF(c.x(), top - s * 0.04), s * 0.07, s * 0.07)
        p.restore()

    def _draw_arrow_icon(self, p, c, s, color):
        p.save()
        p.setPen(QPen(color, max(1.4, s * 0.15), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(c + QPointF(0, -s * 0.45), c + QPointF(0, s * 0.25))
        p.drawLine(c + QPointF(-s * 0.3, -s * 0.02), c + QPointF(0, s * 0.28))
        p.drawLine(c + QPointF(s * 0.3, -s * 0.02), c + QPointF(0, s * 0.28))
        p.drawLine(c + QPointF(-s * 0.42, s * 0.48), c + QPointF(s * 0.42, s * 0.48))
        p.restore()

    def draw_level(self, p, r):
        if not self.level_info:
            return
        kind, val, muted = self.level_info
        cy = r.center().y()
        c = QPointF(r.left() + 24, cy)
        p.save()
        if kind == "volume":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(FG)
            p.drawPolygon(QPolygonF([c + QPointF(-7, -3), c + QPointF(-3, -3), c + QPointF(2, -7.5),
                                     c + QPointF(2, 7.5), c + QPointF(-3, 3), c + QPointF(-7, 3)]))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(FG, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            if muted or val == 0:
                p.drawLine(c + QPointF(5, -3.5), c + QPointF(11, 3.5))
                p.drawLine(c + QPointF(11, -3.5), c + QPointF(5, 3.5))
            else:
                for i, rad in enumerate((4.5, 8.0)):
                    if val > (0 if i == 0 else 50):
                        p.drawArc(QRectF(c.x() + 1 - rad, cy - rad, rad * 2, rad * 2), -45 * 16, 90 * 16)
        else:
            p.setPen(QPen(FG, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for k in range(8):
                a = k * math.pi / 4
                p.drawLine(c + QPointF(math.cos(a) * 6, math.sin(a) * 6), c + QPointF(math.cos(a) * 8.5, math.sin(a) * 8.5))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(FG)
            p.drawEllipse(c, 3.8, 3.8)
        p.restore()
        bar = QRectF(r.left() + 48, cy - 3, r.width() - 48 - 62, 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 40))
        p.drawRoundedRect(bar, 3, 3)
        fill = QRectF(bar)
        fill.setWidth(bar.width() * (0 if muted else val) / 100)
        p.setBrush(DIM if muted else (self.art_color if self.playing() and kind == "volume" else FG))
        p.drawRoundedRect(fill, 3, 3)
        p.setPen(FG)
        p.setFont(font(13, QFont.Weight.DemiBold))
        p.drawText(QRectF(bar.right() + 8, r.top(), 50, r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "Muted" if muted else f"{val}%")

    def draw_shelf(self, p, r):
        self._shelf_rects = []
        strip = QRectF(r.left() + 12, r.top() + 4, r.width() - 24, r.height() - 12)
        p.setPen(QPen(QColor(255, 255, 255, 70 if self.drop_hover else 0), 1.2, Qt.PenStyle.DashLine))
        p.setBrush(QColor(255, 255, 255, 34 if self.drop_hover else 16))
        p.drawRoundedRect(strip, 14, 14)
        if not self.shelf:
            p.setPen(FG)
            p.setFont(font(13))
            p.drawText(strip, Qt.AlignmentFlag.AlignCenter, "Drop here to keep it handy")
            return
        cell = 52
        n = max(1, int((strip.width() - 34) // cell))
        x = strip.left() + 6
        for f in self.shelf[-n:]:
            cr = QRectF(x, strip.top() + 3, cell - 4, strip.height() - 6)
            self._shelf_rects.append((cr, f))
            pm = self._file_icon(f)
            ir = QRectF(cr.center().x() - 12, cr.top() + 3, 24, 24)
            if pm:
                p.drawPixmap(ir.toRect(), pm)
            else:
                self._tile(p, ir, "▤", QColor(90, 90, 100))
            p.setPen(DIM)
            f2 = font(9.5)
            p.setFont(f2)
            p.drawText(QRectF(cr.left(), ir.bottom() + 1, cr.width(), 13), Qt.AlignmentFlag.AlignCenter,
                       QFontMetrics(f2).elidedText(os.path.basename(f), Qt.TextElideMode.ElideMiddle, int(cr.width())))
            x += cell
        c = QPointF(strip.right() - 15, strip.center().y())
        self.buttons["shelf_clear"] = QRectF(c.x() - 12, c.y() - 12, 24, 24)
        p.setPen(QPen(DIM, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(c + QPointF(-4, -4), c + QPointF(4, 4))
        p.drawLine(c + QPointF(4, -4), c + QPointF(-4, 4))

    def _reset_page(self):
        self._page_anim.stop()
        self.page, self._page_t = ("music", 1.0) if self.m else ("home", 0.0)

    def _home_page(self):
        """Which expanded page shows: 'music' while something plays (unless you scrolled up), else 'home'."""
        return not self.m or self.page == "home"

    def set_page(self, page):
        if not self.m:
            page = "home"
        if page == self.page and self._page_anim.state() != QVariantAnimation.State.Running:
            return
        self.page = page
        self._page_anim.stop()
        self._page_anim.setStartValue(float(self._page_t))
        self._page_anim.setEndValue(1.0 if page == "music" else 0.0)
        self._page_anim.start()
        self.animate(keep_fade=True)

    def _on_page_anim(self, v):
        self._page_t = float(v)
        self.update()

    def draw_expanded(self, p, r):
        self.buttons = {}
        self._shelf_rects = []
        pad = 18
        if self.shelf or self.drop_hover:
            self.draw_shelf(p, QRectF(r.left(), r.bottom() - SHELF_H, r.width(), SHELF_H))
            r = QRectF(r.left(), r.top(), r.width(), r.height() - SHELF_H)
        if self._dots_w():
            self._draw_privacy_dots(p, QPointF(r.center().x() - 8, r.top() + 8), small=True)
        if not self.m:
            self.page, self._page_t = "home", 0.0
            self._seek_rect = None
            self._draw_home(p, r, pad)
            return
        t = self._page_t                         # 0 = home on screen, 1 = music on screen
        sliding = 0.001 < t < 0.999
        if sliding:                              # both pages move like a list inside the pill
            h = r.height()
            p.save()
            p.setClipPath(rounded(QRectF(self.rect()), min(self.height() / 2, 34)))
            other = "home" if self.page == "music" else "music"
            for name in (other, self.page):      # the page we're going to draws last: its buttons win
                self.buttons = {}
                off = (-t * h) if name == "home" else ((1 - t) * h)
                rr = QRectF(r.left(), r.top() + off, r.width(), r.height())
                (self._draw_home if name == "home" else self._draw_music)(p, rr, pad)
            p.restore()
            self.buttons = {}                    # no clicks mid-slide
        elif self._home_page():
            self._seek_rect = None
            self._draw_home(p, r, pad)
        else:
            self._draw_music(p, r, pad)
        self._draw_page_dots(p, r, t)
        self._draw_vol_flash(p, r)

    def _draw_page_dots(self, p, r, t):
        cx, cy = r.right() - 8, r.center().y()
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        for i, (name, on) in enumerate((("page_home", 1 - t), ("page_music", t))):
            hgt = 6 + 12 * on
            y = cy - 14 + (0 if i == 0 else 6 + 12 * (1 - t) + 4)
            col = QColor(255, 255, 255, int(110 + 145 * on))
            p.setBrush(col)
            p.drawRoundedRect(QRectF(cx - 3, y, 6, hgt), 3, 3)
            self.buttons[name] = QRectF(cx - 10, y - 4, 20, hgt + 8)
        p.restore()

    def _draw_vol_flash(self, p, r):
        f = self._vol_flash
        if not f or time.monotonic() - f[2] > 1.4:
            return
        val, muted = f[0], f[1]
        box = QRectF(r.center().x() - 70, r.top() + 6, 140, 22)
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(28, 28, 30, 240))
        p.drawRoundedRect(box, 11, 11)
        p.setPen(FG)
        p.setFont(font(11, QFont.Weight.DemiBold))
        p.drawText(QRectF(box.left() + 10, box.top(), 40, box.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "Mute" if muted else f"{val}%")
        track = QRectF(box.left() + 50, box.center().y() - 2, box.width() - 62, 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 40))
        p.drawRoundedRect(track, 2, 2)
        fill = QRectF(track)
        fill.setWidth(track.width() * (0 if muted else val) / 100)
        p.setBrush(FG)
        p.drawRoundedRect(fill, 2, 2)
        p.restore()

    def _draw_music(self, p, r, pad):
        art = QRectF(r.left() + pad, r.top() + pad, 60, 60)
        self.draw_art(p, art, 14)
        tx = art.right() + 14
        tw = r.right() - pad - (112 if self.timer else 40) - tx
        f1 = font(15, QFont.Weight.DemiBold)
        f2 = font(13)
        p.setFont(f1)
        p.setPen(FG)
        p.drawText(QRectF(tx, art.top() + 8, tw, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(f1).elidedText(self.m["title"], Qt.TextElideMode.ElideRight, int(tw)))
        p.setFont(f2)
        p.setPen(DIM)
        p.drawText(QRectF(tx, art.top() + 31, tw, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   QFontMetrics(f2).elidedText(self.m["artist"] + (
                       "  ·  with " + ", ".join(n for n in self.listen.partners() if n)
                       if self.listen and any(self.listen.partners()) else ""),
                       Qt.TextElideMode.ElideRight, int(tw)))
        if self.timer:
            f4 = font(13, QFont.Weight.DemiBold)
            label = X.fmt_duration(self._timer_value())
            cw = QFontMetrics(f4).horizontalAdvance(label) + 50
            chip = QRectF(r.right() - pad - cw, art.top() + 2, cw, 26)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 159, 10, 48))
            p.drawRoundedRect(chip, 13, 13)
            self._draw_clock_icon(p, QPointF(chip.left() + 14, chip.center().y()), 11, ORANGE)
            p.setPen(ORANGE if self.timer["kind"] == "timer" else FG)
            p.setFont(f4)
            p.drawText(QRectF(chip.left() + 25, chip.top(), cw - 45, chip.height()),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
            xc = QPointF(chip.right() - 13, chip.center().y())     # x stops the timer
            p.setPen(QPen(ORANGE, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(xc + QPointF(-3.5, -3.5), xc + QPointF(3.5, 3.5))
            p.drawLine(xc + QPointF(3.5, -3.5), xc + QPointF(-3.5, 3.5))
            self.buttons["timer_stop"] = QRectF(chip.right() - 26, chip.top(), 26, chip.height())
        else:
            self.draw_bars(p, QRectF(r.right() - pad - 24, art.top() + 18, 24, 24), self.art_color)

        bar_y = art.bottom() + 13
        if self.has_lyrics():
            self.draw_lyric(p, QRectF(r.left() + pad, art.bottom() + 10, r.width() - 2 * pad, 26),
                            self.art_color, 15, Qt.AlignmentFlag.AlignHCenter)
            bar_y = art.bottom() + 44
            if self._tr_under():
                f_tr = font(12)
                p.setFont(f_tr)
                p.setPen(QColor(235, 235, 245, 170))
                tw = r.width() - 2 * pad
                shown = self.cur_tr if self.cur_tr and self.cur_line not in ("", "♪") else (
                    "Translating…" if self.tr["status"] == "pending" and self.cur_line not in ("", "♪") else "")
                p.drawText(QRectF(r.left() + pad, art.bottom() + 35, tw, 18), Qt.AlignmentFlag.AlignCenter,
                           QFontMetrics(f_tr).elidedText(shown, Qt.TextElideMode.ElideRight, int(tw)))
                bar_y += 20
        dur = self.m.get("duration") or 0
        if dur:   # song progress
            pos = max(0.0, min(dur, self.cur_pos()))
            f3 = font(10.5)
            p.setFont(f3)
            p.setPen(DIM)
            p.drawText(QRectF(r.left() + pad, bar_y - 8, 34, 16), Qt.AlignmentFlag.AlignVCenter
                       | Qt.AlignmentFlag.AlignLeft, X.fmt_duration(pos))
            p.drawText(QRectF(r.right() - pad - 34, bar_y - 8, 34, 16), Qt.AlignmentFlag.AlignVCenter
                       | Qt.AlignmentFlag.AlignRight, X.fmt_duration(dur))
            track = QRectF(r.left() + pad + 38, bar_y - 1.5, r.width() - 2 * pad - 76, 3)
            self._seek_rect = track
            self.buttons["seek"] = track.adjusted(-8, -9, 8, 9)
            scrub = self._scrub is not None
            hot = scrub or (self.hovering and self.buttons["seek"].contains(
                QPointF(self.mapFromGlobal(QCursor.pos()))))
            if scrub:
                pos = self._scrub * dur
            if hot:
                track = track.adjusted(0, -1.5, 0, 1.5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 40))
            p.drawRoundedRect(track, track.height() / 2, track.height() / 2)
            fill = QRectF(track)
            fill.setWidth(track.width() * pos / dur)
            p.setBrush(self.art_color)
            p.drawRoundedRect(fill, track.height() / 2, track.height() / 2)
            if hot:
                p.setBrush(QColor(255, 255, 255))
                p.drawEllipse(QPointF(fill.right(), track.center().y()), 6 if scrub else 5, 6 if scrub else 5)
            if scrub:          # the time you'll jump to, in place of the elapsed time
                p.fillRect(QRectF(r.left() + pad, bar_y - 8, 36, 16), BG if not pref("glass") else QColor(16, 16, 20))
                p.setPen(FG)
                p.setFont(f3)
                p.drawText(QRectF(r.left() + pad, bar_y - 8, 34, 16), Qt.AlignmentFlag.AlignVCenter
                           | Qt.AlignmentFlag.AlignLeft, X.fmt_duration(pos))
        else:
            self._seek_rect = None

        cy = r.bottom() - 34
        cx = r.center().x()
        for name, icon, dx, size in (("prev", "prev", -64, 20),
                                     ("toggle", "pause" if self.playing() else "play", 0, 24),
                                     ("next", "next", 64, 20)):
            c = QPointF(cx + dx, cy)
            hit = QRectF(c.x() - 22, c.y() - 22, 44, 44)
            self.buttons[name] = hit
            if self.pressed == name:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 40))
                p.drawEllipse(hit)
            self.draw_icon(p, icon, c, size, FG)
        # song search button
        c = QPointF(r.right() - pad - 12, cy)
        hit = QRectF(c.x() - 20, c.y() - 20, 40, 40)
        self.buttons["msearch"] = hit
        if self.pressed == "msearch":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 40))
            p.drawEllipse(hit)
        p.setPen(QPen(DIM, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c + QPointF(-2, -2), 6, 6)
        p.drawLine(c + QPointF(2.5, 2.5), c + QPointF(7, 7))

    def _draw_home(self, p, r, pad):
        # ── idle view: clock (or timer) + weather + next meeting + stats
        now = datetime.now()
        lx = r.left() + pad + 2
        lw = r.width() - 2 * pad - 140 - 14
        self._draw_circle_button(p, QPointF(lx + lw - 16, r.top() + 42))
        if self.timer:
            sw = self.timer["kind"] == "stopwatch"
            p.setPen(DIM)
            p.setFont(font(12, QFont.Weight.DemiBold))
            p.drawText(QRectF(lx + 2, r.top() + 16, lw, 18), Qt.AlignmentFlag.AlignLeft
                       | Qt.AlignmentFlag.AlignVCenter, "STOPWATCH" if sw else "TIMER")
            p.setPen(FG if sw else ORANGE)
            p.setFont(font(40, QFont.Weight.DemiBold))
            p.drawText(QRectF(lx, r.top() + 34, lw, 50), Qt.AlignmentFlag.AlignLeft
                       | Qt.AlignmentFlag.AlignVCenter, X.fmt_duration(self._timer_value()))
            if not sw:
                track = QRectF(lx + 2, r.top() + 90, lw - 8, 4)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 35))
                p.drawRoundedRect(track, 2, 2)
                fill = QRectF(track)
                fill.setWidth(track.width() * self._timer_value() / max(1, self.timer["total"]))
                p.setBrush(ORANGE)
                p.drawRoundedRect(fill, 2, 2)
            btn = QRectF(lx + 2, r.top() + 104, 70, 26)
            self.buttons["timer_stop"] = btn
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 69, 58, 70 if self.pressed == "timer_stop" else 46))
            p.drawRoundedRect(btn, 13, 13)
            p.setPen(RED)
            p.setFont(font(12.5, QFont.Weight.DemiBold))
            p.drawText(btn, Qt.AlignmentFlag.AlignCenter, "Stop")
        else:
            fbig = font(44, QFont.Weight.DemiBold)
            text = clock_text(now)
            p.setPen(ICE if self.fx.theme == "winter" else FG)
            p.setFont(fbig)
            trect = QRectF(lx, r.top() + 14, lw, 56)
            p.drawText(trect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
            self._snow_text(fbig, text, lx, trect.center().y())
            if not CLOCK_24H:
                tw = QFontMetrics(fbig).horizontalAdvance(text)
                p.setPen(DIM)
                p.setFont(font(14, QFont.Weight.DemiBold))
                p.drawText(QRectF(lx + tw + 6, r.top() + 44, 40, 20),
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, now.strftime("%p"))
            if self.fx.theme == "diwali":
                X.Effects.draw_diya(p, lx + lw - 50, r.top() + 46, self.fx.t, 1.5)
            p.setPen(DIM)
            p.setFont(font(14))
            p.drawText(QRectF(lx + 2, r.top() + 72, lw, 20),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"{now:%A}, {now.day} {now:%B}")
            y = r.top() + 96
            if self.weather:
                w = self.weather
                X.draw_weather_icon(p, w["kind"], QPointF(lx + 10, y + 9), 17, w["is_day"])
                f2 = font(13)
                p.setFont(f2)
                p.setPen(FG)
                line = f"{w['temp']}°  {w['text']}" + (f"  ·  {w['city']}" if w.get("city") else "")
                p.drawText(QRectF(lx + 24, y, lw - 24, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           QFontMetrics(f2).elidedText(line, Qt.TextElideMode.ElideRight, int(lw - 24)))
                y += 22
            ev = self._next_event()
            if ev:
                soon = not ev.get("all_day") and (ev["start"] - now).total_seconds() < 15 * 60
                cal = QRectF(lx + 3, y + 2, 14, 14)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 230))
                p.drawRoundedRect(cal, 3, 3)
                p.setBrush(RED)
                p.drawRoundedRect(QRectF(cal.left(), cal.top(), cal.width(), 4.5), 2, 2)
                f2 = font(13, QFont.Weight.DemiBold if soon else QFont.Weight.Normal)
                p.setFont(f2)
                p.setPen(ORANGE if soon else FG)
                line = self._event_label(ev, now)
                p.drawText(QRectF(lx + 24, y, lw - 24, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           QFontMetrics(f2).elidedText(line, Qt.TextElideMode.ElideRight, int(lw - 24)))

        if not self.timer:
            y = r.top() + 96 + (22 if self.weather else 0) + (22 if self._next_event() else 0)
            lw2 = r.width() - 2 * pad - 140 - 14 - 24
            if self.notifs:
                n = len(self.notifs)
                c = QPointF(lx + 10, y + 9)
                self._draw_bell(p, c, 13, QColor(255, 159, 10))
                f2 = font(13, QFont.Weight.DemiBold)
                p.setFont(f2)
                p.setPen(ORANGE)
                label = f"{n} new notification" + ("s" if n > 1 else "")
                p.drawText(QRectF(lx + 24, y, lw2, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
                self.buttons["notif_list"] = QRectF(lx, y - 2, 24 + QFontMetrics(f2).horizontalAdvance(label) + 6, 22)
                y += 22
            if self.cricket:
                self._draw_cricket_ball(p, QPointF(lx + 7, y + 9), 5.5)
                f2, fc = font(12.5, QFont.Weight.DemiBold), font(10)
                credit = "SportScore"
                cw = QFontMetrics(fc).horizontalAdvance(credit)
                text = self.cricket.get("line") or self.cricket.get("chip") or ""
                avail = lw2 + 24 - 20 - cw - 6
                shown = QFontMetrics(f2).elidedText(text, Qt.TextElideMode.ElideRight, int(avail))
                sw = QFontMetrics(f2).horizontalAdvance(shown)
                p.setFont(f2)
                p.setPen(FG)
                p.drawText(QRectF(lx + 20, y, sw + 2, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, shown)
                self.buttons["cricket_open"] = QRectF(lx, y - 2, 20 + sw + 2, 22)
                cx = lx + 20 + sw + 6
                p.setFont(fc)
                p.setPen(DIM)
                p.drawText(QRectF(cx, y + 1, cw + 2, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, credit)
                self.buttons["cricket_credit"] = QRectF(cx - 2, y - 2, cw + 6, 22)
                y += 22
            use = self._in_use_text()
            if use:
                self._draw_privacy_dots(p, QPointF(lx + 2, y + 9))
                tx = lx + 2 + self._dots_w() - 4
                f2 = font(12.5)
                p.setFont(f2)
                p.setPen(FG)
                p.drawText(QRectF(tx, y, lw2 + 24 - (tx - lx), 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           QFontMetrics(f2).elidedText(use, Qt.TextElideMode.ElideRight, int(lw2)))

        stats = []
        if self.batt:
            c = RED if (self.batt.percent <= 20 and not self.batt.power_plugged) else GREEN
            stats.append(("Battery" + (" ⚡" if self.batt.power_plugged else ""), self.batt.percent, c))
        stats += [("CPU", self.cpu, QColor(10, 132, 255)), ("Memory", self.ram, YELLOW)]
        sx, sw = r.right() - pad - 140, 140
        y = r.top() + pad + 6 + (0 if len(stats) == 3 else 18)
        for label, val, color in stats:
            p.setFont(font(12))
            p.setPen(DIM)
            p.drawText(QRectF(sx, y, sw, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
            p.setPen(FG)
            p.setFont(font(12, QFont.Weight.DemiBold))
            p.drawText(QRectF(sx, y, sw, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{val:.0f}%")
            track = QRectF(sx, y + 20, sw, 5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 30))
            p.drawRoundedRect(track, 2.5, 2.5)
            fill = QRectF(track)
            fill.setWidth(max(5, sw * val / 100))
            p.setBrush(color)
            p.drawRoundedRect(fill, 2.5, 2.5)
            y += 38
        if self.m:
            self._draw_nowplaying(p, QRectF(r.left() + pad, r.bottom() - 12 - 32, r.width() - 2 * pad - 8, 32))

    def _draw_circle_button(self, p, c):
        """Home page: Circle to Search."""
        rad = 16
        self.buttons["circle"] = QRectF(c.x() - rad - 2, c.y() - rad - 2, 2 * rad + 4, 2 * rad + 4)
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 46 if self.pressed == "circle" else 22))
        p.drawEllipse(c, rad, rad)
        s = 7.5
        for i, col in enumerate(CIRCLE.STROKE):          # the four-colour ring of the search
            p.setPen(QPen(col, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            p.drawArc(QRectF(c.x() - s - 1, c.y() - s - 1, 2 * s, 2 * s), (45 + i * 90) * 16, 90 * 16)
        p.setPen(QPen(FG, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(c + QPointF(s * 0.55, s * 0.55), c + QPointF(s * 1.05, s * 1.05))
        p.restore()

    def _draw_nowplaying(self, p, box):
        """Slim strip on the Home page: the song keeps going, pause/skip without going back."""
        self.buttons["toggle"] = QRectF(box.right() - 62, box.top(), 30, box.height())
        self.buttons["next"] = QRectF(box.right() - 32, box.top(), 30, box.height())
        self.buttons["np_open"] = QRectF(box.left(), box.top(), box.width() - 64, box.height())
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 34 if self.pressed == "np_open" else 20))
        p.drawRoundedRect(box, 12, 12)
        art = QRectF(box.left() + 7, box.top() + 6, box.height() - 12, box.height() - 12)
        self.draw_art(p, art, 5)
        tx = art.right() + 9
        tw = box.right() - 70 - tx
        f = font(12)
        p.setFont(f)
        p.setPen(FG)
        line = self.m["title"] + (f"  ·  {self.m['artist']}" if self.m.get("artist") else "")
        p.drawText(QRectF(tx, box.top(), tw, box.height()), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   QFontMetrics(f).elidedText(line, Qt.TextElideMode.ElideRight, int(tw)))
        for name, icon, size in (("toggle", "pause" if self.playing() else "play", 13), ("next", "next", 12)):
            c = self.buttons[name].center()
            if self.pressed == name:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 40))
                p.drawEllipse(c, 13, 13)
            self.draw_icon(p, icon, c, size, FG)
        p.restore()

    def _file_icon(self, path):
        pm = self._icons.get(path)
        if pm is None:
            try:
                icon = self._icon_provider.icon(QFileInfo(path))
                pm = icon.pixmap(QSize(28, 28), self.devicePixelRatioF())
            except Exception:
                pm = QPixmap()
            if len(self._icons) > 500:
                self._icons.clear()
            self._icons[path] = pm
        return pm if not pm.isNull() else None

    def _tile(self, p, rect, text, color):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(rect, 8, 8)
        p.setPen(QColor(255, 255, 255))
        p.setFont(font(14, QFont.Weight.Bold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def draw_result_icon(self, p, res, rect):
        kind = res["kind"]
        if kind == "file":
            pm = self._file_icon(res["target"])
            if pm:
                p.drawPixmap(rect.toRect(), pm)
                return
            self._tile(p, rect, "▤", QColor(90, 90, 100))
        elif kind in ("web", "url"):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(10, 132, 255), 2))
            g = rect.adjusted(3, 3, -3, -3)
            p.drawEllipse(g)
            p.drawEllipse(g.adjusted(g.width() * .28, 0, -g.width() * .28, 0))
            p.drawLine(QPointF(g.left(), g.center().y()), QPointF(g.right(), g.center().y()))
        elif kind == "calc":
            self._tile(p, rect, "=", QColor(255, 159, 10))
        elif kind == "yt":
            self._tile(p, rect, "", QColor(230, 33, 23))
            self.draw_icon(p, "play", QPointF(rect.center().x() + 1, rect.center().y()), 12, QColor(255, 255, 255))
        elif kind == "spotify" or kind == "connect":
            self._tile(p, rect, "♪", QColor(30, 185, 84))
        elif kind == "sptrack":
            pm = self._art.get(res.get("art"))
            if pm:
                p.save()
                p.setClipPath(rounded(rect, 6), Qt.ClipOperation.IntersectClip)
                p.drawPixmap(rect.toRect(), pm)
                p.restore()
            else:
                self._tile(p, rect, "♪", QColor(40, 40, 44))
        elif kind == "loading":
            self._tile(p, rect, "…", QColor(30, 185, 84))
        elif kind in ("notifitem", "notifclear", "notifinfo"):
            n = next((x for x in self.notifs if x["id"] == res.get("target")), None)
            if n:
                self._app_tile(p, rect, n)
            else:
                self._tile(p, rect, "", ORANGE)
                self._draw_bell(p, rect.center(), 15, QColor(255, 255, 255))
        elif kind in ("remind", "remitem", "remhint"):
            self._tile(p, rect, "", ORANGE)
            self._draw_bell(p, rect.center(), 15, QColor(255, 255, 255))
        elif kind in ("timer", "stopwatch", "timer_stop"):
            self._tile(p, rect, "", ORANGE if kind != "timer_stop" else RED)
            self._draw_clock_icon(p, rect.center(), 14, QColor(255, 255, 255))
        elif kind == "clip":
            self._tile(p, rect, "", QColor(94, 92, 230))
            p.setPen(QPen(QColor(255, 255, 255), 1.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            b = rect.adjusted(9, 7, -9, -6)
            p.drawRoundedRect(b, 2, 2)
            p.drawLine(QPointF(b.left() + 3, b.top() + 5), QPointF(b.right() - 3, b.top() + 5))
            p.drawLine(QPointF(b.left() + 3, b.top() + 9), QPointF(b.right() - 3, b.top() + 9))
        elif kind == "empty":
            self._tile(p, rect, "?", QColor(70, 70, 76))
        elif kind in ("calevent", "calinfo", "calrefresh"):
            self._tile(p, rect, "↻" if kind == "calrefresh" else ("i" if kind == "calinfo" else ""),
                       QColor(255, 69, 58) if kind == "calevent" else QColor(70, 70, 78))
            if kind == "calevent":
                p.setPen(FG)
                p.setFont(font(13, QFont.Weight.DemiBold))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, res.get("day", ""))
        elif kind in ("flisten", "flisten_stop", "fjoin"):
            self._tile(p, rect, "♫" if kind != "flisten_stop" else "■", QColor(255, 55, 95))
        elif kind in ("fsend", "faccept"):
            self._tile(p, rect, "↑" if kind == "fsend" else "↓", QColor(90, 200, 250))
        elif kind == "fcall":
            self._tile(p, rect, "", QColor(48, 196, 89))
            self._draw_camera_icon(p, rect.center(), 15, FG)
        elif kind in ("fmsg", "lastmsg"):
            self._tile(p, rect, "", QColor(10, 132, 255))
            self._draw_bubble_icon(p, rect.center(), 15, FG)
        elif kind == "mycode":
            self._tile(p, rect, "#", QColor(120, 92, 220))
        elif kind == "addfriend":
            self._tile(p, rect, "+", QColor(70, 70, 78))
        elif kind == "mirror":
            self._tile(p, rect, "", QColor(60, 60, 68))
            self._draw_camera_icon(p, rect.center(), 15, FG)
        elif kind == "buds":
            self._tile(p, rect, "", QColor(52, 120, 246))
            self._draw_buds_icon(p, rect.center(), 15, FG)
        elif kind in ("ai", "ai_setup"):
            g = QLinearGradient(rect.topLeft(), rect.bottomRight())
            g.setColorAt(0, QColor(66, 133, 244))
            g.setColorAt(1, QColor(155, 114, 203))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(g))
            p.drawRoundedRect(rect, 7, 7)
            self._draw_sparkle(p, rect.center(), 8, QColor(255, 255, 255))
        else:
            hue = (zlib.crc32(res["title"].encode()) % 360) / 360
            self._tile(p, rect, res["title"][:1].upper(), QColor.fromHslF(hue, 0.55, 0.45))

    def draw_search(self, p, r):
        c = QPointF(r.left() + 25, r.top() + 26)
        self.result_rects = []
        self.ai_buttons = {}
        if self.search_kind == "ai":
            self._draw_sparkle(p, c, 10)
            if self.ai_hist and not self.results:
                self.draw_ai(p, r)
                return
        else:
            p.setPen(QPen(DIM, 2.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, 7, 7)
            p.drawLine(c + QPointF(5, 5), c + QPointF(10, 10))
        if not self.results:
            return
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.drawLine(QPointF(r.left() + 16, r.top() + 54), QPointF(r.right() - 16, r.top() + 54))
        y = r.top() + 59
        for i, res in enumerate(self.results):
            row = QRectF(r.left() + 8, y, r.width() - 16, 44)
            self.result_rects.append(row)
            if i == self.sel:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, 30))
                p.drawRoundedRect(row, 12, 12)
            self.draw_result_icon(p, res, QRectF(row.left() + 10, row.top() + 8, 28, 28))
            tx = row.left() + 50
            tw = row.right() - tx - 36
            f1 = font(14, QFont.Weight.DemiBold if res["kind"] == "calc" else QFont.Weight.Medium)
            f2 = font(11.5)
            p.setPen(FG)
            p.setFont(f1)
            p.drawText(QRectF(tx, row.top() + 4, tw, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(f1).elidedText(res["title"], Qt.TextElideMode.ElideRight, int(tw)))
            p.setPen(DIM)
            p.setFont(f2)
            p.drawText(QRectF(tx, row.top() + 23, tw, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(f2).elidedText(res["sub"], Qt.TextElideMode.ElideMiddle, int(tw)))
            if i == self.sel:
                p.setFont(font(14))
                p.drawText(QRectF(row.right() - 34, row.top(), 24, 44), Qt.AlignmentFlag.AlignCenter, "↵")
            y += 46

    def draw_alert(self, p, r):
        if not self.alert:
            return
        kind, title, sub, color = self.alert
        if self.alert_action and self.hovering:     # clickable: light up so it's clear you can click it
            p.save()
            p.setPen(QPen(QColor(color.red(), color.green(), color.blue(), 170), 1.6))
            p.setBrush(QColor(255, 255, 255, 14))
            p.drawRoundedRect(r.adjusted(1.5, 1.5, -1.5, -1.5), (r.height() - 3) / 2, (r.height() - 3) / 2)
            p.restore()
        cy = r.center().y()
        if kind == "notif" and self._notif_cur:
            n = self._notif_cur
            tile = QRectF(r.left() + 11, cy - 17, 34, 34)
            self._app_tile(p, tile, n)
            app = f"{n['app']} · {self._ago(n['when'])}"
            fa = font(11.5)
            aw = QFontMetrics(fa).horizontalAdvance(app)
            p.setFont(fa)
            p.setPen(DIM)
            p.drawText(QRectF(r.right() - 20 - aw, cy - 9, aw + 2, 18), Qt.AlignmentFlag.AlignVCenter, app)
            tx, tw = tile.right() + 11, r.right() - 20 - aw - 12 - (tile.right() + 11)
            f1, f2 = font(13.5, QFont.Weight.DemiBold), font(12.5)
            p.setFont(f1)
            p.setPen(FG)
            p.drawText(QRectF(tx, cy - 19, tw, 19), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(f1).elidedText(title, Qt.TextElideMode.ElideRight, int(tw)))
            p.setFont(f2)
            p.setPen(QColor(199, 199, 204))
            p.drawText(QRectF(tx, cy + 1, tw, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(f2).elidedText(sub, Qt.TextElideMode.ElideRight, int(tw)))
            return
        if kind == "music":
            art = QRectF(r.left() + 8, r.top() + 8, r.height() - 16, r.height() - 16)
            self.draw_art(p, art, 9)
            tx = art.right() + 11
            tw = r.right() - 52 - tx
            f1, f2 = font(13, QFont.Weight.DemiBold), font(11.5)
            p.setPen(FG)
            p.setFont(f1)
            p.drawText(QRectF(tx, cy - 17, tw, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(f1).elidedText(title, Qt.TextElideMode.ElideRight, int(tw)))
            p.setPen(DIM)
            p.setFont(f2)
            p.drawText(QRectF(tx, cy + 1, tw, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(f2).elidedText(sub, Qt.TextElideMode.ElideRight, int(tw)))
            self.draw_bars(p, QRectF(r.right() - 38, cy - 10, 22, 20), color)
            return

        # battery-type alerts
        circle = QRectF(r.left() + 9, cy - 15, 30, 30)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color.red(), color.green(), color.blue(), 60))
        p.drawEllipse(circle)
        if kind == "charge":
            self.draw_icon(p, "bolt", circle.center(), 17, color)
        elif kind == "download":
            self._draw_arrow_icon(p, circle.center(), 14, color)
        elif kind == "timer":
            self._draw_clock_icon(p, circle.center(), 15, color)
        elif kind == "buds":
            self._draw_buds_icon(p, circle.center(), 16, color)
        elif kind == "msg":
            self._draw_bubble_icon(p, circle.center(), 15, color)
        elif kind == "news":
            self._draw_megaphone(p, circle.center(), 16, color)
        elif kind == "listen":
            p.setPen(color)
            p.setFont(font(16, QFont.Weight.Bold))
            p.drawText(circle, Qt.AlignmentFlag.AlignCenter, "♫")
        elif kind == "file":
            self._draw_arrow_icon(p, circle.center(), 14, color)
        elif kind == "update":
            c = circle.center()
            p.setPen(QPen(color, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(c + QPointF(0, -6), c + QPointF(0, 4))
            p.drawLine(c + QPointF(-4.5, 0), c + QPointF(0, 4.5))
            p.drawLine(c + QPointF(4.5, 0), c + QPointF(0, 4.5))
            p.drawLine(c + QPointF(-6, 7.5), c + QPointF(6, 7.5))
        elif kind == "call":
            self._draw_camera_icon(p, circle.center(), 15, color)
        elif kind in ("remind", "notif_ask", "notif_mute", "notifsum"):
            self._draw_bell(p, circle.center(), 15, color)
        elif kind == "camera":
            self._draw_camera_icon(p, circle.center(), 15, color)
        elif kind == "focus":
            c = circle.center()
            moon = QPainterPath()
            moon.addEllipse(c, 7.5, 7.5)
            bite = QPainterPath()
            bite.addEllipse(QPointF(c.x() + 4.5, c.y() - 3.2), 6.2, 6.2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawPath(moon.subtracted(bite))
        elif kind == "event":
            cal = QRectF(circle.center().x() - 7, circle.center().y() - 7, 14, 14)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 235))
            p.drawRoundedRect(cal, 3, 3)
            p.setBrush(RED)
            p.drawRoundedRect(QRectF(cal.left(), cal.top(), cal.width(), 4.5), 2, 2)
        else:
            p.setPen(color)
            p.setFont(font(15, QFont.Weight.Bold))
            p.drawText(circle, Qt.AlignmentFlag.AlignCenter,
                       {"low": "!", "error": "!", "sync": "♪", "ok": "✓"}.get(kind, "⏻"))
        p.setPen(FG)
        ft = font(14, QFont.Weight.DemiBold)
        p.setFont(ft)
        title_w = QFontMetrics(ft).horizontalAdvance(title)
        avail = r.right() - 18 - (circle.right() + 10)
        max_w = avail
        if sub:                                     # the title gets whatever the subtitle leaves
            sub_w = QFontMetrics(font(13, QFont.Weight.DemiBold)).horizontalAdvance(sub) + 14
            max_w = max(avail * 0.62, avail - sub_w)
        if title_w > max_w:
            title = QFontMetrics(ft).elidedText(title, Qt.TextElideMode.ElideRight, int(max_w))
            title_w = QFontMetrics(ft).horizontalAdvance(title)
        p.drawText(QRectF(circle.right() + 10, cy - 11, title_w + 4, 22),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)
        if self.batt and kind in ("charge", "battery", "low"):
            self.draw_battery(p, r.right() - 16, cy, 1.1)
        elif sub:
            room = r.right() - 18 - (circle.right() + 10 + title_w + 14)
            fs = font(13, QFont.Weight.DemiBold if kind in ("sync", "ok", "timer", "buds") else QFont.Weight.Normal)
            p.setFont(fs)
            p.setPen(color if kind in ("sync", "ok", "timer", "buds") else DIM)
            p.drawText(QRectF(r.right() - 18 - room, cy - 11, room, 22),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       QFontMetrics(fs).elidedText(sub, Qt.TextElideMode.ElideMiddle, int(max(10, room))))


# ════════════════════════════ Connect Spotify dialog ══════════════════════════
def spotify_connect_dialog(current_id=""):
    """Small always-on-top window asking for the Client ID. Returns it, or None."""
    from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout, QHBoxLayout, QPushButton
    dlg = QDialog()
    dlg.setWindowTitle("Connect Spotify")
    dlg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    dlg.setMinimumWidth(470)
    lay = QVBoxLayout(dlg)
    info = QLabel(
        "<b>Step 1</b> - Click <b>Open Spotify dashboard</b> and log in.<br>"
        "Click <b>Create app</b>, any name and description.<br>"
        "Redirect URI: <code>http://127.0.0.1:8888/callback</code> &rarr; <b>Add</b>.<br>"
        "Tick <b>Web API</b>, agree, <b>Save</b>.<br><br>"
        "<b>Step 2</b> - Open the app's <b>Settings</b>, copy the <b>Client ID</b>, paste it here:")
    info.setTextFormat(Qt.TextFormat.RichText)
    info.setWordWrap(True)
    lay.addWidget(info)
    box = QLineEdit(current_id)
    box.setPlaceholderText("Paste your Client ID here (32 letters and numbers)")
    lay.addWidget(box)
    lay.addWidget(QLabel("<b>Step 3</b> - Click <b>Connect</b>, then <b>Agree</b> on the Spotify page that opens."))
    row = QHBoxLayout()
    open_btn = QPushButton("Open Spotify dashboard")
    ok_btn = QPushButton("Connect")
    cancel_btn = QPushButton("Cancel")
    ok_btn.setDefault(True)
    row.addWidget(open_btn)
    row.addStretch(1)
    row.addWidget(cancel_btn)
    row.addWidget(ok_btn)
    lay.addLayout(row)
    error = QLabel("")
    error.setStyleSheet("color:#d33")
    lay.addWidget(error)

    def open_dashboard():
        webbrowser.open(SPOTIFY_DASHBOARD)
        # pull our window back on top after the browser takes focus
        QTimer.singleShot(1500, lambda: (dlg.raise_(), dlg.activateWindow()))

    def accept():
        cid = re.sub(r"[^0-9A-Za-z]", "", box.text())
        if len(cid) != 32:
            error.setText("That doesn't look like a Client ID - it should be 32 letters and numbers.")
            return
        box.setText(cid)
        dlg.accept()

    open_btn.clicked.connect(open_dashboard)
    ok_btn.clicked.connect(accept)
    cancel_btn.clicked.connect(dlg.reject)
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()
    if not current_id:
        QTimer.singleShot(400, open_dashboard)
    return box.text().strip() if dlg.exec() == QDialog.DialogCode.Accepted else None


# ═════════════════════════════════ calls: helpers ═══════════════════════════
def default_name():
    n = os.environ.get("USERNAME") or os.environ.get("USER") or "Friend"
    return n[:1].upper() + n[1:]


def initials(name):
    parts = [w for w in re.split(r"\s+", (name or "").strip()) if w]
    if not parts:
        return "?"
    return (parts[0][0] + (parts[1][0] if len(parts) > 1 else "")).upper()


def avatar_color(code):
    palette = [QColor(255, 149, 0), QColor(52, 199, 89), QColor(10, 132, 255), QColor(191, 90, 242),
               QColor(255, 55, 95), QColor(100, 210, 255), QColor(255, 204, 0)]
    return palette[sum(map(ord, code or "x")) % len(palette)]


_RING = None


def ring_wav():
    """A soft two-note ringtone made on the fly (WAV bytes)."""
    global _RING
    if _RING is None:
        import struct
        import io
        import wave
        rate, out = 22050, []
        for freq, dur in ((784, 0.16), (0, 0.06), (988, 0.22), (0, 0.10), (784, 0.16), (0, 0.06), (988, 0.22)):
            n = int(rate * dur)
            for i in range(n):
                env = min(1.0, i / 300, (n - i) / 600) if freq else 0
                v = 0.32 * env * (math.sin(2 * math.pi * freq * i / rate)
                                  + 0.3 * math.sin(4 * math.pi * freq * i / rate))
                out.append(struct.pack("<h", int(v * 32767)))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(out))
        _RING = buf.getvalue()
    return _RING


def play_notify():
    if not IS_WINDOWS:
        return
    try:
        import winsound
        winsound.PlaySound("Notification.Default", winsound.SND_ALIAS | winsound.SND_ASYNC)
    except Exception:
        pass


def add_friend_dialog(code="", my_code=""):
    """Ask for a friend's code and name. Returns (code, name) or None."""
    from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout, QHBoxLayout, QPushButton
    dlg = QDialog()
    dlg.setWindowTitle("Add a friend")
    dlg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    dlg.setMinimumWidth(400)
    lay = QVBoxLayout(dlg)
    info = QLabel(f"Ask your friend for their code - they see it with <b>Ctrl+Alt+F</b>.<br>"
                  f"Yours is <b>{CALL.pretty_code(my_code)}</b> (they need to add you too, or just call you).")
    info.setTextFormat(Qt.TextFormat.RichText)
    info.setWordWrap(True)
    lay.addWidget(info)
    code_box = QLineEdit(CALL.pretty_code(code) if code else "")
    code_box.setPlaceholderText("Friend code, like K7Q-2MX")
    name_box = QLineEdit()
    name_box.setPlaceholderText("Their name, like Riya")
    lay.addWidget(code_box)
    lay.addWidget(name_box)
    error = QLabel("")
    error.setStyleSheet("color:#d33")
    lay.addWidget(error)
    row = QHBoxLayout()
    row.addStretch(1)
    cancel, ok = QPushButton("Cancel"), QPushButton("Add")
    ok.setDefault(True)
    row.addWidget(cancel)
    row.addWidget(ok)
    lay.addLayout(row)
    out = {}

    def accept():
        c = CALL.norm_code(code_box.text())
        if not CALL.looks_like_code(c):
            error.setText("A friend code has 6 letters/numbers, like K7Q-2MX.")
            return
        if c == my_code:
            error.setText("That's your own code.")
            return
        if not name_box.text().strip():
            error.setText("Give them a name.")
            return
        out["r"] = (c, name_box.text().strip()[:40])
        dlg.accept()
    ok.clicked.connect(accept)
    cancel.clicked.connect(dlg.reject)
    (name_box if code else code_box).setFocus()
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()
    return out.get("r") if dlg.exec() == QDialog.DialogCode.Accepted else None


def relay_dialog(current=None):
    """Your own TURN relay (e.g. a free ExpressTURN or Metered account). Returns dict, {} to clear, None = cancel."""
    from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout, QHBoxLayout, QPushButton
    cur = current or {}
    dlg = QDialog()
    dlg.setWindowTitle("Call relay")
    dlg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    dlg.setMinimumWidth(480)
    lay = QVBoxLayout(dlg)
    info = QLabel("Calls normally go straight between laptops. Some networks (college / office Wi-Fi, "
                  "some mobile data) block that, and the call then needs a <b>relay</b>. The island already "
                  "uses PeerJS's free relay; if calls still get stuck on \"Connecting…\", add your own free "
                  "one (for example from expressturn.com or metered.ca) here. <b>Both</b> of you should add it.")
    info.setTextFormat(Qt.TextFormat.RichText)
    info.setWordWrap(True)
    lay.addWidget(info)
    urls = QLineEdit(" ".join(cur.get("urls") or []))
    urls.setPlaceholderText("turn:relay1.expressturn.com:3478  (several? separate with spaces)")
    user = QLineEdit(cur.get("username") or "")
    user.setPlaceholderText("Username")
    pw = QLineEdit(cur.get("credential") or "")
    pw.setPlaceholderText("Password")
    pw.setEchoMode(QLineEdit.EchoMode.Password)
    for w in (urls, user, pw):
        lay.addWidget(w)
    error = QLabel("")
    error.setStyleSheet("color:#d33")
    lay.addWidget(error)
    row = QHBoxLayout()
    clear, cancel, ok = QPushButton("Remove relay"), QPushButton("Cancel"), QPushButton("Save")
    ok.setDefault(True)
    if cur:
        row.addWidget(clear)
    row.addStretch(1)
    row.addWidget(cancel)
    row.addWidget(ok)
    lay.addLayout(row)
    out = {}

    def save():
        u = [x for x in re.split(r"[\s,]+", urls.text().strip()) if x]
        if not u or not all(re.match(r"^turns?:[\w.\-]+(:\d+)?(\?transport=(udp|tcp))?$", x) for x in u):
            error.setText("Relay addresses start with turn: or turns:, like turn:relay1.expressturn.com:3478")
            return
        out["r"] = {"urls": u, "username": user.text().strip(), "credential": pw.text().strip()}
        dlg.accept()

    def remove():
        out["r"] = {}
        dlg.accept()
    ok.clicked.connect(save)
    cancel.clicked.connect(dlg.reject)
    clear.clicked.connect(remove)
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()
    return out.get("r") if dlg.exec() == QDialog.DialogCode.Accepted else None


# ═══════════════════════════════ Gemini key dialog ══════════════════════════
def gemini_dialog(current=""):
    """Ask for a Gemini API key. Returns the key ("" = turn Gemini off), or None if cancelled."""
    from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout, QHBoxLayout, QPushButton
    dlg = QDialog()
    dlg.setWindowTitle("Connect Gemini")
    dlg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    dlg.setMinimumWidth(470)
    lay = QVBoxLayout(dlg)
    info = QLabel(
        "Gemini lets the island answer questions, explain the song that's playing and "
        "translate lyrics.<br><br>"
        "<b>Step 1</b> - Click <b>Get a free key</b> and sign in with Google.<br>"
        "<b>Step 2</b> - Click <b>Create API key</b>, then copy it.<br>"
        "<b>Step 3</b> - Paste it here and click <b>Connect</b>.<br><br>"
        "<span style='color:#888'>The key stays on this PC. Free keys have a daily limit, "
        "and Google may use free-tier questions to improve its products - don't ask about "
        "anything private.</span>")
    info.setTextFormat(Qt.TextFormat.RichText)
    info.setWordWrap(True)
    lay.addWidget(info)
    box = QLineEdit(current)
    box.setEchoMode(QLineEdit.EchoMode.Password if current else QLineEdit.EchoMode.Normal)
    box.setPlaceholderText("Paste your Gemini API key here")
    lay.addWidget(box)
    row = QHBoxLayout()
    open_btn = QPushButton("Get a free key")
    off_btn = QPushButton("Turn Gemini off")
    ok_btn = QPushButton("Connect")
    cancel_btn = QPushButton("Cancel")
    ok_btn.setDefault(True)
    row.addWidget(open_btn)
    if current:
        row.addWidget(off_btn)
    row.addStretch(1)
    row.addWidget(cancel_btn)
    row.addWidget(ok_btn)
    lay.addLayout(row)
    error = QLabel("")
    error.setStyleSheet("color:#d33")
    lay.addWidget(error)
    out = {"key": None}

    def open_page():
        webbrowser.open(AI.KEY_PAGE)
        QTimer.singleShot(1500, lambda: (dlg.raise_(), dlg.activateWindow()))

    def accept():
        key = re.sub(r"\s", "", box.text())
        if len(key) < 30 or not re.fullmatch(r"[A-Za-z0-9_\-.]+", key):
            error.setText("That doesn't look like a Gemini API key - copy it again from AI Studio.")
            return
        out["key"] = key
        dlg.accept()

    def turn_off():
        out["key"] = ""
        dlg.accept()

    open_btn.clicked.connect(open_page)
    ok_btn.clicked.connect(accept)
    off_btn.clicked.connect(turn_off)
    cancel_btn.clicked.connect(dlg.reject)
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()
    if not current:
        QTimer.singleShot(400, open_page)
    return out["key"] if dlg.exec() == QDialog.DialogCode.Accepted else None


TRANSLATIONS_FILE = os.path.join(DATA_DIR, "lyric_translations.json")


def _load_tr_all():
    try:
        with open(TRANSLATIONS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def load_translation(key):
    return _load_tr_all().get(" | ".join(key))


def save_translation(key, result):
    data = _load_tr_all()
    data[" | ".join(key)] = result
    if len(data) > 300:                       # keep the newest 300 songs
        data = dict(list(data.items())[-300:])
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(TRANSLATIONS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    except Exception:
        pass


# ═════════════════════════════ Calendar link dialog ═════════════════════════
def calendar_dialog(current=""):
    from PySide6.QtWidgets import QInputDialog
    text, ok = QInputDialog.getMultiLineText(
        None, "Calendar",
        "Paste your calendar's iCal link (it ends in .ics). One link per line:\n"
        "add each calendar you want, e.g. your own + college + holidays.\n\n"
        "Google Calendar:  Settings > (your calendar) > Integrate calendar >\n"
        "       Secret address in iCal format\n"
        "Holidays:  Settings > Holidays in India > Public address in iCal format\n"
        "Outlook:  Settings > Calendar > Shared calendars > Publish a calendar > ICS link\n\n"
        "Leave it empty to turn calendar alerts off.",
        "\n".join(u for u in re.split(r"[\s,]+", current or "") if u))
    return "\n".join(u for u in re.split(r"[\s,]+", text.strip()) if u) if ok else None


# ══════════════════════════════ Shortcuts dialog ══════════════════════════════
def edit_shortcuts_dialog():
    """Returns the new {name: combo} dict, or None if cancelled."""
    from PySide6.QtWidgets import (QDialog, QFormLayout, QKeySequenceEdit, QDialogButtonBox,
                                   QLabel, QVBoxLayout, QMessageBox)
    from PySide6.QtGui import QKeySequence
    dlg = QDialog()
    dlg.setWindowTitle("Dynamic Island shortcuts")
    dlg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    lay = QVBoxLayout(dlg)
    lay.addWidget(QLabel("Click a box and press the new key combination.\n"
                         "Use Ctrl, Alt, Shift or Win plus a key."))
    form = QFormLayout()
    lay.addLayout(form)
    edits = {}
    cur = current_hotkeys()
    for name, label in HOTKEY_LABELS:
        e = QKeySequenceEdit(QKeySequence(pretty_hotkey(cur[name]).replace("Win", "Meta")))
        try:
            e.setMaximumSequenceLength(1)
        except Exception:
            pass
        edits[name] = e
        form.addRow(label, e)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                               | QDialogButtonBox.StandardButton.RestoreDefaults)
    lay.addWidget(buttons)
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)

    def restore():
        for name, combo in default_hotkeys().items():
            edits[name].setKeySequence(QKeySequence(pretty_hotkey(combo).replace("Win", "Meta")))
    buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults).clicked.connect(restore)

    while dlg.exec() == QDialog.DialogCode.Accepted:
        new, bad = {}, []
        for name, label in HOTKEY_LABELS:
            combo = combo_from_sequence(edits[name].keySequence())
            if combo:
                new[name] = combo
            else:
                bad.append(label)
        dupes = {c for c in new.values() if list(new.values()).count(c) > 1}
        if bad or dupes:
            QMessageBox.warning(dlg, "Shortcuts",
                                ("Needs Ctrl / Alt / Shift / Win plus a key: " + ", ".join(bad) + "\n" if bad else "")
                                + ("Used twice: " + ", ".join(pretty_hotkey(d) for d in dupes) if dupes else ""))
            continue
        return new
    return None


# ═════════════════════════ Tray icon & autostart ══════════════════════════════
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "DynamicIsland"


def _launch_cmd():
    if getattr(sys, "frozen", False):  # packaged .exe
        return f'"{sys.executable}"'
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pyw):
        exe = pyw
    return f'"{exe}" "{os.path.abspath(__file__)}"'


def autostart_enabled():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except OSError:
        return False


def set_autostart(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, _launch_cmd())
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except OSError:
                pass


def tray_icon():
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(255, 255, 255, 220), 3))
    p.setBrush(QColor(10, 10, 10))
    p.drawRoundedRect(QRectF(4, 20, 56, 24), 12, 12)
    p.end()
    return QIcon(pm)


def main():
    if "--after-update" in sys.argv:                  # the old copy is closing: let it let go first
        i = sys.argv.index("--after-update")
        if i + 1 < len(sys.argv):
            UPD.wait_for_exit(sys.argv[i + 1])
    UPD.cleanup_old()
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    load_settings()
    V.prepare_webengine()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    QTimer.singleShot(20000, __import__("linecache").clearcache)   # PySide reads every module's source once

    media = DemoMedia() if "--demo" in sys.argv else MediaWorker()
    island = Island(media)
    island.search = SearchProvider(demo="--demo" in sys.argv)
    spotify = SpotifyClient()
    island.spotify = spotify
    spotify.search_done.connect(island.on_tracks)
    spotify.art_ready.connect(island.on_art)
    spotify.status.connect(island.on_spotify_status)
    buds = D.EarbudsWatcher(log)
    buds.connected.connect(island.on_buds_connected)
    buds.battery.connect(island.on_buds_battery)
    buds.gone.connect(island.on_buds_gone)
    if IS_WINDOWS:
        buds.start()
    island._buds_watcher = buds
    phone = CALL.Phone(log)
    if phone.available():
        island.phone = phone
        phone.event.connect(island.on_phone)
        island.start_phone()
        listen = TOG.Listen(phone.send_obj, island.host_now, island._host_control, island._spotify_ready,
                            island.make_engine, log)
        listen.event.connect(island.on_listen)
        island.listen = listen
        files = TOG.Files(phone, lambda c: c in {f["code"] for f in island.friends()},
                          os.path.join(os.path.expanduser("~"), "Downloads", "Dynamic Island"), log)
        files.event.connect(island.on_files)
        island.files = files
    gemini = AI.Gemini(lambda: pref("gemini_key"), log, lambda: pref("ai_speed"))
    island.ai = gemini
    updater = UPD.Updater(APP_VERSION, log)
    island.updater = updater
    updater.available.connect(island.on_update)
    updater.up_to_date.connect(island.on_up_to_date)
    updater.failed.connect(island.on_update_failed)
    updater.progress.connect(island.on_update_progress)
    updater.retrying.connect(island.on_update_retrying)
    updater.ready.connect(island.on_update_ready)
    news = UPD.News(APP_VERSION, lambda: pref("news_seen") or [], log)
    island.news = news
    news.message.connect(island.on_news)
    if "--demo" not in sys.argv:
        news.start(delay=25)
        QTimer.singleShot(60000, updater.check)                       # a minute after starting...
        daily = QTimer(island)
        daily.timeout.connect(updater.check)                          # ...and once a day
        daily.start(24 * 3600 * 1000)
        island._daily_update = daily
    if pref("last_version") and pref("last_version") != APP_VERSION:
        QTimer.singleShot(4000, lambda: island._when_free(lambda: island.show_alert(
            "update", f"Updated to {APP_VERSION}", "Click to see what's new", GREEN, 6000,
            action=lambda: webbrowser.open(UPD.RELEASES_PAGE))))
    set_pref("last_version", APP_VERSION)
    gemini.chunk.connect(island.on_ai_chunk)
    gemini.done.connect(island.on_ai_done)
    gemini.failed.connect(island.on_ai_failed)
    gemini.key_checked.connect(island.on_ai_key)
    gemini.translated.connect(island.on_translated)
    gemini.translated_part.connect(island.on_tr_part)

    menu = QMenu()
    keys = current_hotkeys()
    key_actions = {}
    key_actions["search"] = menu.addAction("Search", island.open_search)
    calls_menu = menu.addMenu("Calls && messages")
    key_actions["friends"] = calls_menu.addAction("Call or message a friend", island.open_friends)
    calls_menu.addAction("Add a friend…", lambda: island.add_friend())
    code_action = calls_menu.addAction("Copy my code", lambda: (
        QGuiApplication.clipboard().setText(CALL.pretty_code(pref("my_code"))),
        island.show_alert("ok", "Your code is copied", CALL.pretty_code(pref("my_code")), GREEN, 2200)))
    calls_menu.addAction("Change my name…", island.change_name)
    cam_menu = calls_menu.addMenu("Camera")

    def fill_cameras():
        cam_menu.clear()
        group = QActionGroup(cam_menu)
        names = D.camera_names()
        cur = pref("camera_name")
        if cur and not any(n.lower() == cur.lower() for n in names):
            names_shown = [("", "Windows default")] + [(n, n) for n in names] + [(cur, cur + " (not plugged in)")]
        else:
            names_shown = [("", "Windows default")] + [(n, n) for n in names]
        for value, label in names_shown:
            act = cam_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked((cur or "").lower() == value.lower())
            act.triggered.connect(lambda _=False, v=value: island.set_camera(v))
            group.addAction(act)
        if not names:
            cam_menu.addAction("No camera found").setEnabled(False)
    cam_menu.aboutToShow.connect(fill_cameras)
    calls_menu.addAction("Remove a friend…", island.remove_friend)
    calls_menu.addAction("Call relay (if calls won't connect)…", island.set_relay)
    calls_menu.addSeparator()
    calls_on = calls_menu.addAction("Calls && messages on")
    calls_on.setCheckable(True)
    calls_on.toggled.connect(island.set_calls)
    calls_menu.aboutToShow.connect(lambda: (
        code_action.setText(f"Copy my code ({CALL.pretty_code(pref('my_code'))})"),
        calls_on.blockSignals(True), calls_on.setChecked(bool(pref("calls_on"))), calls_on.blockSignals(False)))
    calls_menu.setEnabled(island.phone is not None)
    key_actions["mirror"] = menu.addAction("Mirror", lambda: island.close_mirror()
                                           if island.mode == "mirror" else island.open_mirror())
    ai_menu = menu.addMenu("Gemini AI")
    key_actions["ai"] = ai_menu.addAction("Ask Gemini", lambda: island.open_search(kind="ai"))
    ai_key_action = ai_menu.addAction("Connect Gemini…", island.connect_gemini)
    ai_menu.aboutToShow.connect(lambda: ai_key_action.setText(
        "Change Gemini key…" if pref("gemini_key") else "Connect Gemini…"))
    sp_group = QActionGroup(ai_menu)
    ai_menu.addSeparator()
    for value, label in (("fast", "Fast answers (Flash-Lite)"), ("smart", "Smarter answers (Flash, slower)")):
        act = ai_menu.addAction(label)
        act.setCheckable(True)
        act.setChecked(pref("ai_speed") == value)
        act.triggered.connect(lambda _=False, v=value: set_pref("ai_speed", v))
        sp_group.addAction(act)
    ai_menu.addSeparator()
    tr_menu = ai_menu.addMenu("Translate lyrics")
    tr_group = QActionGroup(tr_menu)
    for value, label in (("off", "Off"), ("under", "Show translation under the lyrics"),
                         ("replace", "Show translation instead of the lyrics")):
        act = tr_menu.addAction(label)
        act.setCheckable(True)
        act.setChecked(pref("lyrics_translate") == value)
        act.triggered.connect(lambda _=False, v=value: island.set_translate(mode=v))
        tr_group.addAction(act)
    tr_menu.addSeparator()
    lang_group = QActionGroup(tr_menu)
    for lang in TRANSLATE_LANGS:
        act = tr_menu.addAction("Into " + lang)
        act.setCheckable(True)
        act.setChecked(pref("translate_to") == lang)
        act.triggered.connect(lambda _=False, v=lang: island.set_translate(lang=v))
        lang_group.addAction(act)
    key_actions["music"] = menu.addAction("Search songs", island.open_music_search)
    key_actions["clip"] = menu.addAction("Clipboard history", lambda: island.open_search(kind="clip"))
    sp_action = menu.addAction("Connect Spotify…")

    def _sp_menu():
        sp_action.setText("Disconnect Spotify" if spotify.connected() else "Connect Spotify…")
        ks = current_hotkeys()
        for name, act in key_actions.items():
            act.setText(act.text().split("\t")[0] + "\t" + pretty_hotkey(ks[name]))
    sp_action.triggered.connect(lambda: spotify.disconnect() if spotify.connected()
                                else island.connect_spotify())
    menu.aboutToShow.connect(_sp_menu)
    key_actions["toggle"] = menu.addAction("Show / Hide", island.toggle_visible)
    key_actions["expand"] = menu.addAction("Keep open / close", island.toggle_pinned)
    menu.addAction("Reset position", island.reset_position)
    shortcuts_action = menu.addAction("Shortcuts…")

    # look & feel
    look = menu.addMenu("Theme")
    group = QActionGroup(look)
    for key, label in X.THEMES:
        act = look.addAction(label)
        act.setCheckable(True)
        act.setChecked(pref("theme") == key)
        group.addAction(act)
        act.triggered.connect(lambda _=False, k=key: (set_pref("theme", k), island._tick_extras()))
    look.addSeparator()
    glow = look.addMenu("Glow")
    g_style = QActionGroup(glow)
    for key, label in GLOW_STYLES:
        act = glow.addAction(label)
        act.setCheckable(True)
        act.setChecked(glow_style() == key)
        g_style.addAction(act)
        act.triggered.connect(lambda _=False, k=key: (set_pref("glow_style", k), island.update()))
    glow.addSeparator()
    g_col = QActionGroup(glow)
    col_actions = {}
    for key, label in GLOW_COLORS:
        act = glow.addAction(label)
        act.setCheckable(True)
        act.setChecked(pref("glow_color") == key)
        g_col.addAction(act)
        col_actions[key] = act

    def pick_glow_color(key):
        if key == "custom":
            from PySide6.QtWidgets import QColorDialog
            c = QColorDialog.getColor(QColor(pref("glow_custom")), None, "Glow colour")
            if not c.isValid():
                col_actions[pref("glow_color")].setChecked(True)
                return
            set_pref("glow_custom", c.name())
        set_pref("glow_color", key)
        island.update()
    for key, act in col_actions.items():
        act.triggered.connect(lambda _=False, k=key: pick_glow_color(k))
    glow.addSeparator()
    g_str = QActionGroup(glow)
    for val, label in GLOW_STRENGTHS:
        act = glow.addAction(label)
        act.setCheckable(True)
        act.setChecked(abs(float(pref("glow_strength")) - val) < 0.01)
        g_str.addAction(act)
        act.triggered.connect(lambda _=False, v=val: (set_pref("glow_strength", v), island.update()))
    glow.addSeparator()
    g_sens = QActionGroup(glow)
    for val, label in BEAT_SENSITIVITY:
        act = glow.addAction("Beats: " + label)
        act.setCheckable(True)
        act.setChecked(abs(float(pref("beat_sens")) - val) < 0.01)
        g_sens.addAction(act)
        act.triggered.connect(lambda _=False, v=val: set_pref("beat_sens", v))
    glow.addSeparator()
    always = glow.addAction("Glow even when no music plays")
    always.setCheckable(True)
    always.setChecked(bool(pref("glow_always")))
    always.toggled.connect(lambda on: (set_pref("glow_always", on), island.update()))
    look.addSeparator()
    vact = look.addAction("Video in island when I leave YouTube")
    vact.setCheckable(True)
    vact.setChecked(bool(pref("video_pip")))
    vact.toggled.connect(lambda on: (set_pref("video_pip", on),
                                     island.show_alert("ok" if on else "error", "Video in island",
                                                       "On" if on else "Off", GREEN if on else RED, 1600),
                                     island.video_feature_check() if on else None,
                                     (island._video_close(resume=True) if not on and island.vmode else None)))
    menu.aboutToShow.connect(lambda: vact.setChecked(bool(pref("video_pip"))))
    for key, label in (("hide_maximized", "Hide behind maximized windows"),
                       ("hide_fullscreen", "Hide during full-screen apps & games")):
        act = look.addAction(label)
        act.setCheckable(True)
        act.setChecked(bool(pref(key)))
        act.toggled.connect(lambda on, k=key: (set_pref(k, on), setattr(island, "_full", False),
                                               island._apply_visibility()))
    look.addSeparator()

    for key, label in (("glass", "Glass style"), ("karaoke", "Karaoke lyrics"),
                       ("night_dim", "Dim at night"), ("battery_saver", "Battery saver (calmer on battery)")):
        act = look.addAction(label)
        act.setCheckable(True)
        act.setChecked(bool(pref(key)))
        act.toggled.connect(lambda on, k=key: (set_pref(k, on), island.update()))

    # calendar
    cal_state = {"w": None}

    def start_calendar(announce=False):
        if cal_state["w"]:
            cal_state["w"].stop()
        island.on_events([])
        island._cal_announce = announce
        w = X.CalendarWatcher(pref("calendar_url"), log)
        island.cal_watcher = w
        w.events.connect(island.on_events)
        w.status.connect(island.on_calendar_status)
        cal_state["w"] = w
        w.start()

    def set_calendar():
        url = calendar_dialog(pref("calendar_url"))
        if url is not None:
            set_pref("calendar_url", url)
            if url:
                log("calendar: link saved, checking it")
                if island.mode in ("expanded", "search") and not island.pinned:
                    island.mode = "compact"
                island.show_alert("event", "Checking your calendar…", "", ORANGE, 15000)
            start_calendar(announce=bool(url))
    menu.addAction("Calendar…", set_calendar)
    start_calendar()

    # notifications from other apps + camera/mic dots
    notif_watch = NOTE.NotificationWatcher(log)
    notif_watch.arrived.connect(island.on_notification)
    if pref("notif_on"):
        notif_watch.start()
    privacy_watch = NOTE.PrivacyWatcher(own_exe=sys.executable if UPD.frozen() else "", log=log)
    privacy_watch.changed.connect(island.on_privacy)
    privacy_watch.start()
    notif_menu = menu.addMenu("Notifications")

    def fill_notif_menu():
        notif_menu.clear()
        a = notif_menu.addAction("Show notifications in the island")
        a.setCheckable(True)
        a.setChecked(bool(pref("notif_on")))
        a.toggled.connect(lambda on: (set_pref("notif_on", bool(on)),
                                      notif_watch.start() if on else notif_watch.stop()))
        notif_menu.addSeparator()
        apps = {"whatsapp": ("WhatsApp", "")}
        try:
            for key, name, aumid in notif_watch.reader.recent_apps():
                apps.setdefault(key, (name, aumid))
        except Exception:
            pass
        on_list = list(pref("notif_apps") or [])
        for key in on_list:
            apps.setdefault(key, (key.capitalize(), ""))
        for key, (name, _aumid) in sorted(apps.items(), key=lambda kv: (kv[0] not in on_list, kv[1][0].lower())):
            act = notif_menu.addAction(name)
            act.setCheckable(True)
            act.setChecked(key in on_list)

            def flip(on, key=key):
                cur = [k for k in (pref("notif_apps") or []) if k != key]
                set_pref("notif_apps", cur + [key] if on else cur)
            act.toggled.connect(flip)
        notif_menu.addSeparator()
        for label, key in (("Show message text", "notif_text"), ("Play a sound", "notif_sound"),
                           ("Camera and mic dots", "privacy_dots")):
            act = notif_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(bool(pref(key)))
            act.toggled.connect(lambda on, key=key: (set_pref(key, bool(on)), island.animate(keep_fade=True)))
        asked = pref("notif_banner_asked") or []
        if asked:
            notif_menu.addSeparator()

            def windows_popups_back():
                for aumid in asked:
                    NOTE.set_windows_banner(aumid, True)
                set_pref("notif_banner_asked", [])
                island.show_alert("ok", "Windows pop-ups are back on", "", GREEN, 2500)
            notif_menu.addAction("Turn Windows pop-ups back on for these apps", windows_popups_back)
    notif_menu.aboutToShow.connect(fill_notif_menu)
    fill_notif_menu()

    # live cricket scores for the teams you follow (data: SportScore)
    cricket = CRK.CricketWatcher(lambda: list(pref("cricket_teams") or []), log)
    cricket.update.connect(island.on_cricket)
    if pref("cricket_on"):
        cricket.start()
    cricket_menu = menu.addMenu("Cricket")

    def fill_cricket_menu():
        cricket_menu.clear()
        a = cricket_menu.addAction("Show live scores")
        a.setCheckable(True)
        a.setChecked(bool(pref("cricket_on")))

        def on_off(on):
            set_pref("cricket_on", bool(on))
            cricket.start() if on else cricket.stop()
        a.toggled.connect(on_off)
        cricket_menu.addSeparator()
        cricket_menu.addSection("Follow these teams")
        mine = list(pref("cricket_teams") or [])
        names = dict(CRK.POPULAR)
        extra = [(s_, s_.replace("-", " ").title()) for s_ in mine if s_ not in names]
        for slug, name in CRK.POPULAR + extra:
            act = cricket_menu.addAction(name)
            act.setCheckable(True)
            act.setChecked(slug in mine)

            def flip(on, slug=slug):
                cur = [t for t in (pref("cricket_teams") or []) if t != slug]
                set_pref("cricket_teams", cur + [slug] if on else cur)
                cricket.refresh()
            act.toggled.connect(flip)

        def add_team():
            from PySide6.QtWidgets import QInputDialog
            name, ok = QInputDialog.getText(None, "Follow a team",
                                            "Team name, as on SportScore (e.g. Mumbai Indians, Perth Scorchers):")
            if ok and name.strip():
                slug = CRK.slugify(name)
                cur = [t for t in (pref("cricket_teams") or []) if t != slug]
                set_pref("cricket_teams", cur + [slug])
                cricket.refresh()
                island.show_alert("ok", f"Following {name.strip()}", "Its live score shows in the island", GREEN, 2500)
        cricket_menu.addAction("Add another team…", add_team)
        cricket_menu.addSeparator()
        cricket_menu.addAction("Scores from SportScore", lambda: webbrowser.open(CRK.SITE))
    cricket_menu.aboutToShow.connect(fill_cricket_menu)
    fill_cricket_menu()

    # Momo, the pet monkey that leans on the island
    pet_state = PET.PetState(os.path.join(DATA_DIR, "pet.json"), log)
    island.pet = PET.PetWindow(pet_state, island.pet_context, island.pet_anchor, log, font_fn=font)
    app.aboutToQuit.connect(pet_state.save)
    focus_menu = menu.addMenu("Focus")

    def custom_focus():
        from PySide6.QtWidgets import QInputDialog
        m, ok = QInputDialog.getInt(None, "Focus", "Focus for how many minutes?", 30, 5, 240, 5)
        if ok:
            island.start_focus(m)

    def fill_focus_menu():
        focus_menu.clear()
        if island.focus:
            a = focus_menu.addAction(f"Focusing · {island.focus_status()}")
            a.setEnabled(False)
            focus_menu.addAction("End focus", island.end_focus)
            return
        focus_menu.addAction("25 min", lambda: island.start_focus(25))
        focus_menu.addAction("50 min", lambda: island.start_focus(50))
        focus_menu.addAction("Custom…", custom_focus)
        focus_menu.addSeparator()
        focus_menu.addAction("No timer", lambda: island.start_focus(None))
    focus_menu.aboutToShow.connect(fill_focus_menu)
    fill_focus_menu()

    pet_menu = menu.addMenu("Pet")

    def fill_pet_menu():
        pet_menu.clear()
        st = pet_state
        a = pet_menu.addAction(f"Show {st.name}")
        a.setCheckable(True)
        a.setChecked(bool(pref("pet_on")))
        a.toggled.connect(lambda on: set_pref("pet_on", bool(on)))
        f = pet_menu.addAction(f"Feed {st.name}  ({PET.banana_count(st.bananas)})", island.pet.feed)
        f.setEnabled(st.bananas > 0 and st.hunger < 99.5)
        pet_menu.addAction("Rename…", island.pet.card.rename)
        pet_menu.addSeparator()
        pet_menu.addAction("How to earn bananas", lambda: island.show_alert(
            "remind", "Earn bananas", "Focus or finish a timer · take your break · tick off a reminder · come back daily",
            ORANGE, 7000))
    pet_menu.aboutToShow.connect(fill_pet_menu)
    fill_pet_menu()

    # weather + screen brightness
    weather = X.Weather(lambda: _settings, save_settings, log, WEATHER_CITY)
    weather.updated.connect(island.on_weather)
    weather.start()
    brightness = X.BrightnessWatcher()
    brightness.changed.connect(island.on_brightness)
    brightness.start()
    island._keep = (weather, brightness, cal_state, notif_watch, privacy_watch, cricket, pet_state)
    menu.addSeparator()
    if IS_WINDOWS:
        try:  # keep the startup entry pointing at this copy (.exe or moved folder)
            if autostart_enabled():
                set_autostart(True)
        except Exception:
            pass
        a = QAction("Start with Windows", menu)
        a.setCheckable(True)
        a.setChecked(autostart_enabled())
        a.toggled.connect(set_autostart)
        menu.addAction(a)
        menu.addSeparator()
    menu.addSeparator()
    upd_action = menu.addAction(f"Check for updates  (version {APP_VERSION})", island.check_updates)
    news_action = menu.addAction("Announcements from the developer")
    news_action.setCheckable(True)
    news_action.setChecked(bool(pref("news_on")))
    news_action.toggled.connect(lambda on: (set_pref("news_on", bool(on)), on and news.check_now()))
    _ = upd_action
    menu.addAction("Quit", app.quit)
    island.menu = menu

    tray = QSystemTrayIcon(tray_icon(), app)
    tray.setToolTip("Dynamic Island")
    tray.setContextMenu(menu)
    tray.activated.connect(lambda reason: island.toggle_visible()
                           if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.show()

    state = {"hk": None}

    def start_hotkeys():
        if state["hk"]:
            state["hk"].stop()
        hk = Hotkeys(current_hotkeys())
        hk.pressed.connect(island.on_hotkey)
        hk.failed.connect(lambda combo: tray.showMessage(
            "Dynamic Island", f"{pretty_hotkey(combo)} is already used by another app. "
            "Right-click the island > Shortcuts… to pick another."))
        state["hk"] = hk
        QTimer.singleShot(150, hk.start)      # give the old shortcuts a moment to unregister

    def change_shortcuts():
        new = edit_shortcuts_dialog()
        if new is not None:
            save_settings(hotkeys=new)
            start_hotkeys()

    shortcuts_action.triggered.connect(change_shortcuts)
    start_hotkeys()

    island.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
