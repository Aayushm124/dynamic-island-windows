"""Notifications from other apps + camera/microphone "in use" dots.

Notifications
    Windows keeps every notification it shows in a small database on your PC
    (%LOCALAPPDATA%\\Microsoft\\Windows\\Notifications\\wpndatabase.db). The official
    listener API needs a Store-packaged app, so the island reads that database
    instead, every ~1.5 s, read-only. Nothing is sent anywhere.

    "Only in the island": Windows' own corner pop-up for an app is switched off with
    its per-app setting (Settings > System > Notifications > <app> > Show notification
    banners). The notification still goes to Windows' list, which is what we read.

Camera / microphone
    Windows records which app is using the camera/mic under
    HKCU\\...\\CapabilityAccessManager\\ConsentStore\\{webcam,microphone}.
    An entry whose LastUsedTimeStop is 0 is in use right now.
"""
import io
import os
import re
import sys
import math
import time
import shutil
import sqlite3
import struct
import tempfile
import threading
import wave
from datetime import datetime, timedelta
import xml.etree.ElementTree as ET

from PySide6.QtCore import QObject, Signal

IS_WINDOWS = sys.platform == "win32"

DB_PATH = os.path.join(os.environ.get("LOCALAPPDATA") or "", "Microsoft", "Windows", "Notifications",
                       "wpndatabase.db")

_KNOWN = [("whatsapp", "WhatsApp"), ("discord", "Discord"), ("telegram", "Telegram"),
          ("teams", "Teams"), ("slack", "Slack"), ("outlook", "Outlook"), ("instagram", "Instagram"),
          ("messenger", "Messenger"), ("gmail", "Gmail"), ("mail.google", "Gmail"), ("spotify", "Spotify"),
          ("phonelink", "Phone Link"), ("yourphone", "Phone Link"), ("signal", "Signal"),
          ("zoom", "Zoom"), ("chrome", "Chrome"), ("msedge", "Edge"), ("microsoftedge", "Edge"),
          ("firefox", "Firefox"), ("brave", "Brave"), ("opera", "Opera")]
BROWSERS = {"chrome", "edge", "firefox", "brave", "opera"}
DEFAULT_APPS = ["whatsapp"]


def filetime_to_dt(ft, local=True):
    """Windows FILETIME (UTC, 100 ns since 1601) -> datetime, in local time by default."""
    try:
        ft = int(ft)
        if ft <= 0:
            return None
        dt = datetime(1601, 1, 1) + timedelta(microseconds=ft // 10)
        return dt + (datetime.now() - datetime.utcnow()) if local else dt
    except Exception:
        return None


def app_from(aumid, attribution=""):
    """('whatsapp', 'WhatsApp') from an app id like '5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App',
    'C:\\...\\Discord.exe' or a Chrome notification whose attribution is web.whatsapp.com."""
    for src in (attribution or "", aumid or ""):
        low = src.lower().replace(" ", "")
        for needle, name in _KNOWN:
            if needle in low:
                if src is attribution and name.lower() in BROWSERS:
                    continue          # a website inside a browser: keep looking at the site name
                return name.lower().replace(" ", ""), name
    a = aumid or "App"
    base = re.split(r"[\\/]", a)[-1]
    base = base.split("!")[0]
    base = re.sub(r"\.exe$", "", base, flags=re.I)
    base = base.split("_")[0]
    base = base.split(".")[-1] or base
    base = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base).strip() or "App"
    return base.lower().replace(" ", ""), base


def parse_toast(payload):
    """(title, body, attribution) from a toast's XML."""
    if isinstance(payload, (bytes, bytearray)):
        payload = payload.decode("utf-8", "replace")
    try:
        root = ET.fromstring(payload)
    except Exception:
        return "", "", ""
    texts, attr = [], ""
    for el in root.iter():
        if el.tag.split("}")[-1] != "text":
            continue
        t = "".join(el.itertext()).strip()
        if not t:
            continue
        if (el.get("placement") or "").lower() == "attribution":
            attr = t
        else:
            texts.append(t)
    title = texts[0] if texts else ""
    body = " ".join(texts[1:]) if len(texts) > 1 else ""
    return title, body, attr


class NotificationReader:
    """Reads new rows from Windows' notification database. No Qt: easy to test."""

    def __init__(self, path=DB_PATH, log=lambda s: None):
        self.path = path
        self.log = log
        self.last_id = None
        self._copy_dir = None
        self._warned = False

    def _connect(self):
        try:
            con = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=1)
            con.execute("SELECT 1 FROM Notification LIMIT 1")
            return con
        except Exception as e:
            first_err = e
        try:                                  # locked: read a fresh copy instead
            if not self._copy_dir:
                self._copy_dir = tempfile.mkdtemp(prefix="island_wpn_")
            dst = os.path.join(self._copy_dir, "wpn.db")
            for ext in ("", "-wal", "-shm"):
                src = self.path + ext
                if os.path.exists(src):
                    shutil.copyfile(src, dst + ext)
                elif os.path.exists(dst + ext):
                    os.remove(dst + ext)
            con = sqlite3.connect(dst, timeout=1)
            con.execute("SELECT 1 FROM Notification LIMIT 1")
            return con
        except Exception as e:
            if not self._warned:
                self._warned = True
                self.log(f"notify: can't read the notification list ({first_err!r} / {e!r})")
            return None

    def poll(self):
        """New notifications since the last call (none on the very first call)."""
        if not os.path.exists(self.path):
            return []
        con = self._connect()
        if not con:
            return []
        try:
            if self.last_id is None:
                row = con.execute("SELECT MAX(Id) FROM Notification").fetchone()
                self.last_id = int(row[0] or 0)
                return []
            rows = con.execute(
                "SELECT n.Id, n.Type, n.Payload, n.ArrivalTime, h.PrimaryId FROM Notification n "
                "LEFT JOIN NotificationHandler h ON h.RecordId = n.HandlerId "
                "WHERE n.Id > ? ORDER BY n.Id", (self.last_id,)).fetchall()
        except Exception as e:
            self.log(f"notify: read failed ({e!r})")
            return []
        finally:
            con.close()
        out = []
        for nid, typ, payload, arrival, aumid in rows:
            self.last_id = max(self.last_id, int(nid))
            if (typ or "").lower() != "toast" or not payload:
                continue
            title, body, attr = parse_toast(payload)
            if not title and not body:
                continue
            key, name = app_from(aumid or "", attr)
            out.append({"id": int(nid), "key": key, "app": name, "aumid": aumid or "", "title": title,
                        "body": body, "site": attr, "when": filetime_to_dt(arrival) or datetime.now()})
        return out

    def recent_apps(self, days=30):
        """Apps that sent notifications lately: [(key, name, aumid)], for the settings menu."""
        con = self._connect() if os.path.exists(self.path) else None
        if not con:
            return []
        try:
            rows = con.execute("SELECT DISTINCT h.PrimaryId, n.Payload FROM Notification n "
                               "JOIN NotificationHandler h ON h.RecordId = n.HandlerId "
                               "WHERE n.Type = 'toast' ORDER BY n.Id DESC LIMIT 400").fetchall()
        except Exception:
            return []
        finally:
            con.close()
        seen, out = set(), []
        for aumid, payload in rows:
            _, _, attr = parse_toast(payload or b"")
            key, name = app_from(aumid or "", attr)
            if key not in seen:
                seen.add(key)
                out.append((key, name, aumid or ""))
        return out


class NotificationWatcher(QObject):
    """Polls in the background and emits each new notification as a dict."""
    arrived = Signal(dict)

    def __init__(self, log=lambda s: None, interval=1.5):
        super().__init__()
        self.reader = NotificationReader(log=log)
        self.interval = interval
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if not IS_WINDOWS:
            return
        self._stop.clear()                    # a quick off/on keeps the same thread running
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.is_set():
            try:
                for n in self.reader.poll():
                    self.arrived.emit(n)
            except Exception as e:
                self.reader.log(f"notify: {e!r}")
            self._stop.wait(self.interval)


# ── "only in the island": Windows' corner pop-up per app ─────────────────────
_BANNER_KEY = r"Software\Microsoft\Windows\CurrentVersion\Notifications\Settings"


def set_windows_banner(aumid, show):
    """Turn Windows' own pop-up for one app on/off. The notification still lands in Windows' list."""
    if not IS_WINDOWS or not aumid:
        return False
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _BANNER_KEY + "\\" + aumid) as k:
            winreg.SetValueEx(k, "ShowBanner", 0, winreg.REG_DWORD, 1 if show else 0)
        return True
    except Exception:
        return False


def windows_banner_on(aumid):
    if not IS_WINDOWS or not aumid:
        return True
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _BANNER_KEY + "\\" + aumid) as k:
            return bool(winreg.QueryValueEx(k, "ShowBanner")[0])
    except Exception:
        return True


# ── camera / microphone in use ───────────────────────────────────────────────
_CAP_KEY = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
_NICE = {"chrome": "Google Chrome", "msedge": "Microsoft Edge", "firefox": "Firefox", "discord": "Discord",
         "zoom": "Zoom", "ms-teams": "Microsoft Teams", "teams": "Microsoft Teams", "obs64": "OBS Studio",
         "obs32": "OBS Studio", "whatsapp": "WhatsApp", "slack": "Slack", "skype": "Skype",
         "windowscamera": "Camera", "brave": "Brave", "opera": "Opera", "telegram": "Telegram"}


def nice_app(entry):
    """'C:#Program Files#Google#Chrome#Application#chrome.exe' or 'Microsoft.WindowsCamera_8wekyb3d8bbwe'
    -> 'Google Chrome' / 'Camera'."""
    base = re.split(r"[#\\/]", entry)[-1]
    base = re.sub(r"\.exe$", "", base, flags=re.I)
    if "_" in base and "." in base.split("_")[0]:          # packaged app family name
        base = base.split("_")[0].split(".")[-1]
    low = base.lower()
    for k, v in _NICE.items():
        if low == k or low.startswith(k):
            return v
    if "whatsapp" in low:
        return "WhatsApp"
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base)


def scan_in_use(own_exe="", errors=None):
    """{'camera': [(app, since)], 'mic': [(app, since)]} for apps using them right now.
    Windows records this per user (HKCU) and, on some PCs, machine-wide (HKLM): both are checked."""
    out = {"camera": [], "mic": []}
    if not IS_WINDOWS:
        return out
    import winreg
    own = (own_exe or "").lower().replace("\\", "#")

    def visit(hive, root, res):
        try:
            k = winreg.OpenKey(hive, root)
        except OSError:
            return
        with k:
            i = 0
            while True:
                try:
                    name = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                if name == "NonPackaged":
                    visit(hive, root + "\\NonPackaged", res)
                    continue
                try:
                    with winreg.OpenKey(k, name) as sk:
                        start = winreg.QueryValueEx(sk, "LastUsedTimeStart")[0]
                        stop = winreg.QueryValueEx(sk, "LastUsedTimeStop")[0]
                except OSError:
                    continue
                except Exception as e:
                    if errors is not None:
                        errors.append(repr(e))
                    continue
                if start and not stop and (not own or name.lower() != own):
                    res.append((nice_app(name), filetime_to_dt(start)))

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        visit(hive, _CAP_KEY + "\\webcam", out["camera"])
        visit(hive, _CAP_KEY + "\\microphone", out["mic"])
    for cap in out:
        seen, uniq = set(), []
        for app, since in out[cap]:
            if app not in seen:
                seen.add(app)
                uniq.append((app, since))
        out[cap] = uniq
    return out


class PrivacyWatcher(QObject):
    changed = Signal(dict)

    def __init__(self, own_exe="", interval=2.0, log=lambda s: None):
        super().__init__()
        self.log = log
        self.own_exe = own_exe
        self.interval = interval
        self._last = None
        self._stop = threading.Event()

    def start(self):
        if not IS_WINDOWS:
            return
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        first, warned = True, False
        while not self._stop.is_set():
            try:
                errs = []
                now = scan_in_use(self.own_exe, errs)
                if errs and not warned:
                    warned = True
                    self.log(f"privacy: couldn't read some entries ({errs[0]})")
                if first:
                    first = False
                    self.log(f"privacy: watching camera/mic (in use now: {[a for a, _ in now['camera']]}"
                             f" / {[a for a, _ in now['mic']]})")
                sig = ({a for a, _ in now["camera"]}, {a for a, _ in now["mic"]})
                if sig != self._last:
                    self._last = sig
                    self.changed.emit(now)
            except Exception as e:
                if not warned:
                    warned = True
                    self.log(f"privacy: scan failed ({e!r})")
            self._stop.wait(self.interval)


# ── notification sound: a calm, warm marimba (our own sound) ───────────────
# Two notes falling a pure 3:2 fifth (660 -> 440 Hz): no beating between them, a dark tone
# (only the 1x and 4x wood partials + a soft body an octave down), a quick but click-free tap,
# a natural fade and a little room. Made on the fly, nothing to ship.
_CHIME = None


def chime_wav():
    global _CHIME
    if _CHIME is None:
        rate, length, vol = 44100, 1.15, 0.30
        a = 440.0
        notes = ((0.0, a * 1.5), (0.19, a))
        partials = ((0.5, 0.75, 1.4), (1, 1.0, 0.0), (4, 0.10, 38.0))   # (multiple, level, extra decay)
        attack, decay = 0.006, 4.2
        n = int(rate * length)
        buf = [0.0] * n
        for start, f in notes:
            s0 = int(start * rate)
            for i in range(s0, n):
                dt = (i - s0) / rate
                env = min(1.0, dt / attack) * math.exp(-dt * decay)
                if env < 1e-4 and dt > attack:
                    break
                v = 0.0
                for mult, amp, pd in partials:
                    v += amp * math.exp(-dt * pd) * math.sin(2 * math.pi * f * mult * dt)
                buf[i] += env * v
        out = buf[:]                                   # small, soft room
        for d_ms, g in ((47, 0.22), (83, 0.154), (131, 0.11), (197, 0.077)):
            d, lp = int(rate * d_ms / 1000), 0.0
            for i in range(d, n):
                lp = lp * 0.7 + buf[i - d] * 0.3
                out[i] += g * lp
        fade = int(rate * 0.05)
        for i in range(fade):
            out[n - 1 - i] *= i / fade
        peak = max(abs(x) for x in out) or 1.0
        frames = b"".join(struct.pack("<h", int(x / peak * vol * 32767)) for x in out)
        buf_io = io.BytesIO()
        with wave.open(buf_io, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(frames)
        _CHIME = buf_io.getvalue()
    return _CHIME


def play_chime():
    if not IS_WINDOWS:
        return

    def run():
        try:
            import winsound
            winsound.PlaySound(chime_wav(), winsound.SND_MEMORY)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()
