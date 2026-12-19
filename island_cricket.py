"""Live cricket scores for the teams you follow.

Data: SportScore's free public API (https://sportscore.com/developers/), no key.
Their terms ask for a visible "SportScore" credit wherever the data is shown; the island
shows it on the Home page line and in the right-click menu.

    /api/widget/team/?sport=cricket&slug=india      -> the team's live / recent / upcoming matches
    /api/widget/match/?sport=cricket&slug=...        -> one match with its full scorecard

The list's own score field is sometimes just "-" for big matches, so the live score is
worked out from the scorecard: runs / wickets fallen / overs from legal balls.
"""
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from PySide6.QtCore import QObject, Signal

BASE = "https://sportscore.com/api/widget/"
SRC = "dynamic-island-windows"
SITE = "https://sportscore.com/"

# (slug, name) — shown as ticks in the menu; any other team can be added by name
POPULAR = [("india", "India"), ("india-women", "India Women"), ("australia", "Australia"),
           ("england", "England"), ("pakistan", "Pakistan"), ("south-africa", "South Africa"),
           ("new-zealand", "New Zealand"), ("sri-lanka", "Sri Lanka"), ("bangladesh", "Bangladesh"),
           ("afghanistan", "Afghanistan"), ("west-indies", "West Indies")]

CODES = {"india": "IND", "australia": "AUS", "england": "ENG", "pakistan": "PAK", "south africa": "SA",
         "new zealand": "NZ", "sri lanka": "SL", "bangladesh": "BAN", "afghanistan": "AFG",
         "west indies": "WI", "ireland": "IRE", "zimbabwe": "ZIM", "netherlands": "NED",
         "scotland": "SCO", "nepal": "NEP", "oman": "OMA", "united arab emirates": "UAE",
         "united states": "USA", "usa": "USA", "canada": "CAN", "namibia": "NAM",
         "chennai super kings": "CSK", "mumbai indians": "MI", "royal challengers bengaluru": "RCB",
         "royal challengers bangalore": "RCB", "kolkata knight riders": "KKR", "delhi capitals": "DC",
         "sunrisers hyderabad": "SRH", "rajasthan royals": "RR", "punjab kings": "PBKS",
         "lucknow super giants": "LSG", "gujarat titans": "GT"}


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")


def code(name):
    n = (name or "").strip()
    low = n.lower()
    women = low.endswith(" women")
    base = low[:-6].strip() if women else low
    c = CODES.get(base)
    if not c:
        words = [w for w in re.split(r"\s+", n) if w]
        c = ("".join(w[0] for w in words[:3]) if len(words) > 1 else n[:3]).upper()
    return c + ("-W" if women else "")


def _get(path, **params):
    params["src"] = SRC
    url = BASE + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "DynamicIslandWindows/1.6 (+github.com/Aayushm124/dynamic-island-windows)"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def _parse_time(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def overs(balls):
    balls = int(balls or 0)
    o, b = divmod(balls, 6)
    return f"{o}" if b == 0 else f"{o}.{b}"


def summarize(m, order=None):
    """A match dict (list entry, or detail with scorecard) -> what the island shows.
    order: the batting team of each innings, if we learned it while the match was live."""
    home, away = m.get("home", ""), m.get("away", "")
    status = m.get("status", "")
    st = (m.get("status_text") or "").lower()
    innings = ((m.get("scorecard") or {}).get("innings")) or []
    out = {"home": home, "away": away, "status": status, "status_text": m.get("status_text", ""),
           "competition": m.get("competition", ""), "url": SITE.rstrip("/") + (m.get("url") or "/"),
           "slug": (m.get("url") or "").strip("/").split("/")[-1], "time": m.get("time", ""),
           "innings": [], "batting": "", "line": "", "chip": ""}
    if innings:
        # whose innings is going on now: "(home)" / "(away)" in the status, then alternate backwards
        cur = home if "(home)" in st else away if "(away)" in st else None
        if cur is None and order and len(order) >= len(innings):
            teams = list(order[:len(innings)])
        else:
            if cur is None:                                   # finished, never seen live: best guess
                cur = away if len(innings) % 2 == 0 else home
            teams = []
            t = cur
            for _ in innings:
                teams.append(t)
                t = away if t == home else home
            teams.reverse()
        for inn, team in zip(innings, teams):
            wk = sum(1 for b in inn.get("batting") or [] if b.get("out"))
            out["innings"].append({"team": team, "runs": int(inn.get("batting_runs") or 0), "wkts": wk,
                                   "overs": overs(inn.get("batting_balls"))})
    if out["innings"]:
        last = out["innings"][-1]
        out["batting"] = last["team"]
        score = f"{last['runs']}/{last['wkts']}" if last["wkts"] < 10 else f"{last['runs']}"
        out["chip"] = f"{code(last['team'])} {score} ({last['overs']})"
        others = [i for i in out["innings"][:-1] if i["team"] != last["team"]]
        line = out["chip"]
        other = away if last["team"] == home else home
        if others and len(out["innings"]) == 2 and status == "live":      # a chase: what's left
            need = others[-1]["runs"] + 1 - last["runs"]
            line += f" · need {need}" if need > 0 else ""
        elif len(out["innings"]) == 1:
            line += f" v {code(other)}"
        out["line"] = line
    else:                                                          # no scorecard: the list's own scores
        hs, as_ = m.get("home_score"), m.get("away_score")
        if hs and hs != "-":
            out["chip"] = f"{code(home)} {hs}"
        if as_ and as_ != "-":
            out["chip"] = (out["chip"] + "  " if out["chip"] else "") + f"{code(away)} {as_}"
        out["line"] = out["chip"] or f"{code(home)} v {code(away)}"
    if status == "finished":
        out["result"] = result(out)
        out["chip"] = out["result"] or out["chip"]
    return out


def result(s):
    inn = s.get("innings") or []
    if len(inn) != 2 or inn[0]["team"] == inn[1]["team"]:
        return ""
    first, second = inn
    if second["runs"] > first["runs"]:
        return f"{code(second['team'])} won by {10 - second['wkts']} wkts"
    if first["runs"] > second["runs"]:
        return f"{code(first['team'])} won by {first['runs'] - second['runs']} runs"
    return "Match tied"


class CricketWatcher(QObject):
    """Checks your teams every 5 minutes; every minute while one of them is playing.
    Emits update(dict or None): the live match to show (or its result, for 30 minutes after it ends)."""
    update = Signal(object)
    RESULT_FOR = 30 * 60

    def __init__(self, get_teams, log=lambda s: None):
        super().__init__()
        self.get_teams = get_teams
        self.log = log
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = None
        self.current = None
        self._seen_live = set()               # matches we showed live (so we can show their result)
        self._ended_at = {}
        self._order = {}                      # match -> batting team of each innings (learned live)
        self._errors = 0

    def start(self):
        self._stop.clear()
        if self._thread and self._thread.is_alive():
            self.refresh()
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        self.current = None
        self.update.emit(None)

    def refresh(self):
        self._wake.set()

    def _run(self):
        while not self._stop.is_set():
            live = False
            try:
                live = self._check()
                self._errors = 0
            except Exception as e:
                self._errors += 1
                if self._errors in (1, 5):
                    self.log(f"cricket: couldn't get scores ({e!r})")
            if self._stop.is_set():
                break
            self._wake.clear()
            self._wake.wait(60 if live else 300)

    def _show(self, s):
        if s != self.current:
            self.current = s
            self.update.emit(s)

    def _check(self):
        teams = [t for t in (self.get_teams() or []) if t]
        pick = None
        for slug in teams:
            data = _get("team/", sport="cricket", slug=slug, limit=4)
            for m in data.get("matches") or []:
                key = (m.get("url"), m.get("time"))
                if m.get("status") == "live":
                    pick = m
                    break
                if (m.get("status") == "finished" and key in self._seen_live
                        and time.time() - self._ended_at.setdefault(key, time.time()) < self.RESULT_FOR):
                    pick = m                                   # it just ended: show the result a while
                    break
            if pick:
                break
        if not pick:
            self._show(None)
            return False
        detail = pick
        slug = (pick.get("url") or "").strip("/").split("/")[-1]
        if slug:
            try:
                d = _get("match/", sport="cricket", slug=slug).get("match") or {}
                if not d.get("time") or d.get("time") == pick.get("time"):
                    detail = dict(pick, **d)
            except Exception as e:
                self.log(f"cricket: match detail failed ({e!r})")
        key = (pick.get("url"), pick.get("time"))
        s = summarize(detail, self._order.get(key))
        if s["status"] == "live" and s["innings"]:
            known = self._order.get(key, [])
            now = [i["team"] for i in s["innings"]]
            self._order[key] = now if len(now) >= len(known) else known
        if s["status"] == "live" and key not in self._seen_live:
            self._seen_live.add(key)
            self.log(f"cricket: following {s['home']} v {s['away']}")
        self._show(s)
        return s["status"] == "live"
