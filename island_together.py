"""
Things friends do together over the island's call connection (see island_call.py):

- Listen together: one island (the host) shares what it's playing; friends who join hear the same song
  at the same moment - on their own Spotify (Premium, connected in the island) or, without that, on
  YouTube playing hidden inside the island. Pause, play, skip and seek follow the host; a guest's
  controls are passed on to the host, so everyone stays together.
- Send files: offer a file to a friend; if they accept, it goes laptop to laptop into their
  Downloads\\Dynamic Island folder and their island's file shelf.
"""
import os
import re
import time
import uuid
import hashlib
import threading

from PySide6.QtCore import QObject, Signal, QTimer

LISTEN_HEARTBEAT = 6.0        # host sends where it is at least this often (seconds)
LISTEN_TIMEOUT = 30.0         # guest gives up if the host goes quiet this long
DRIFT = 3.0                   # re-sync when a guest is more than this many seconds off
INVITE_TTL = 120.0
FILE_CHUNK = 192 * 1024
FILE_MAX = 500 * 1024 * 1024
OFFER_TTL = 90.0


def norm(s):
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def same_track(a_title, a_artist, b_title, b_artist):
    ta, tb = norm(a_title), norm(b_title)
    if not ta or not tb:
        return False
    return (ta == tb or ta.startswith(tb) or tb.startswith(ta)) and (
        not norm(a_artist) or not norm(b_artist) or norm(a_artist)[:6] in norm(b_artist)
        or norm(b_artist)[:6] in norm(a_artist))


# ═════════════════════════════════ playback for guests ═════════════════════════════════
class SpotifyEngine:
    """Plays the shared song on the guest's own Spotify (needs Premium + the island connected)."""
    name = "spotify"

    def __init__(self, spotify, local, log):
        self.sp, self.local, self.log = spotify, local, log
        self.title = self.artist = None
        self._uri_cache = {}

    def start(self, st, pos):
        self.title, self.artist = st["title"], st["artist"]

        def run():
            try:
                uri = st.get("uri") or self._uri_cache.get((st["title"], st["artist"]))
                if not uri:
                    uri = self.sp.find_uri(st["title"], st["artist"])
                    self._uri_cache[(st["title"], st["artist"])] = uri
                if not uri:
                    self.log(f"listen: '{st['title']}' isn't on Spotify")
                    return
                self.sp.play_at(uri, pos)
                if not st.get("playing", True):
                    time.sleep(0.8)
                    self.sp.pause()
            except Exception as e:
                self.log(f"listen: spotify start failed ({e!r})")
        threading.Thread(target=run, daemon=True).start()

    def state(self):
        """(title, artist, playing, pos) of the guest's Spotify, from the island's own media reading."""
        m = self.local()
        if not m or "spotify" not in str(m.get("app", "")).lower():
            return None
        return m["title"], m["artist"], m["playing"], m["pos"]

    def play(self):
        threading.Thread(target=self.sp.resume, daemon=True).start()

    def pause(self):
        threading.Thread(target=self.sp.pause, daemon=True).start()

    def seek(self, pos):
        self.sp.seek(pos)

    def stop(self):
        self.pause()
        self.title = None


class YouTubeEngine(QObject):
    """Plays the shared song from YouTube in a hidden player inside the island."""
    name = "youtube"
    _found = Signal(str, str, float)       # key, video id, start position

    def __init__(self, make_window, find_video, log):
        super().__init__()
        self.make_window, self.find_video, self.log = make_window, find_video, log
        self.win = None
        self.vid = None
        self.title = self.artist = None
        self.key = None
        self._st = None                    # last status from the player: (pos, playing, time)
        self._found.connect(self._load)
        self._poll = QTimer(self)
        self._poll.setInterval(1500)
        self._poll.timeout.connect(self._read)

    def start(self, st, pos):
        self.title, self.artist = st["title"], st["artist"]
        key = f"{st['title']}|{st['artist']}"
        self.key = key
        want_play = st.get("playing", True)
        t0 = time.monotonic()

        def run():
            try:
                vid = self.find_video(st["title"], st["artist"])
            except Exception as e:
                self.log(f"listen: youtube lookup failed ({e!r})")
                vid = None
            if vid:
                # the song kept going while we looked it up
                self._found.emit(key, vid, pos + ((time.monotonic() - t0) if want_play else 0) + 0.4)
            else:
                self.log(f"listen: '{st['title']}' not found on YouTube")
        threading.Thread(target=run, daemon=True).start()

    def _load(self, key, vid, pos):
        if key != self.key:
            return                            # the song changed while we looked it up
        if self.win is None:
            self.win = self.make_window()
            # a real (but off-screen) window: some players only start in a window that is "shown"
            self.win.setGeometry(-6000, -6000, 320, 180)
            self.win.show()
        self.vid = vid
        self.win.load(vid, max(0.0, pos))
        self._st = (pos, True, time.monotonic())
        self._try_play(pos, 0)
        self._poll.start()

    def _try_play(self, pos, tries):
        if self.win is None or self.vid is None:
            return

        def cb(res):
            if res != "playing" and tries < 20:
                QTimer.singleShot(500, lambda: self._try_play(pos + 0.5, tries + 1))
        self.win.js("play", pos, cb)

    def _read(self):
        if self.win is None or self.vid is None:
            return

        def cb(st):
            try:
                import json
                st = json.loads(st) if isinstance(st, str) else st
                self._st = (float(st[0]), bool(st[1]), time.monotonic())
            except Exception:
                pass
        self.win.js("status", cb=cb)

    def state(self):
        if self.vid is None or self._st is None:
            return None
        pos, playing, at = self._st
        return self.title, self.artist, playing, pos + ((time.monotonic() - at) if playing else 0)

    def play(self):
        if self.win and self.vid:
            p = self.state()
            self.win.js("play", p[3] if p else 0)
            self._st = (p[3] if p else 0, True, time.monotonic())

    def pause(self):
        if self.win and self.vid:
            self.win.js("pause")
            p = self.state()
            self._st = (p[3] if p else 0, False, time.monotonic())

    def seek(self, pos):
        if self.win and self.vid:
            self.win.js("play", pos)
            self._st = (pos, True, time.monotonic())

    def stop(self):
        self._poll.stop()
        if self.win and self.vid:
            self.win.js("pause")
        self.vid = self.title = self.key = None
        self._st = None


# ═══════════════════════════════════ listen together ═══════════════════════════════════
class Listen(QObject):
    """Host and guest sides of Listen together. `event(kind, info)` reports what the user should see:
    invited, joined, left, ended, guest_joined, guest_left, error."""
    event = Signal(str, dict)

    def __init__(self, send, now_playing, control, spotify_ready, make_engine, log=lambda m: None):
        super().__init__()
        self.send, self.now_playing, self.control = send, now_playing, control
        self.spotify_ready, self.make_engine, self.log = spotify_ready, make_engine, log
        self.role = None              # None | "host" | "guest"
        self.guests = {}              # host: code -> name
        self.host = None              # guest: (code, name)
        self.invites = {}             # guest: code -> (name, title, artist, time)
        self.st = None                # guest: last state from the host (+ "recv" time)
        self.engine = None
        self._last_sent = None
        self._sent_at = 0.0
        self._host_uri = (None, None)
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)

    # ── status for the island ─────────────────────────────────────────────
    def active(self):
        return self.role is not None

    def partners(self):
        if self.role == "host":
            return list(self.guests.values())
        if self.role == "guest" and self.host:
            return [self.host[1]]
        return []

    def with_code(self, code):
        return (self.role == "host" and code in self.guests) or (self.role == "guest" and self.host
                                                                 and self.host[0] == code)

    def pending_invite(self, code):
        inv = self.invites.get(code)
        return inv if inv and time.monotonic() - inv[3] < INVITE_TTL else None

    # ── host side ─────────────────────────────────────────────────────────
    def invite(self, code, name, my_name):
        now = self.now_playing()
        if not now:
            self.event.emit("error", {"title": "Play a song first", "sub": "Then invite friends to listen"})
            return False
        if self.role == "guest":
            self.leave()
        self.role = "host"
        self.send(code, {"t": "listen_invite", "name": my_name, "title": now["title"], "artist": now["artist"]})
        self.guests.setdefault(code, None)       # None = invited, not joined yet
        self._pending_names = getattr(self, "_pending_names", {})
        self._pending_names[code] = name
        self.timer.start()
        self.log(f"listen: invited {code}")
        return True

    def _state(self):
        now = self.now_playing()
        if not now:
            return {"t": "listen_state", "title": "", "artist": "", "playing": False, "pos": 0, "duration": 0}
        uri = self._host_uri[1] if self._host_uri[0] == (now["title"], now["artist"]) else None
        return {"t": "listen_state", "title": now["title"], "artist": now["artist"], "playing": bool(now["playing"]),
                "pos": round(float(now["pos"]), 2), "duration": round(float(now.get("duration") or 0), 1),
                "uri": uri}

    def set_host_uri(self, title, artist, uri):
        self._host_uri = ((title, artist), uri)
        self._broadcast(force=True)

    def _broadcast(self, force=False):
        if self.role != "host":
            return
        joined = [c for c, n in self.guests.items() if n]
        if not joined:
            return
        st = self._state()
        now = time.monotonic()
        last = self._last_sent
        changed = (last is None or st["title"] != last["title"] or st["playing"] != last["playing"]
                   or st.get("uri") != last.get("uri"))
        if last and not changed and st["playing"]:
            expected = last["pos"] + (now - self._sent_at)
            changed = abs(st["pos"] - expected) > 2.0      # you seeked
        elif last and not changed and not st["playing"]:
            changed = abs(st["pos"] - last["pos"]) > 2.0
        if force or changed or now - self._sent_at >= LISTEN_HEARTBEAT:
            for c in joined:
                self.send(c, st)
            self._last_sent, self._sent_at = st, now

    def on_host_media(self):
        """Call whenever the island's own music changes (play/pause/skip/seek)."""
        if self.role == "host":
            self._broadcast()

    # ── guest side ────────────────────────────────────────────────────────
    def join(self, code):
        inv = self.pending_invite(code)
        if not inv:
            self.event.emit("error", {"title": "Invite expired", "sub": "Ask them to invite you again"})
            return
        if self.role:
            self.leave()
        self.role, self.host = "guest", (code, inv[0])
        self.invites.pop(code, None)
        self.engine = self.make_engine("spotify" if self.spotify_ready() else "youtube")
        self.send(code, {"t": "listen_join"})
        self.st = None
        self.timer.start()
        self.log(f"listen: joined {code} via {self.engine.name}")
        self.event.emit("joined", {"name": inv[0], "engine": self.engine.name})

    def decline(self, code):
        if self.invites.pop(code, None):
            self.send(code, {"t": "listen_decline"})

    def guest_control(self, action, value=None):
        """A guest pressed play/pause/next/prev/seek: the host does it, so everyone follows."""
        if self.role != "guest" or not self.host:
            return False
        self.send(self.host[0], {"t": "listen_ctl", "action": action,
                                 "value": None if value is None else float(value)})
        return True

    def _apply(self, force_restart=False):
        st, eng = self.st, self.engine
        if not st or not eng:
            return
        if not st["title"]:
            if eng.title:
                eng.stop()
            return
        expected = st["pos"] + ((time.monotonic() - st["recv"]) if st["playing"] else 0.0)
        cur = eng.state()
        if force_restart or not eng.title or not same_track(eng.title, eng.artist, st["title"], st["artist"]):
            eng.start(st, expected)
            self._started_at = time.monotonic()
            return
        if cur is None:
            if time.monotonic() - getattr(self, "_started_at", 0) > 15:
                eng.start(st, expected)                  # it never got going: try again
                self._started_at = time.monotonic()
            return
        title, artist, playing, pos = cur
        if not same_track(title, artist, st["title"], st["artist"]):
            if time.monotonic() - getattr(self, "_started_at", 0) > 8:
                eng.start(st, expected)
                self._started_at = time.monotonic()
            return
        if st["playing"] and not playing:
            eng.play()
        elif not st["playing"] and playing:
            eng.pause()
        elif st["playing"] and abs(pos - expected) > DRIFT:
            self.log(f"listen: re-sync {pos:.1f} -> {expected:.1f}")
            eng.seek(expected)

    def leave(self, tell=True):
        if self.role == "guest":
            if tell and self.host:
                self.send(self.host[0], {"t": "listen_leave"})
            if self.engine:
                self.engine.stop()
            name = self.host[1] if self.host else ""
            self.role, self.host, self.st, self.engine = None, None, None, None
            self.timer.stop()
            self.event.emit("left", {"name": name})
        elif self.role == "host":
            if tell:
                for c in self.guests:
                    self.send(c, {"t": "listen_end"})
            self.role, self.guests, self._last_sent = None, {}, None
            self.timer.stop()
            self.event.emit("ended", {})

    # ── messages from friends ─────────────────────────────────────────────
    def on_data(self, code, d, friend_name):
        t = d.get("t")
        if t == "listen_invite":
            name = friend_name or str(d.get("name") or "")[:40] or code
            self.invites[code] = (name, str(d.get("title", ""))[:120], str(d.get("artist", ""))[:120],
                                  time.monotonic())
            self.event.emit("invited", {"code": code, "name": name, "title": d.get("title", ""),
                                        "artist": d.get("artist", "")})
        elif t == "listen_join" and self.role == "host" and code in self.guests:
            name = (getattr(self, "_pending_names", {}) or {}).get(code) or friend_name or code
            self.guests[code] = name
            self._broadcast(force=True)
            self.event.emit("guest_joined", {"code": code, "name": name})
        elif t == "listen_decline" and self.role == "host" and code in self.guests:
            name = (getattr(self, "_pending_names", {}) or {}).get(code) or friend_name or code
            self.guests.pop(code, None)
            self.event.emit("guest_declined", {"name": name})
            if not self.guests:
                self.leave(tell=False)
        elif t == "listen_leave" and self.role == "host" and code in self.guests:
            name = self.guests.pop(code) or friend_name or code
            self.event.emit("guest_left", {"name": name})
            if not self.guests:
                self.role, self._last_sent = None, None
                self.timer.stop()
        elif t == "listen_ctl" and self.role == "host" and self.guests.get(code):
            action, value = d.get("action"), d.get("value")
            if action in ("toggle", "play", "pause", "next", "prev", "seek"):
                self.control(action, value)
                QTimer.singleShot(700, lambda: self._broadcast(force=True))
        elif t == "listen_state" and self.role == "guest" and self.host and self.host[0] == code:
            first = self.st is None
            st = {k: d.get(k) for k in ("title", "artist", "playing", "pos", "duration", "uri")}
            st["title"], st["artist"] = str(st["title"] or ""), str(st["artist"] or "")
            st["pos"], st["playing"] = float(st["pos"] or 0), bool(st["playing"])
            st["recv"] = time.monotonic()
            self.st = st
            self._apply(force_restart=first)
        elif t == "listen_end" and self.role == "guest" and self.host and self.host[0] == code:
            name = self.host[1]
            self.leave(tell=False)
            self.event.emit("host_ended", {"name": name})

    def _tick(self):
        if self.role == "host":
            self._broadcast()
        elif self.role == "guest":
            if self.st and time.monotonic() - self.st["recv"] > LISTEN_TIMEOUT:
                name = self.host[1] if self.host else ""
                self.leave(tell=False)
                self.event.emit("lost", {"name": name})
                return
            if self.st and time.monotonic() - getattr(self, "_last_apply", 0) >= 2:
                self._last_apply = time.monotonic()
                self._apply()

    def external_info(self):
        """What the island should show as 'now playing' while a guest listens via YouTube."""
        if self.role != "guest" or not self.engine or self.engine.name != "youtube" or not self.st:
            return None
        cur = self.engine.state()
        st = self.st
        if not st["title"]:
            return None
        playing = cur[2] if cur else st["playing"]
        pos = cur[3] if cur else st["pos"]
        return {"title": st["title"], "artist": st["artist"], "playing": playing, "pos": pos,
                "duration": float(st.get("duration") or 0), "key": (st["title"], st["artist"], "listen")}


# ═════════════════════════════════════ files ═════════════════════════════════════
def safe_name(name):
    name = os.path.basename(str(name or "file")).strip().replace("\x00", "")
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "file"
    return name[:120]


def unique_path(folder, name):
    base, ext = os.path.splitext(name)
    path, n = os.path.join(folder, name), 2
    while os.path.exists(path) or os.path.exists(path + ".part"):
        path = os.path.join(folder, f"{base} ({n}){ext}")
        n += 1
    return path


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


class Files(QObject):
    """Send and receive files. `event(kind, info)`: offered, waiting, accepted, declined, progress,
    sent, received, failed."""
    event = Signal(str, dict)

    def __init__(self, phone, is_friend, folder, log=lambda m: None):
        super().__init__()
        self.phone, self.is_friend, self.folder, self.log = phone, is_friend, folder, log
        self.out = {}      # id -> {"to", "path", "name", "size", "seq", "md5", "f", "started"}
        self.inc = {}      # id -> {"from", "name", "size", "path", "f", "got", "md5", "time", "accepted"}
        self.timer = QTimer(self)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self._expire)
        self.timer.start()

    # ── sending ───────────────────────────────────────────────────────────
    def offer(self, to, path, to_name=""):
        try:
            size = os.path.getsize(path)
        except OSError:
            self.event.emit("failed", {"name": os.path.basename(path), "msg": "Can't read that file"})
            return
        if size > FILE_MAX:
            self.event.emit("failed", {"name": os.path.basename(path), "msg": "Files up to 500 MB can be sent"})
            return
        fid = uuid.uuid4().hex[:12]
        name = safe_name(os.path.basename(path))
        self.out[fid] = {"to": to, "path": path, "name": name, "size": size, "seq": 0, "md5": hashlib.md5(),
                         "f": None, "started": time.monotonic(), "to_name": to_name, "accepted": False}
        self.phone.send_obj(to, {"t": "file_offer", "id": fid, "name": name, "size": size})
        self.event.emit("waiting", {"id": fid, "name": name, "to_name": to_name, "size": size})

    def _send_next(self, fid):
        o = self.out.get(fid)
        if not o:
            return
        if o["f"] is None:
            o["f"] = open(o["path"], "rb")
        data = o["f"].read(FILE_CHUNK)
        if not data:
            o["f"].close()
            self.phone.send_obj(o["to"], {"t": "file_done", "id": fid, "md5": o["md5"].hexdigest()})
            o["finished"] = True
            return
        o["md5"].update(data)
        seq = o["seq"]
        o["seq"] += 1
        o["sent"] = o.get("sent", 0) + len(data)
        pct = int(o["sent"] * 100 / max(1, o["size"]))
        if pct != o.get("pct"):
            o["pct"] = pct
            self.event.emit("progress", {"id": fid, "name": o["name"], "pct": pct, "dir": "out",
                                         "who": o["to_name"]})
        self.phone.send_chunk(o["to"], fid, seq, data, lambda b, fid=fid: self._after_chunk(fid, b))

    def _after_chunk(self, fid, buffered):
        o = self.out.get(fid)
        if not o:
            return
        if buffered is None or buffered < 0:
            self._fail_out(fid, "The connection dropped")
            return
        if buffered > 2_000_000:                 # let the connection catch up
            QTimer.singleShot(40, lambda: self.phone.buffered(o["to"], lambda b: self._after_chunk(fid, b)))
        else:
            self._send_next(fid)

    def _fail_out(self, fid, msg):
        o = self.out.pop(fid, None)
        if o:
            if o["f"]:
                o["f"].close()
            self.event.emit("failed", {"name": o["name"], "msg": msg})

    def cancel_out(self, fid):
        o = self.out.get(fid)
        if o:
            self.phone.send_obj(o["to"], {"t": "file_cancel", "id": fid})
            self._fail_out(fid, "Cancelled")

    # ── receiving ─────────────────────────────────────────────────────────
    def accept(self, fid):
        i = self.inc.get(fid)
        if not i or i["accepted"]:
            return
        os.makedirs(self.folder, exist_ok=True)
        i["path"] = unique_path(self.folder, i["name"])
        i["f"] = open(i["path"] + ".part", "wb")
        i["accepted"], i["time"] = True, time.monotonic()
        self.phone.send_obj(i["from"], {"t": "file_accept", "id": fid})
        self.event.emit("accepted", {"id": fid, "name": i["name"], "from_name": i["from_name"]})

    def decline(self, fid):
        i = self.inc.pop(fid, None)
        if i:
            self.phone.send_obj(i["from"], {"t": "file_decline", "id": fid})

    def pending_from(self, code):
        return [(fid, i) for fid, i in self.inc.items() if i["from"] == code and not i["accepted"]]

    def on_chunk(self, code, fid, seq, b64):
        import base64
        i = self.inc.get(fid)
        if not i or not i["accepted"] or i["from"] != code or i["f"] is None:
            return
        if seq != i["next"]:
            self._fail_in(fid, "Pieces arrived out of order")
            return
        data = base64.b64decode(b64)
        i["f"].write(data)
        i["md5"].update(data)
        i["got"] += len(data)
        i["next"] += 1
        i["time"] = time.monotonic()
        if i["got"] > i["size"]:
            self._fail_in(fid, "Got more than was offered")
            return
        pct = int(i["got"] * 100 / max(1, i["size"]))
        if pct != i.get("pct"):
            i["pct"] = pct
            self.event.emit("progress", {"id": fid, "name": i["name"], "pct": pct, "dir": "in",
                                         "who": i["from_name"]})

    def _fail_in(self, fid, msg, tell=True):
        i = self.inc.pop(fid, None)
        if not i:
            return
        if i.get("f"):
            i["f"].close()
            try:
                os.remove(i["path"] + ".part")
            except OSError:
                pass
        if tell:
            self.phone.send_obj(i["from"], {"t": "file_cancel", "id": fid})
        if i["accepted"]:
            self.event.emit("failed", {"name": i["name"], "msg": msg})

    def on_data(self, code, d, friend_name):
        t, fid = d.get("t"), str(d.get("id", ""))[:40]
        if t == "file_offer":
            if not self.is_friend(code):
                self.log(f"files: ignored a file from {code} (not a friend)")
                self.phone.send_obj(code, {"t": "file_decline", "id": fid, "why": "not_friend"})
                return
            size = int(d.get("size") or 0)
            if size <= 0 or size > FILE_MAX:
                self.phone.send_obj(code, {"t": "file_decline", "id": fid, "why": "size"})
                return
            name = safe_name(d.get("name"))
            self.inc[fid] = {"from": code, "from_name": friend_name or code, "name": name, "size": size,
                             "path": None, "f": None, "got": 0, "next": 0, "md5": hashlib.md5(),
                             "time": time.monotonic(), "accepted": False}
            self.event.emit("offered", {"id": fid, "name": name, "size": size, "from_name": friend_name or code,
                                        "code": code})
        elif t == "file_accept" and fid in self.out and self.out[fid]["to"] == code:
            self.out[fid]["accepted"] = True
            self.event.emit("sending", {"id": fid, "name": self.out[fid]["name"],
                                        "to_name": self.out[fid]["to_name"]})
            self._send_next(fid)
        elif t == "file_decline" and fid in self.out and self.out[fid]["to"] == code:
            o = self.out.pop(fid)
            self.event.emit("declined", {"name": o["name"], "to_name": o["to_name"],
                                         "why": d.get("why", "")})
        elif t == "file_done" and fid in self.inc and self.inc[fid]["from"] == code:
            i = self.inc[fid]
            if i["got"] != i["size"] or i["md5"].hexdigest() != d.get("md5"):
                self._fail_in(fid, "The file arrived damaged")
                return
            i["f"].close()
            os.replace(i["path"] + ".part", i["path"])
            self.inc.pop(fid, None)
            self.phone.send_obj(code, {"t": "file_ok", "id": fid})
            self.event.emit("received", {"name": i["name"], "path": i["path"], "from_name": i["from_name"]})
        elif t == "file_ok" and fid in self.out and self.out[fid]["to"] == code:
            o = self.out.pop(fid)
            self.event.emit("sent", {"name": o["name"], "to_name": o["to_name"]})
        elif t == "file_cancel":
            if fid in self.out and self.out[fid]["to"] == code:
                self._fail_out(fid, "Stopped by the other side")
            elif fid in self.inc and self.inc[fid]["from"] == code:
                self._fail_in(fid, "They stopped sending", tell=False)

    def on_failed(self, code, tag):
        """The connection to `code` couldn't send something (they went offline)."""
        if tag == "file_offer":
            for fid, o in list(self.out.items()):
                if o["to"] == code and not o["accepted"]:
                    self.out.pop(fid)
                    self.event.emit("failed", {"name": o["name"], "msg": f"{o['to_name'] or code} is offline"})

    def _expire(self):
        now = time.monotonic()
        for fid, i in list(self.inc.items()):
            if not i["accepted"] and now - i["time"] > OFFER_TTL:
                self.decline(fid)
            elif i["accepted"] and now - i["time"] > 60:
                self._fail_in(fid, "The transfer stalled")
        for fid, o in list(self.out.items()):
            if not o["accepted"] and now - o["started"] > OFFER_TTL + 10:
                self.out.pop(fid)
                self.event.emit("declined", {"name": o["name"], "to_name": o["to_name"], "why": "timeout"})
