"""
Updates and announcements, straight from this project's GitHub page.

- Updates: once a day the island asks GitHub "what's the newest release?". If it's newer than this
  copy, the island offers it; one click downloads the new DynamicIsland.exe, swaps it in and restarts.
- Announcements: every few hours the island reads announcements.json from the repository, and shows
  each active message once. The developer posts a message by editing that file on GitHub.

Nothing about the user is sent: these are plain downloads of public files.
"""
import os
import sys
import glob
import json
import time
import subprocess
import threading
import urllib.error
import urllib.request
from datetime import datetime, date

from PySide6.QtCore import QObject, Signal

REPO = "Aayushm124/dynamic-island-windows"          # change this if you fork the project
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
NEWS_URL = f"https://raw.githubusercontent.com/{REPO}/main/announcements.json"
CONFIG_URL = f"https://raw.githubusercontent.com/{REPO}/main/config.json"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
UA = {"User-Agent": "DynamicIslandWindows", "Accept": "application/vnd.github+json"}


def vtuple(v):
    """'v1.10.2' -> (1, 10, 2); anything odd -> (0,)."""
    out = []
    for part in str(v or "").strip().lstrip("vV").split("."):
        num = "".join(ch for ch in part if ch.isdigit())
        if not num:
            break
        out.append(int(num))
    return tuple(out) or (0,)


def newer(a, b):
    return vtuple(a) > vtuple(b)


def frozen():
    """True when running as the built DynamicIsland.exe (only then can it replace itself)."""
    return bool(getattr(sys, "frozen", False))


def exe_path():
    return os.path.abspath(sys.executable)


def fresh_env():
    """Environment for starting a new copy of the exe as its own app.

    A one-file exe unpacks itself to a temp folder and leaves variables pointing there.
    If the new copy inherits them it uses the OLD copy's temp folder, which is deleted
    when the old copy quits -> "no Qt platform plugin could be initialized"."""
    env = dict(os.environ)
    tmp = os.path.normcase(getattr(sys, "_MEIPASS", "") or "")
    for k in list(env):
        if k.upper().startswith(("_PYI", "_MEI")):
            env.pop(k)
        elif tmp and k.upper() != "PATH" and tmp in os.path.normcase(env[k]):
            env.pop(k)                         # QT_PLUGIN_PATH, QTWEBENGINEPROCESS_PATH, ...
    if tmp and "PATH" in env:                  # drop the old temp folder from PATH
        parts = [p for p in env["PATH"].split(os.pathsep) if tmp not in os.path.normcase(p)]
        env["PATH"] = os.pathsep.join(parts)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def cleanup_old():
    """Remove the previous version left behind by the last update."""
    if not frozen():
        return
    old = os.path.splitext(exe_path())[0] + ".old.exe"
    for _ in range(20):
        try:
            if os.path.exists(old):
                os.remove(old)
            return
        except OSError:
            time.sleep(0.5)          # the old copy may still be closing


def wait_for_exit(pid, timeout=20):
    """After an update the new copy waits for the old one to close (it still holds the hotkeys)."""
    try:
        import psutil
        psutil.Process(int(pid)).wait(timeout=timeout)
    except Exception:
        pass


def _get_json(url, timeout=15):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ═════════════════════════════════════ updates ════════════════════════════════════
class Updater(QObject):
    available = Signal(dict)       # {"version", "notes", "url", "size", "page"}
    up_to_date = Signal(str)       # newest version on GitHub
    failed = Signal(str)
    progress = Signal(int)         # 0..100 while downloading
    ready = Signal(str)            # path of the downloaded new .exe
    retrying = Signal(int)         # connection dropped at this %, resuming

    def __init__(self, version, log=lambda m: None):
        super().__init__()
        self.version, self.log = version, log
        self.busy = False

    def check(self):
        threading.Thread(target=self._check, daemon=True).start()

    def _latest_without_api(self):
        """GitHub's API allows 60 checks an hour per internet connection - on shared Wi-Fi that runs
        out. The public release page has no such limit: its address tells us the newest version."""
        req = urllib.request.Request(RELEASES_PAGE, headers={"User-Agent": UA["User-Agent"]}, method="HEAD")
        with urllib.request.urlopen(req, timeout=15) as r:
            final = r.geturl()
        tag = final.rstrip("/").rsplit("/", 1)[-1]
        if not tag.lower().startswith("v"):
            raise IOError(f"unexpected release page {final}")
        return {"tag_name": tag, "body": "", "html_url": final,
                "assets": [{"name": "DynamicIsland.exe", "size": 0,
                            "browser_download_url": f"https://github.com/{REPO}/releases/download/{tag}/DynamicIsland.exe"}]}

    def _check(self):
        try:
            try:
                rel = _get_json(API_LATEST)
            except urllib.error.HTTPError as e:
                if e.code not in (403, 429):
                    raise
                rel = self._latest_without_api()
            tag = rel.get("tag_name", "")
            asset = next((a for a in rel.get("assets", []) if a.get("name", "").lower().endswith(".exe")), None)
            if newer(tag, self.version) and asset:
                self.available.emit({"version": tag.lstrip("vV"), "notes": (rel.get("body") or "").strip(),
                                     "url": asset["browser_download_url"], "size": int(asset.get("size") or 0),
                                     "page": rel.get("html_url") or RELEASES_PAGE})
            else:
                self.up_to_date.emit(tag.lstrip("vV") or self.version)
        except Exception as e:
            self.log(f"update: check failed ({e!r})")
            self.failed.emit("Couldn't reach GitHub - check your internet")

    def download(self, info):
        if self.busy:
            return
        self.busy = True
        threading.Thread(target=self._download, args=(info,), daemon=True).start()

    def _download(self, info):
        """Download the new .exe, picking up where it left off whenever the connection drops - on
        shaky Wi-Fi a 240 MB file rarely arrives in one go. The partial file is kept (per version),
        so even closing the island and trying again later resumes instead of starting from zero."""
        target = os.path.splitext(exe_path())[0] + ".new.exe"
        part = target + f".{info.get('version', 'x')}.part"
        for old in glob.glob(target + ".*.part"):          # leftovers from other versions
            if old != part:
                try:
                    os.remove(old)
                except OSError:
                    pass
        size = int(info.get("size") or 0)
        fails, last = 0, -1
        try:
            while True:
                have = os.path.getsize(part) if os.path.exists(part) else 0
                if size and have >= size:
                    break
                headers = {"User-Agent": UA["User-Agent"]}
                if have:
                    headers["Range"] = f"bytes={have}-"
                try:
                    req = urllib.request.Request(info["url"], headers=headers)
                    with urllib.request.urlopen(req, timeout=45) as r:
                        resumed = have and r.status == 206
                        if not resumed:
                            have = 0                        # server sent the whole file again
                        if not size:
                            size = int(r.headers.get("Content-Length") or 0) + have
                        if have:
                            self.log(f"update: resuming at {have // (1 << 20)} MB")
                        with open(part, "ab" if resumed else "wb") as f:
                            while True:
                                chunk = r.read(256 * 1024)
                                if not chunk:
                                    break
                                f.write(chunk)
                                have += len(chunk)
                                fails = 0                   # it's moving again
                                pct = int(have * 100 / size) if size else 0
                                if pct != last:
                                    last = pct
                                    self.progress.emit(min(pct, 99))
                    if not size or have >= size:
                        break
                    raise IOError("connection closed early")
                except urllib.error.HTTPError as e:
                    if e.code == 416:                        # asked past the end: start over cleanly
                        os.remove(part)
                        continue
                    if e.code in (403, 404, 410):
                        raise
                    fails += 1
                    err = e
                except Exception as e:                       # timeouts, resets, Wi-Fi blips
                    fails += 1
                    err = e
                else:
                    continue
                self.log(f"update: connection dropped ({err!r}), retry {fails}")
                if fails > 12:
                    raise err
                self.retrying.emit(last if last >= 0 else 0)
                time.sleep(min(30, 2 * fails))
            with open(part, "rb") as f:
                head = f.read(2)
            if head != b"MZ" or (size and os.path.getsize(part) != size):
                os.remove(part)
                raise IOError("the download was incomplete")
            if os.path.exists(target):
                os.remove(target)
            os.replace(part, target)
            self.progress.emit(100)
            self.ready.emit(target)
        except Exception as e:
            self.log(f"update: download failed ({e!r})")
            self.failed.emit("The update stopped - try again and it'll pick up where it left off")
        finally:
            self.busy = False

    def install(self, new_path):
        """Swap the files and start the new copy. Returns True if the caller should now quit."""
        cur = exe_path()
        old = os.path.splitext(cur)[0] + ".old.exe"
        try:
            if os.path.exists(old):
                os.remove(old)
            os.replace(cur, old)               # Windows lets a running .exe be renamed
            os.replace(new_path, cur)
        except OSError as e:
            self.log(f"update: couldn't swap files ({e!r})")
            try:                               # put things back the way they were
                if not os.path.exists(cur) and os.path.exists(old):
                    os.replace(old, cur)
            except OSError:
                pass
            return False
        flags = 0x00000008 | 0x00000200        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        subprocess.Popen([cur, "--after-update", str(os.getpid())], close_fds=True,
                         env=fresh_env(),
                         creationflags=flags if sys.platform == "win32" else 0)
        self.log("update: installed, restarting")
        return True


# ═══════════════════════════════════ announcements ═══════════════════════════════════
def _day(s):
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def active_messages(data, version, seen, today=None):
    """Messages from announcements.json that should show now, oldest first."""
    today = today or date.today()
    out = []
    for m in (data or {}).get("messages", []):
        if not isinstance(m, dict) or not m.get("id") or not (m.get("title") or m.get("text")):
            continue
        if m["id"] in seen:
            continue
        start, end = _day(m.get("start")), _day(m.get("end"))
        if (start and today < start) or (end and today > end):
            continue
        if m.get("min_version") and vtuple(version) < vtuple(m["min_version"]):
            continue
        if m.get("max_version") and vtuple(version) > vtuple(m["max_version"]):
            continue
        link = str(m.get("link") or "")
        out.append({"id": str(m["id"]), "title": str(m.get("title") or "")[:80],
                    "text": str(m.get("text") or "")[:200],
                    "link": link if link.startswith("https://") else ""})
    return out


class News(QObject):
    message = Signal(dict)

    def __init__(self, version, get_seen, log=lambda m: None, url=NEWS_URL, every=3 * 3600):
        super().__init__()
        self.version, self.get_seen, self.log, self.url, self.every = version, get_seen, log, url, every
        self._wake = threading.Event()
        self._stop = False

    def start(self, delay=20):
        threading.Thread(target=self._loop, args=(delay,), daemon=True).start()

    def check_now(self):
        self._wake.set()

    def stop(self):
        self._stop = True
        self._wake.set()

    def _loop(self, delay):
        self._wake.wait(delay)
        while not self._stop:
            self._wake.clear()
            try:
                data = _get_json(self.url + f"?t={int(time.time() // 300)}")
                for m in active_messages(data, self.version, set(self.get_seen())):
                    self.message.emit(m)
            except Exception as e:
                self.log(f"news: {e!r}")
            self._wake.wait(self.every)
