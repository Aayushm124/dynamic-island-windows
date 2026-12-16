"""Reminders for the Dynamic Island.

Type into the island's search:
    remind me to call mom in 20 min
    remind me at 5pm to submit the assignment
    remind me tomorrow 9am gym
    remind me on friday at 3pm to pay rent
    reminder dec 20 7:30pm pack bags

parse(text) works out when and what; Reminders keeps them in reminders.json so they
survive restarts (one that came due while the PC was off pops up on the next start).
"""
import os
import re
import json
import time
import threading
from datetime import datetime, timedelta

_UNIT = {"s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
         "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
         "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
         "d": 86400, "day": 86400, "days": 86400,
         "w": 604800, "wk": 604800, "week": 604800, "weeks": 604800}
_UNIT_RE = r"(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|wks?|[smhdw])"
_NUM_RE = r"(?:\d+(?:\.\d+)?|an?|one|two|three|four|five|ten|fifteen|twenty|thirty|half an?)"
_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10,
          "fifteen": 15, "twenty": 20, "thirty": 30, "half a": 0.5, "half an": 0.5}
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_DAY_RE = r"(?:mon(?:day)?|tue(?:s|sday)?|wed(?:nesday)?|thu(?:r|rs|rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)"
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MONTH_RE = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
             r"sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_PARTS = {"morning": 9, "afternoon": 15, "evening": 18, "night": 21, "tonight": 21}

_LEAD = re.compile(r"^\s*(?:please\s+)?(?:set\s+(?:a\s+)?)?(?:remind(?:er)?s?|rem)\b(?:\s+me)?[\s:,-]*", re.I)


def is_reminder_text(text):
    return bool(re.match(r"^\s*(?:please\s+)?(?:set\s+(?:a\s+)?)?remind", text or "", re.I))


def _num(s):
    s = s.lower().strip()
    return _WORDS[s] if s in _WORDS else float(s)


def _unit(u):
    u = u.lower()
    return _UNIT.get(u) or _UNIT.get(u.rstrip("s")) or 60


def parse(text, now=None):
    """'remind me to X in 20 min' -> (datetime, 'X').  No time found -> (None, 'X').
    Not a reminder at all -> None."""
    if not is_reminder_text(text):
        return None
    now = (now or datetime.now()).replace(microsecond=0)
    body = _LEAD.sub("", text, count=1)
    spans = []                                   # bits of text that were the time, to cut out

    def take(m):
        spans.append(m.span())

    # 1) relative: "in 20 min", "after 1 hour 30 minutes", "in half an hour", "20 min later"
    rel = re.search(rf"\b(?:in|after)\s+((?:{_NUM_RE}\s*{_UNIT_RE}\b\s*(?:and\s+)?,?\s*)+)", body, re.I) or \
        re.search(rf"\b((?:{_NUM_RE}\s*{_UNIT_RE}\b\s*(?:and\s+)?)+)\s*(?:from now|later)\b", body, re.I)
    if rel:
        secs = sum(_num(n) * _unit(u)
                   for n, u in re.findall(rf"({_NUM_RE})\s*({_UNIT_RE})\b", rel.group(1), re.I))
        if secs > 0:
            take(rel)
            return now + timedelta(seconds=int(secs)), _clean(body, spans)

    day = None
    part = None
    m = re.search(r"\bday after (?:tomorrow|tmrw?)\b", body, re.I)
    if m:
        day = now.date() + timedelta(days=2)
        take(m)
    if day is None:
        m = re.search(r"\b(?:tomorrow|tmrw|tmr|tomorow|kal)\b", body, re.I)
        if m:
            day = now.date() + timedelta(days=1)
            take(m)
    if day is None:
        m = re.search(r"\btoday\b", body, re.I)
        if m:
            day = now.date()
            take(m)
    if day is None:
        m = re.search(r"\btonight\b", body, re.I)
        if m:
            day, part = now.date(), "tonight"
            take(m)
    if day is None:
        m = re.search(rf"\b(?:on\s+|next\s+|this\s+)?({_DAY_RE})\b", body, re.I)
        if m:
            want = next(i for i, d in enumerate(_DAYS) if d.startswith(m.group(1).lower()[:3]))
            ahead = (want - now.weekday()) % 7
            if ahead == 0 or m.group(0).lower().startswith("next"):
                ahead = ahead or 7
            day = now.date() + timedelta(days=ahead)
            take(m)
    if day is None:                              # "20 dec", "20th december", "dec 20", "on 20/12"
        m = re.search(rf"\b(?:on\s+)?(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_RE})\b", body, re.I) or \
            re.search(rf"\b(?:on\s+)?({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", body, re.I)
        if m:
            a, b = m.group(1), m.group(2)
            d, mon = (a, b) if a.isdigit() else (b, a)
            day = _make_date(now, int(d), _MONTHS.index(mon.lower()[:3]) + 1)
            if day:
                take(m)
    if day is None:
        m = re.search(r"\bon\s+(\d{1,2})[/.-](\d{1,2})\b", body, re.I)
        if m:
            day = _make_date(now, int(m.group(1)), int(m.group(2)))     # India: day/month
            if day:
                take(m)

    m = re.search(r"\b(?:in the |this )?(morning|afternoon|evening|night)\b", body, re.I)
    if m:
        part = part or m.group(1).lower()
        take(m)

    # clock time
    hour = minute = None
    ampm = None
    m = re.search(r"\b(?:at\s+)?(\d{1,2})(?:[:.](\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?=\W|$)", body, re.I)
    if m:
        hour, minute, ampm = int(m.group(1)), int(m.group(2) or 0), m.group(3)[0].lower()
    else:
        m = re.search(r"\b(?:at\s+)?(\d{1,2})[:](\d{2})\b", body, re.I) or \
            re.search(r"\bat\s+(\d{1,2})(?:[.](\d{2}))?\b", body, re.I)
        if m:
            hour, minute = int(m.group(1)), int(m.group(2) or 0)
        else:
            m = re.search(r"\b(?:at\s+)?(noon|midday|midnight)\b", body, re.I)
            if m:
                hour, minute, ampm = (0 if m.group(1).lower() == "midnight" else 12), 0, "x"
    if m:
        take(m)
    if hour is not None and (hour > 23 or minute > 59 or (ampm in ("a", "p") and not 1 <= hour <= 12)):
        hour = minute = None

    if day is None and hour is None and part is None:
        return None, _clean(body, spans)

    if hour is not None:
        if ampm == "p" and hour < 12:
            hour += 12
        elif ampm == "a" and hour == 12:
            hour = 0
        elif ampm is None and 1 <= hour <= 11:
            if part in ("afternoon", "evening", "night", "tonight"):
                hour += 12
            elif part == "morning":
                pass
            elif day is None:                    # "at 5": the next 5 o'clock, am or pm
                a = now.replace(hour=hour, minute=minute, second=0)
                b = a + timedelta(hours=12)
                if a <= now:
                    hour = hour + 12 if b > now else hour
            elif hour < 7:                       # "tomorrow at 5" means 5 pm
                hour += 12
    else:
        hour, minute = _PARTS.get(part, 9), 0
    when = datetime.combine(day or now.date(), datetime.min.time()).replace(hour=hour, minute=minute)
    if day is None and when <= now:
        when += timedelta(days=1)
    return when, _clean(body, spans)


def _make_date(now, d, mon):
    for year in (now.year, now.year + 1):
        try:
            x = datetime(year, mon, d).date()
        except ValueError:
            return None
        if x >= now.date():
            return x
    return None


def _clean(body, spans):
    for a, b in sorted(spans, reverse=True):
        body = body[:a] + " " + body[b:]
    body = re.sub(r"\s+", " ", body).strip(" ,.-:")
    for _ in range(3):
        body = re.sub(r"^(?:to|that|about|for|of|i need to|i have to|i must|me)\s+", "", body, flags=re.I)
        body = re.sub(r"\s+(?:at|on|by|in|to)$", "", body, flags=re.I).strip(" ,.-:")
    return body[:1].upper() + body[1:] if body else ""


# ── words for the island ─────────────────────────────────────────────────────
def clock(dt):
    h = dt.hour % 12 or 12
    return f"{h}:{dt.minute:02d} {'AM' if dt.hour < 12 else 'PM'}"


def when_label(dt, now=None):
    now = now or datetime.now()
    days = (dt.date() - now.date()).days
    if days == 0:
        d = "Today"
    elif days == 1:
        d = "Tomorrow"
    elif days == -1:
        d = "Yesterday"
    elif 1 < days < 7:
        d = dt.strftime("%a")
    else:
        d = f"{dt.day} {dt.strftime('%b')}"
    return f"{d} {clock(dt)}"


def in_label(dt, now=None):
    now = now or datetime.now()
    s = int(round((dt - now).total_seconds()))
    if s < 60:
        return "in under a minute" if s > 0 else "now"
    m = (s + 59) // 60
    if m < 60:
        return f"in {m} min"
    h, m = divmod(m, 60)
    if h < 24:
        return f"in {h} h" + (f" {m} min" if m else "")
    d = round(h / 24)
    return f"in {d} day" + ("s" if d > 1 else "")


# ── storage ──────────────────────────────────────────────────────────────────
SNOOZE = 5 * 60          # a reminder you didn't click comes back after 5 minutes
MAX_SHOWS = 3            # ...up to 3 times


class Reminders:
    def __init__(self, path, log=lambda s: None):
        self.path = path
        self.log = log
        self.lock = threading.Lock()
        self.items = []
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            self.items = [x for x in data.get("reminders", [])
                          if isinstance(x, dict) and x.get("id") and isinstance(x.get("at"), (int, float))]
        except FileNotFoundError:
            pass
        except Exception as e:
            log(f"reminders: couldn't read {path} ({e!r})")

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"reminders": self.items}, f, indent=1)
            os.replace(tmp, self.path)
        except Exception as e:
            self.log(f"reminders: couldn't save ({e!r})")

    def add(self, when, text):
        with self.lock:
            r = {"id": f"r{int(time.time() * 1000)}", "text": text or "Reminder",
                 "at": when.timestamp(), "due": when.timestamp(), "shows": 0}
            self.items.append(r)
            self.items.sort(key=lambda x: x["at"])
            self._save()
        self.log(f"reminders: set for {when:%Y-%m-%d %H:%M}")
        return r

    def remove(self, rid):
        with self.lock:
            n = len(self.items)
            self.items = [x for x in self.items if x["id"] != rid]
            if len(self.items) != n:
                self._save()
                return True
        return False

    def upcoming(self):
        with self.lock:
            return sorted((dict(x) for x in self.items), key=lambda x: x["at"])

    def due(self, now_ts=None):
        """Reminders whose time has come (and not shown in the last 5 minutes)."""
        now_ts = now_ts or time.time()
        with self.lock:
            return [dict(x) for x in self.items if x.get("due", x["at"]) <= now_ts]

    def shown(self, rid, now_ts=None):
        """It popped up: bring it back in 5 minutes unless it's clicked, max 3 times."""
        now_ts = now_ts or time.time()
        with self.lock:
            for x in self.items:
                if x["id"] == rid:
                    x["shows"] = x.get("shows", 0) + 1
                    if x["shows"] >= MAX_SHOWS:
                        self.items.remove(x)
                    else:
                        x["due"] = now_ts + SNOOZE
                    self._save()
                    return

    def snooze(self, rid, secs, now_ts=None):
        now_ts = now_ts or time.time()
        with self.lock:
            for x in self.items:
                if x["id"] == rid:
                    x["due"] = x["at"] = now_ts + secs
                    x["shows"] = 0
                    self._save()
                    return True
        return False
