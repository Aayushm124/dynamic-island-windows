"""
Extras for Dynamic Island: theme effects, weather, volume / brightness, downloads,
calendar and timer helpers. Everything here fails quietly: if a feature can't run
on a PC (missing package, no permission, no internet) the island simply skips it.
"""
import os
import re
import sys
import json
import math
import time
import random
import threading
import urllib.parse
import urllib.request
from datetime import datetime, date, timedelta

from PySide6.QtCore import Qt, QObject, Signal, QPointF, QRectF
from PySide6.QtGui import QColor, QPainterPath, QPen, QBrush, QRadialGradient, QPolygonF

IS_WINDOWS = sys.platform == "win32"

# ═══════════════════════════════ Festival dates ═══════════════════════════════
DIWALI = [date(2026, 11, 8), date(2027, 10, 29), date(2028, 10, 17)]
HOLI = [date(2027, 3, 22), date(2028, 3, 11)]

RAIN_CODES = set(range(51, 68)) | {80, 81, 82, 95, 96, 99}
SNOW_CODES = set(range(71, 78)) | {85, 86}

THEMES = [("auto", "Auto (by date & weather)"), ("off", "Off"), ("winter", "Winter snow"),
          ("diwali", "Diwali"), ("holi", "Holi"), ("monsoon", "Monsoon rain"), ("night", "Night sky")]


def auto_theme(now, weather_code=None):
    d = now.date()
    if any(-3 <= (d - x).days <= 2 for x in DIWALI):
        return "diwali"
    if any(-1 <= (d - x).days <= 1 for x in HOLI):
        return "holi"
    if weather_code in SNOW_CODES:
        return "winter"
    if weather_code in RAIN_CODES:
        return "monsoon"
    if d.month == 12 or d.month == 1 or (d.month == 2 and d.day <= 10):
        return "winter"
    if now.hour >= 21 or now.hour < 6:
        return "night"
    return None


def is_night(now):
    return now.hour >= 22 or now.hour < 6


def glyph_tops(path, x0, x1, y0, y1, step=1.5):
    """Top edge of a text outline: [(x, y_top or None)] every `step` px."""
    tops = []
    x = x0
    while x <= x1:
        top = None
        y = y0
        while y <= y1:
            if path.contains(QPointF(x, y)):
                top = y
                break
            y += 0.75
        tops.append((x, top))
        x += step
    return tops


# ═════════════════════════════════ Effects ════════════════════════════════════
HOLI_COLORS = [QColor(255, 61, 139), QColor(255, 214, 10), QColor(48, 209, 88),
               QColor(10, 132, 255), QColor(191, 90, 242), QColor(255, 159, 10)]
SPARK_COLORS = [QColor(255, 214, 102), QColor(255, 179, 64), QColor(255, 236, 170)]
FIREWORK_COLORS = [QColor(255, 80, 80), QColor(255, 214, 10), QColor(48, 209, 88),
                   QColor(90, 200, 250), QColor(191, 90, 242), QColor(255, 159, 10)]


class Effects:
    """Particle effects drawn inside the island. Coordinates are widget pixels."""

    def __init__(self):
        self.theme = None
        self.density = 1.0
        self.w = self.h = 0
        self.t = 0.0
        self.flakes, self.bursts, self.rain, self.drops = [], [], [], []
        self.sparks, self.fireworks, self.puffs = [], [], []
        self.pile = []                 # snow height per 2-px column along the bottom
        self.caps = {}                 # text key -> [snow height per column]
        self.text_key, self.text_tops = None, []
        self.cap_max = 3.2
        self._spawn = 0.0
        self._stars, self._stars_size = [], None
        self.wipe_t = None             # monsoon wiper progress
        self.plow = None               # little snowplow clearing the pile: {"x", "dir", "speed", "load"}
        self._plow_rest = 12.0         # seconds until a plow may come again

    # ── control ──────────────────────────────────────────────────────────
    def set_theme(self, theme):
        if theme != self.theme:
            self.theme = theme
            self.flakes, self.rain, self.sparks, self.puffs = [], [], [], []
            if theme != "monsoon":
                self.drops = []

    @property
    def active(self):
        return bool(self.theme or self.bursts or self.fireworks or any(self.pile) or self.plow
                    or self.drops or any(any(c) for c in self.caps.values()))

    def set_text(self, key, tops, cap_max=3.2):
        """Register the clock digits so snow can settle on them."""
        self.cap_max = cap_max
        if key != self.text_key:
            self.text_key, self.text_tops = key, tops
            self.caps.setdefault(key, [0.0] * len(tops))
            if len(self.caps) > 6:
                for k in list(self.caps)[:-6]:
                    if k != key:
                        self.caps.pop(k, None)

    def clear_text(self):
        self.text_key, self.text_tops = None, []

    def shake(self):
        """Hover in winter: knock the snow off in a little burst."""
        for i, hgt in enumerate(self.pile):
            if hgt > 0.6 and random.random() < 0.6:
                self._burst(i * 2.0, self.h - hgt, (255, 255, 255))
        self.pile = [0.0] * len(self.pile)
        if self.text_key in self.caps:
            for (x, top), c in zip(self.text_tops, self.caps[self.text_key]):
                if top is not None and c > 0.4:
                    self._burst(x, top - c, (255, 255, 255))
            self.caps[self.text_key] = [0.0] * len(self.text_tops)

    def wipe(self):
        """Hover in monsoon: a windscreen-wiper sweep clears the droplets."""
        if self.drops:
            self.wipe_t = 0.0

    def firework(self, count=2):
        for _ in range(count):
            x = random.uniform(self.w * 0.2, self.w * 0.8)
            y = random.uniform(self.h * 0.25, self.h * 0.6)
            col = random.choice(FIREWORK_COLORS)
            n = int(26 * max(0.5, self.density))
            for k in range(n):
                a = 2 * math.pi * k / n + random.uniform(-0.1, 0.1)
                sp = random.uniform(30, 70) * (0.6 + 0.4 * min(1.0, self.h / 80))
                self.fireworks.append([x, y, math.cos(a) * sp, math.sin(a) * sp, 1.2, 1.2, col])

    def _burst(self, x, y, rgb):
        self.bursts.append([x, y, random.uniform(-25, 25), random.uniform(-55, -20), 0.7, 0.7,
                            random.uniform(0.7, 1.4), rgb])

    # ── snowplow ─────────────────────────────────────────────────────────
    def plow_size(self, h):
        return max(9.0, min(16.0, h * 0.32))

    def send_plow(self, direction=None):
        """A little snowplow drives in from one end and pushes the snow out the other."""
        if self.plow or not self.w:
            return
        d = direction or random.choice((1, -1))
        s = self.plow_size(self.h)
        self.plow = {"x": -1.2 * s if d > 0 else self.w + 1.2 * s, "dir": d,
                     "speed": max(55.0, self.w / 3.2), "load": 0.0}

    def _step_plow(self, dt, w, h, maxpile):
        self._plow_rest = max(0.0, self._plow_rest - dt)
        if self.plow is None:
            if self.theme == "winter" and self._plow_rest <= 0 and self.pile:
                full = sum(1 for v in self.pile if v >= maxpile * 0.8) / len(self.pile)
                if full >= 0.55:
                    self.send_plow()
            return
        pl = self.plow
        s = self.plow_size(h)
        pl["x"] += pl["dir"] * pl["speed"] * dt
        # the blade clears every column it passes; the snow piles up in front of it and flies off
        front = pl["x"] + pl["dir"] * 0.8 * s
        col = int(front / 2)
        for j in range(col - 2, col + 3):
            if 0 <= j < len(self.pile) and self.pile[j] > 0:
                got = self.pile[j]
                self.pile[j] = 0.0
                pl["load"] = min(1.0, pl["load"] + got / 25.0)
                if random.random() < min(0.9, got / 3.0):
                    self.bursts.append([front, h - s * 0.55, pl["dir"] * (pl["speed"] + random.uniform(15, 60)),
                                        random.uniform(-85, -35), 0.6, 0.6, random.uniform(0.7, 1.5),
                                        (255, 255, 255)])
        # behind the plow the road stays clear even if new flakes land on it for a moment
        back = pl["x"] - pl["dir"] * 1.0 * s
        lo, hi = sorted((int(back / 2), int(front / 2)))
        for j in range(max(0, lo), min(len(self.pile), hi + 1)):
            self.pile[j] = 0.0
        if (pl["dir"] > 0 and pl["x"] > w + 1.3 * s) or (pl["dir"] < 0 and pl["x"] < -1.3 * s):
            self.plow = None
            self._plow_rest = 25.0

    def _draw_plow(self, p):
        pl = self.plow
        h = self.h
        s = self.plow_size(h)
        p.save()
        p.translate(pl["x"], h)
        p.scale(pl["dir"], 1)                 # the drawing faces +x; flip for the other way
        bob = math.sin(self.t * 22) * 0.25    # a little engine wobble
        p.setPen(Qt.PenStyle.NoPen)
        # snow heap in front of the blade
        if pl["load"] > 0.02:
            p.setBrush(QColor(248, 250, 255, 240))
            r = s * (0.18 + 0.32 * pl["load"])
            p.drawEllipse(QPointF(s * 0.86 + r * 0.5, -r * 0.55), r, r * 0.75)
        # body: dump box + cab
        p.setBrush(QColor(255, 149, 0))
        p.drawRoundedRect(QRectF(-s * 0.95, -s * 0.74 + bob, s * 0.86, s * 0.44), s * 0.08, s * 0.08)
        p.setBrush(QColor(255, 179, 64))
        p.drawRoundedRect(QRectF(-s * 0.16, -s * 1.0 + bob, s * 0.62, s * 0.70), s * 0.1, s * 0.1)
        p.setBrush(QColor(150, 205, 255, 230))  # window
        p.drawRoundedRect(QRectF(s * 0.06, -s * 0.9 + bob, s * 0.32, s * 0.26), s * 0.05, s * 0.05)
        # beacon on the roof, blinking
        on = int(self.t * 4) % 2 == 0
        p.setBrush(QColor(255, 210, 40) if on else QColor(160, 110, 20))
        p.drawEllipse(QPointF(s * 0.12, -s * 1.06 + bob), s * 0.09, s * 0.07)
        if on:
            p.setBrush(QColor(255, 210, 40, 70))
            p.drawEllipse(QPointF(s * 0.12, -s * 1.06 + bob), s * 0.24, s * 0.18)
        # headlight
        p.setBrush(QColor(255, 250, 220))
        p.drawEllipse(QPointF(s * 0.47, -s * 0.48 + bob), s * 0.05, s * 0.05)
        # blade
        p.setBrush(QColor(205, 210, 220))
        p.drawPolygon(QPolygonF([QPointF(s * 0.58, -s * 0.66), QPointF(s * 0.70, -s * 0.70),
                                 QPointF(s * 0.84, -s * 0.05), QPointF(s * 0.58, -s * 0.05)]))
        p.setBrush(QColor(120, 126, 138))
        p.drawRect(QRectF(s * 0.44, -s * 0.42, s * 0.16, s * 0.08))   # blade arm
        # wheels
        for wx in (-s * 0.66, s * 0.22):
            p.setBrush(QColor(28, 28, 32))
            p.drawEllipse(QPointF(wx, -s * 0.2), s * 0.2, s * 0.2)
            p.setBrush(QColor(140, 140, 150))
            p.drawEllipse(QPointF(wx, -s * 0.2), s * 0.08, s * 0.08)
        p.restore()

    # ── simulation ───────────────────────────────────────────────────────
    def step(self, dt, w, h):
        dt = min(dt, 0.1)
        self.t += dt
        if (w, h) != (self.w, self.h):
            cols = max(1, int(w / 2) + 1)
            if self.pile:   # resample the snow pile to the new width
                old = self.pile
                self.pile = [old[min(len(old) - 1, int(i * len(old) / cols))] for i in range(cols)]
            else:
                self.pile = [0.0] * cols
            self.w, self.h = w, h
        th = self.theme
        rate = self.density

        # snow
        if th == "winter":
            self._spawn += dt * rate * max(2.5, w / 55)
            while self._spawn >= 1:
                self._spawn -= 1
                self.flakes.append([random.uniform(0, w), -2, random.uniform(0.7, 1.7),
                                    random.uniform(9, 20), random.uniform(0, 6.3), random.uniform(4, 10)])
        maxpile = 3.0 if h < 50 else 7.0
        keep = []
        caps = self.caps.get(self.text_key)
        for f in self.flakes:
            f[1] += f[3] * dt
            f[0] += math.sin(self.t * 1.4 + f[4]) * f[5] * dt
            landed = False
            if caps is not None and self.text_tops:
                x0 = self.text_tops[0][0]
                i = int(round((f[0] - x0) / 1.5))
                if 0 <= i < len(self.text_tops):
                    top = self.text_tops[i][1]
                    if top is not None and top - caps[i] - 1 <= f[1] <= top + 2:
                        cm = self.cap_max
                        caps[i] = min(cm, caps[i] + f[2] * 0.55)
                        for j in (i - 2, i - 1, i + 1, i + 2):
                            if 0 <= j < len(caps) and self.text_tops[j][1] is not None:
                                caps[j] = min(cm, caps[j] + f[2] * (0.3 if abs(j - i) == 1 else 0.12))
                        landed = True
            if not landed:
                col = int(f[0] / 2)
                if 0 <= col < len(self.pile) and f[1] >= h - self.pile[col] - 0.5:
                    for j in range(col - 1, col + 2):
                        if 0 <= j < len(self.pile):
                            self.pile[j] = min(maxpile, self.pile[j] + f[2] * (0.45 if j == col else 0.2))
                    landed = True
            if not landed and -5 < f[0] < w + 5 and f[1] < h + 5:
                keep.append(f)
        self.flakes = keep
        self._step_plow(dt, w, h, maxpile)
        if th != "winter":   # melt
            self.pile = [max(0.0, p - dt * 1.5) for p in self.pile]
            for k in self.caps:
                self.caps[k] = [max(0.0, c - dt * 1.5) for c in self.caps[k]]

        # bursts (snow knocked off) + fireworks
        for b in self.bursts:
            b[0] += b[2] * dt
            b[1] += b[3] * dt
            b[3] += 120 * dt
            b[4] -= dt
        self.bursts = [b for b in self.bursts if b[4] > 0]
        for f in self.fireworks:
            f[0] += f[2] * dt
            f[1] += f[3] * dt
            f[2] *= 0.97
            f[3] = f[3] * 0.97 + 45 * dt
            f[4] -= dt
        self.fireworks = [f for f in self.fireworks if f[4] > 0]

        # rain + droplets
        if th == "monsoon":
            self._spawn += dt * rate * max(8, w / 14)
            while self._spawn >= 1:
                self._spawn -= 1
                self.rain.append([random.uniform(0, w + 30), -10, random.uniform(260, 380),
                                  random.uniform(6, 12)])
            if random.random() < dt * rate * (w / 120) and len(self.drops) < 40 * rate:
                self.drops.append([random.uniform(6, w - 6), random.uniform(4, h - 4),
                                   random.uniform(0.8, 1.8), 0.0])
        for r_ in self.rain:
            r_[1] += r_[2] * dt
            r_[0] -= r_[2] * 0.12 * dt
        self.rain = [r_ for r_ in self.rain if r_[1] < h + 20]
        for d in self.drops:
            d[2] = min(3.0, d[2] + dt * 0.12)
            if d[2] > 2.4:
                d[3] = min(40, d[3] + 30 * dt)       # heavy drops slide down
                d[1] += d[3] * dt
        self.drops = [d for d in self.drops if d[1] < h + 4]
        if th != "monsoon" and self.drops and random.random() < dt * 2:
            self.drops.pop(0)
        if self.wipe_t is not None:
            self.wipe_t += dt / 0.55
            ang = math.pi * min(1.0, self.wipe_t)
            cx, cy = w / 2, h + 4
            self.drops = [d for d in self.drops
                          if math.atan2(cy - d[1], cx - d[0]) > ang + 0.05 or self.wipe_t < 0]
            if self.wipe_t >= 1.0:
                self.wipe_t = None
                self.drops = []

        # diwali sparks
        if th == "diwali":
            self._spawn += dt * rate * max(3, w / 45)
            while self._spawn >= 1:
                self._spawn -= 1
                life = random.uniform(1.2, 2.4)
                self.sparks.append([random.uniform(0, w), h + 2, random.uniform(-6, 6),
                                    -random.uniform(14, 30), life, life, random.uniform(0.7, 1.5),
                                    random.choice(SPARK_COLORS)])
        for s in self.sparks:
            s[0] += s[2] * dt + math.sin(self.t * 3 + s[1]) * 0.15
            s[1] += s[3] * dt
            s[4] -= dt
        self.sparks = [s for s in self.sparks if s[4] > 0]

        # holi colour puffs
        if th == "holi":
            if random.random() < dt * rate * max(1.2, w / 140):
                life = random.uniform(3.5, 6)
                self.puffs.append([random.uniform(-10, w), random.uniform(0, h),
                                   random.uniform(-6, 12), random.uniform(-3, 3),
                                   random.uniform(10, max(14, h * 0.45)), life, life,
                                   random.choice(HOLI_COLORS)])
        for pf in self.puffs:
            pf[0] += pf[2] * dt
            pf[1] += pf[3] * dt
            pf[5] -= dt
        self.puffs = [pf for pf in self.puffs if pf[5] > 0]

    # ── drawing ──────────────────────────────────────────────────────────
    def holi_color(self):
        return QColor.fromHsvF((self.t * 0.12) % 1.0, 0.75, 1.0)

    def draw_back(self, p, w, h):
        th = self.theme
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        if th == "night":
            if self._stars_size != (int(w), int(h)):
                rnd = random.Random(7)
                n = int(max(6, w * h / 700) * max(0.5, self.density))
                self._stars = [(rnd.uniform(4, w - 4), rnd.uniform(3, h - 3), rnd.uniform(0.5, 1.3),
                                rnd.uniform(0, 6.3), rnd.uniform(0.6, 1.8)) for _ in range(n)]
                self._stars_size = (int(w), int(h))
            for x, y, r, ph, sp in self._stars:
                a = 0.25 + 0.55 * (0.5 + 0.5 * math.sin(self.t * sp + ph))
                p.setBrush(QColor(255, 255, 255, int(255 * a * 0.8)))
                p.drawEllipse(QPointF(x, y), r, r)
        for pf in self.puffs:
            x, y, _, _, rad, life, total, col = pf
            k = min(1.0, (total - life) / 0.8, life / 1.2)
            g = QRadialGradient(QPointF(x, y), rad)
            c = QColor(col)
            c.setAlpha(int(70 * k))
            g.setColorAt(0, c)
            c2 = QColor(col)
            c2.setAlpha(0)
            g.setColorAt(1, c2)
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(x, y), rad, rad)
        if self.rain:
            p.setPen(QPen(QColor(170, 200, 255, 70), 1))
            for x, y, v, ln in self.rain:
                p.drawLine(QPointF(x, y), QPointF(x + ln * 0.12, y - ln))
        p.restore()

    def draw_front(self, p, w, h):
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        # snow pile along the bottom
        if any(v > 0.15 for v in self.pile):
            path = QPainterPath()
            path.moveTo(0, h + 1)
            for i, v in enumerate(self.pile):
                path.lineTo(i * 2.0, h - v)
            path.lineTo(w, h + 1)
            path.closeSubpath()
            p.setBrush(QColor(245, 248, 255, 235))
            p.drawPath(path)
        if self.plow:
            self._draw_plow(p)
        # snow caps on the digits
        caps = self.caps.get(self.text_key)
        if caps and any(c > 0.2 for c in caps):
            p.setBrush(QColor(255, 255, 255, 250))
            seg = []
            for (x, top), c in zip(self.text_tops, caps):
                if top is not None and c > 0.2:
                    seg.append((x, top, c))
                elif seg:
                    self._draw_cap(p, seg)
                    seg = []
            if seg:
                self._draw_cap(p, seg)
        for x, y, r, *_ in self.flakes:
            p.setBrush(QColor(255, 255, 255, 225))
            p.drawEllipse(QPointF(x, y), r, r)
        for x, y, vx, vy, life, total, r, rgb in self.bursts:
            p.setBrush(QColor(*rgb, int(230 * life / total)))
            p.drawEllipse(QPointF(x, y), r, r)
        # droplets on the glass
        for x, y, r, v in self.drops:
            p.setBrush(QColor(200, 220, 255, 55))
            p.drawEllipse(QPointF(x, y), r, r * 1.1)
            p.setBrush(QColor(255, 255, 255, 140))
            p.drawEllipse(QPointF(x - r * 0.35, y - r * 0.4), r * 0.3, r * 0.3)
            if v > 0:
                p.setBrush(QColor(200, 220, 255, 25))
                p.drawRoundedRect(QRectF(x - r * 0.4, y - 10, r * 0.8, 10), 1, 1)
        if self.wipe_t is not None:
            ang = math.pi * min(1.0, self.wipe_t)
            cx, cy = w / 2, h + 4
            ln = max(w, h) * 0.8
            p.setPen(QPen(QColor(255, 255, 255, 90), 2))
            p.drawLine(QPointF(cx, cy), QPointF(cx - math.cos(ang) * ln, cy - math.sin(ang) * ln))
            p.setPen(Qt.PenStyle.NoPen)
        # diwali sparks + fireworks
        for x, y, vx, vy, life, total, r, col in self.sparks:
            k = life / total
            a = int(255 * min(1.0, k * 1.6) * (0.6 + 0.4 * math.sin(self.t * 20 + x)))
            c = QColor(col)
            c.setAlpha(max(0, min(255, a)))
            p.setBrush(c)
            p.drawEllipse(QPointF(x, y), r, r)
        for x, y, vx, vy, life, total, col in self.fireworks:
            c = QColor(col)
            c.setAlpha(int(255 * life / total))
            p.setBrush(c)
            p.drawEllipse(QPointF(x, y), 1.3, 1.3)
            c.setAlpha(int(90 * life / total))
            p.setBrush(c)
            p.drawEllipse(QPointF(x - vx * 0.04, y - vy * 0.04), 1.0, 1.0)
        p.restore()

    @staticmethod
    def _draw_cap(p, seg):
        path = QPainterPath()
        path.moveTo(seg[0][0] - 0.75, seg[0][1] + 0.6)
        for x, top, c in seg:
            path.lineTo(x, top - c)
        path.lineTo(seg[-1][0] + 0.75, seg[-1][1] + 0.6)
        for x, top, c in reversed(seg):
            path.lineTo(x, top + 0.6)
        path.closeSubpath()
        p.drawPath(path)

    @staticmethod
    def draw_diya(p, cx, cy, t, s=1.0):
        """Small clay lamp with a flickering flame (Diwali)."""
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        bowl = QPainterPath()
        bowl.moveTo(cx - 6 * s, cy + 1 * s)
        bowl.quadTo(cx, cy + 8 * s, cx + 6 * s, cy + 1 * s)
        bowl.lineTo(cx + 8 * s, cy - 0.5 * s)
        bowl.lineTo(cx + 4 * s, cy + 1 * s)
        bowl.closeSubpath()
        p.setBrush(QColor(196, 98, 45))
        p.drawPath(bowl)
        fl = 1 + 0.18 * math.sin(t * 17) + 0.1 * math.sin(t * 29)
        g = QRadialGradient(QPointF(cx, cy - 3 * s), 9 * s)
        g.setColorAt(0, QColor(255, 200, 80, 120))
        g.setColorAt(1, QColor(255, 160, 40, 0))
        p.setBrush(QBrush(g))
        p.drawEllipse(QPointF(cx, cy - 3 * s), 9 * s, 9 * s)
        flame = QPainterPath()
        top = cy - 9 * s * fl
        flame.moveTo(cx, top)
        flame.quadTo(cx + 3.2 * s, cy - 3 * s, cx, cy - 0.5 * s)
        flame.quadTo(cx - 3.2 * s, cy - 3 * s, cx, top)
        p.setBrush(QColor(255, 196, 60))
        p.drawPath(flame)
        p.setBrush(QColor(255, 250, 220))
        p.drawEllipse(QPointF(cx, cy - 2.6 * s), 1.1 * s, 1.6 * s)
        p.restore()


# ═════════════════════════════════ Weather ════════════════════════════════════
WEATHER_TEXT = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog",
                51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
                61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
                71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Showers",
                81: "Showers", 82: "Heavy showers", 85: "Snow showers", 86: "Snow showers",
                95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm"}


def weather_kind(code):
    if code is None:
        return None
    if code in (0, 1):
        return "clear"
    if code == 2:
        return "partly"
    if code in (3,):
        return "cloud"
    if code in (45, 48):
        return "fog"
    if code in SNOW_CODES:
        return "snow"
    if code in (95, 96, 99):
        return "storm"
    if code in RAIN_CODES:
        return "rain"
    return "cloud"


def _get_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "DynamicIslandWindows/1.2"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


class Weather(QObject):
    """Current weather from Open-Meteo (free, no key). Location from your IP, or a city you set."""
    updated = Signal(object)

    def __init__(self, get_settings, save_settings, log=lambda m: None, city=""):
        super().__init__()
        self._get, self._save, self._log, self.city = get_settings, save_settings, log, city
        self.data = None

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _location(self):
        loc = self._get().get("weather_loc")
        if self.city:
            if not loc or loc.get("query") != self.city:
                j = _get_json("https://geocoding-api.open-meteo.com/v1/search?count=1&name="
                              + urllib.parse.quote(self.city))
                r = (j.get("results") or [None])[0]
                if r:
                    loc = {"lat": r["latitude"], "lon": r["longitude"], "city": r["name"], "query": self.city}
                    self._save(weather_loc=loc)
            return loc
        if loc and time.time() - loc.get("at", 0) < 6 * 3600 and not loc.get("query"):
            return loc
        try:
            j = _get_json("https://ipapi.co/json/")
            loc = {"lat": j["latitude"], "lon": j["longitude"], "city": j.get("city", ""), "at": time.time()}
        except Exception:
            j = _get_json("https://ipwho.is/")
            loc = {"lat": j["latitude"], "lon": j["longitude"], "city": j.get("city", ""), "at": time.time()}
        self._save(weather_loc=loc)
        return loc

    def _loop(self):
        while True:
            try:
                loc = self._location()
                if loc:
                    j = _get_json("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
                                  "&current=temperature_2m,weather_code,is_day&timezone=auto"
                                  % (loc["lat"], loc["lon"]))
                    cur = j.get("current") or {}
                    code = int(cur.get("weather_code", 0))
                    self.data = {"temp": round(cur.get("temperature_2m", 0)), "code": code,
                                 "is_day": bool(cur.get("is_day", 1)), "city": loc.get("city", ""),
                                 "text": WEATHER_TEXT.get(code, ""), "kind": weather_kind(code)}
                    self.updated.emit(self.data)
                    time.sleep(20 * 60)
                    continue
            except Exception as e:
                self._log(f"weather: {e}")
            time.sleep(5 * 60)


def draw_weather_icon(p, kind, c, s, is_day=True):
    """Tiny vector weather icons. c = centre, s = size in px."""
    p.save()
    x, y = c.x(), c.y()
    sun = QColor(255, 204, 0)
    cloud = QColor(225, 230, 240)
    partly = kind == "partly"
    if kind in ("clear", "partly"):
        # partly cloudy: sun/moon peeks out top-right, the cloud sits in front, bottom-left
        cx, cy = (x, y) if not partly else (x + s * 0.2, y - s * 0.2)
        k = 1.0 if not partly else (0.8 if is_day else 0.95)
        if is_day:
            p.setPen(QPen(sun, max(1.0, s * 0.09), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            r = s * 0.22 * k
            for i in range(8):
                a = i * math.pi / 4
                p.drawLine(QPointF(cx + math.cos(a) * r * 1.45, cy + math.sin(a) * r * 1.45),
                           QPointF(cx + math.cos(a) * r * 1.95, cy + math.sin(a) * r * 1.95))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(sun)
            p.drawEllipse(QPointF(cx, cy), r, r)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 222, 120))           # warm moon, so it stands apart from the white cloud
            r = s * 0.34 * k
            moon = QPainterPath()
            moon.addEllipse(QPointF(cx, cy), r, r)
            cut = QPainterPath()
            cut.addEllipse(QPointF(cx + r * 0.55, cy - r * 0.38), r * 0.85, r * 0.85)
            p.drawPath(moon.subtracted(cut))
        if kind == "clear":
            p.restore()
            return
    p.setPen(Qt.PenStyle.NoPen)
    if partly:                                       # smaller cloud, lower-left, with a dark rim so the
        x, y, s = x - s * 0.1, y + s * 0.12, s * 0.8   # sun/moon behind it reads as a separate shape
    cl = QPainterPath()
    cl.setFillRule(Qt.FillRule.WindingFill)          # overlapping puffs fill solid (no holes)
    cl.addEllipse(QPointF(x - s * 0.18, y + s * 0.05), s * 0.2, s * 0.2)
    cl.addEllipse(QPointF(x + s * 0.02, y - s * 0.07), s * 0.26, s * 0.26)
    cl.addEllipse(QPointF(x + s * 0.24, y + s * 0.07), s * 0.18, s * 0.18)
    cl.addRoundedRect(QRectF(x - s * 0.38, y + s * 0.02, s * 0.8, s * 0.24), s * 0.12, s * 0.12)
    cl = cl.simplified()
    if partly:
        p.setPen(QPen(QColor(0, 0, 0, 230), max(1.2, s * 0.1)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(cl)
        p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(cloud if kind != "storm" else QColor(170, 175, 190))
    p.drawPath(cl)
    if kind == "rain":
        p.setPen(QPen(QColor(100, 170, 255), max(1.0, s * 0.08)))
        for dx in (-0.18, 0.02, 0.22):
            p.drawLine(QPointF(x + s * dx, y + s * 0.34), QPointF(x + s * (dx - 0.06), y + s * 0.5))
    elif kind == "snow":
        p.setBrush(QColor(255, 255, 255))
        for dx in (-0.18, 0.02, 0.22):
            p.drawEllipse(QPointF(x + s * dx, y + s * 0.44), s * 0.05, s * 0.05)
    elif kind == "storm":
        p.setBrush(QColor(255, 214, 10))
        p.drawPolygon(QPolygonF([QPointF(x + s * 0.02, y + s * 0.24), QPointF(x - s * 0.12, y + s * 0.48),
                                 QPointF(x, y + s * 0.46), QPointF(x - s * 0.06, y + s * 0.62),
                                 QPointF(x + s * 0.14, y + s * 0.38), QPointF(x + s * 0.02, y + s * 0.4)]))
    elif kind == "fog":
        p.setPen(QPen(QColor(200, 205, 215), max(1.0, s * 0.07)))
        for dy in (0.36, 0.46):
            p.drawLine(QPointF(x - s * 0.32, y + s * dy), QPointF(x + s * 0.32, y + s * dy))
    p.restore()


# ═══════════════════════════ Volume + music level ═════════════════════════════
class AudioWatcher:
    """Master volume / mute and the live output level (for the beat glow). Windows only."""

    def __init__(self):
        self.ok = False
        self._vol = self._meter = None
        self._at = 0.0
        if IS_WINDOWS:
            self._acquire()

    def _acquire(self):
        self._at = time.time()
        try:
            import comtypes
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume, IAudioMeterInformation
            dev = AudioUtilities.GetSpeakers()
            raw = getattr(dev, "_dev", dev)
            self._vol = raw.Activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None) \
                .QueryInterface(IAudioEndpointVolume)
            self._meter = raw.Activate(IAudioMeterInformation._iid_, comtypes.CLSCTX_ALL, None) \
                .QueryInterface(IAudioMeterInformation)
            self.ok = True
        except Exception:
            self.ok = False
            self._vol = self._meter = None

    def _maybe_refresh(self):
        if time.time() - self._at > 8:      # follow headphones / speaker changes
            self._acquire()

    def volume(self):
        if not IS_WINDOWS:
            return None
        self._maybe_refresh()
        try:
            return round(self._vol.GetMasterVolumeLevelScalar() * 100), bool(self._vol.GetMute())
        except Exception:
            self.ok = False
            return None

    def step(self, pct):
        """Turn the master volume up/down by pct points (Ctrl + scroll on the island). Returns (vol, muted)."""
        if not IS_WINDOWS:
            return None
        self._maybe_refresh()
        try:
            cur = self._vol.GetMasterVolumeLevelScalar() * 100
            new = max(0.0, min(100.0, round(cur + pct)))
            if pct > 0 and self._vol.GetMute():
                self._vol.SetMute(0, None)
            self._vol.SetMasterVolumeLevelScalar(new / 100.0, None)
            return int(new), bool(self._vol.GetMute())
        except Exception:
            try:                                   # fall back to the keyboard volume keys (2% each)
                import ctypes
                vk = 0xAF if pct > 0 else 0xAE
                for _ in range(max(1, abs(int(pct)) // 2)):
                    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
                    ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
            except Exception:
                return None
            return self.volume()

    def level(self):
        try:
            return float(self._meter.GetPeakValue()) if self._meter else None
        except Exception:
            return None


class BrightnessWatcher(QObject):
    """Screen brightness (laptop screens). Emits when it changes."""
    changed = Signal(int)

    def start(self):
        if IS_WINDOWS:
            threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            pass
        try:
            import screen_brightness_control as sbc
        except Exception:
            return
        last, fails = None, 0
        while fails < 5:
            try:
                v = sbc.get_brightness(display=0)
                v = int(v[0] if isinstance(v, list) else v)
                if last is not None and v != last:
                    self.changed.emit(v)
                last, fails = v, 0
            except Exception:
                fails += 1
                time.sleep(5)
            time.sleep(0.4)


# ═════════════════════════════════ Downloads ══════════════════════════════════
TEMP_EXT = (".crdownload", ".part", ".partial", ".download", ".opdownload")


class DownloadWatcher:
    """Spots browser downloads (Chrome, Edge, Firefox, Opera) in your download folders."""

    def __init__(self, folders):
        self.folders = [f for f in folders if f and os.path.isdir(f)]
        self.active = {}        # temp path -> (display name, size)

    def check(self):
        """Returns (active list [(name, bytes)], finished list [final path])."""
        seen, finished = {}, []
        for folder in self.folders:
            try:
                for e in os.scandir(folder):
                    low = e.name.lower()
                    if low.endswith(TEMP_EXT):
                        try:
                            size = e.stat().st_size
                        except OSError:
                            size = 0
                        name = e.name[: e.name.rfind(".")]
                        seen[e.path] = (name, size)
            except OSError:
                continue
        for path, (name, size) in self.active.items():
            if path not in seen:
                final = path[: path.rfind(".")]
                if os.path.exists(final) and not os.path.basename(final).lower().startswith("unconfirmed"):
                    finished.append(final)
                else:   # Chrome renames "Unconfirmed 123.crdownload" -> real name; find the newest file
                    try:
                        folder = os.path.dirname(path)
                        newest = max((e for e in os.scandir(folder) if e.is_file()
                                      and not e.name.lower().endswith(TEMP_EXT)),
                                     key=lambda e: e.stat().st_mtime, default=None)
                        if newest and time.time() - newest.stat().st_mtime < 10:
                            finished.append(newest.path)
                    except OSError:
                        pass
        self.active = seen
        return list(seen.values()), finished


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024.0


# ═════════════════════════════════ Calendar ═══════════════════════════════════
def calendar_error_text(e):
    t = str(e)
    if isinstance(e, ImportError) or "No module" in t:
        return "Calendar support is missing - run build_exe.bat again"
    if "NOT_ICS" in t:
        return "That isn't the iCal (.ics) link - copy the Secret address in iCal format"
    if "HTTP Error 404" in t or "HTTP Error 403" in t or "HTTP Error 401" in t:
        return "Google refused the link - copy the Secret address again"
    if "urlopen error" in t or "timed out" in t.lower():
        return "Couldn't reach the calendar - check your internet"
    return t[:80]


HORIZON_DAYS = 14


def _link_name(url):
    """'.../ical/you%40gmail.com/private-.../basic.ics' -> 'you@gmail.com'."""
    m = re.search(r"/ical/([^/]+)/", url or "")
    if m:
        from urllib.parse import unquote
        n = unquote(m.group(1))
        return "Holidays" if "holiday" in n else (n if len(n) < 40 else n[:18] + "…")
    return "Calendar link"


class CalendarWatcher(QObject):
    """Reads a calendar's private iCal (.ics) link and finds the next meetings."""
    events = Signal(object)
    status = Signal(bool, str)      # ok?, message (sent after the first try)

    def __init__(self, url, log=lambda m: None):
        super().__init__()
        self.url, self._log = url, log
        self._stop = False
        self._wake = threading.Event()
        self.info = {"at": None, "links": []}     # what the last check found, per link

    def start(self):
        if self.url:
            threading.Thread(target=self._loop, daemon=True).start()

    def stop(self):
        self._stop = True
        self._wake.set()

    def refresh(self):
        """Check again now instead of waiting for the next 10-minute check."""
        self._wake.set()

    def _loop(self):
        while not self._stop:
            try:
                evs = self._fetch()
                self.events.emit(evs)
                n = len(evs)
                self.status.emit(True, f"{n} event{'s' if n != 1 else ''} in the next {HORIZON_DAYS} days")
            except Exception as e:
                self._log(f"calendar: {e!r}")
                self.status.emit(False, calendar_error_text(e))
            self._wake.wait(600)
            self._wake.clear()

    def _fetch(self):
        """All events (timed and all-day) that haven't ended yet and start within a week,
        merged from every link (one per line / separated by spaces or commas)."""
        urls = [u for u in re.split(r"[\s,]+", self.url.strip()) if u]
        out, errors, links = [], [], []
        for u in urls:
            try:
                got, name = self._fetch_one(u)
                out += got
                links.append({"name": name, "count": len(got), "error": None})
            except Exception as e:
                errors.append(e)
                links.append({"name": _link_name(u), "count": 0, "error": calendar_error_text(e)})
                self._log(f"calendar: {u[:60]}…: {e!r}")
        self.info = {"at": datetime.now(), "links": links}
        if errors and not out and len(errors) == len(urls):
            raise errors[0]
        seen, uniq = set(), []
        for e in sorted(out, key=lambda e: (e["start"], e["title"])):
            if e["uid"] not in seen:
                seen.add(e["uid"])
                uniq.append(e)
        return uniq

    def _fetch_one(self, url):
        import icalendar
        try:
            import recurring_ical_events
        except Exception:
            recurring_ical_events = None
        if url.startswith("webcal://"):
            url = "https://" + url[len("webcal://"):]
        req = urllib.request.Request(url, headers={"User-Agent": "DynamicIslandWindows/1.2"})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = r.read()
        if b"BEGIN:VCALENDAR" not in data[:2000]:
            raise ValueError("NOT_ICS")
        cal = icalendar.Calendar.from_ical(data)
        now = datetime.now()
        horizon = now + timedelta(days=HORIZON_DAYS)
        name = str(cal.get("X-WR-CALNAME", "") or "").strip() or _link_name(url)
        if recurring_ical_events:
            comps = recurring_ical_events.of(cal).between(now - timedelta(days=1), horizon)
        else:
            comps = list(cal.walk("VEVENT"))

        def local(v):
            if isinstance(v, datetime):
                return v.astimezone().replace(tzinfo=None) if v.tzinfo is not None else v
            return datetime(v.year, v.month, v.day)          # a date (all-day event)

        out = []
        for ev in comps:
            st = ev.get("DTSTART")
            if st is None:
                continue
            all_day = not isinstance(st.dt, datetime)
            start = local(st.dt)
            en = ev.get("DTEND")
            if en is not None:
                stop = local(en.dt)
            elif ev.get("DURATION") is not None:
                stop = start + ev.get("DURATION").dt
            else:
                stop = start + (timedelta(days=1) if all_day else timedelta(hours=1))
            if stop <= now or start > horizon:
                continue
            out.append({"start": start, "end": stop, "all_day": all_day,
                        "title": str(ev.get("SUMMARY", "Event")).strip() or "Event",
                        "uid": str(ev.get("UID", "")) + start.isoformat(), "cal": name})
        return out, name


# ═════════════════════════════════ Timer ══════════════════════════════════════
_UNITS = {"s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1, "m": 60, "min": 60, "mins": 60,
          "minute": 60, "minutes": 60, "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600}


def parse_timer(q):
    """'timer 5m', '10 min timer', 'timer 1h 30m', 'timer 90' (minutes) -> seconds; 'stopwatch' -> 'stopwatch'."""
    q = q.strip().lower()
    if q in ("stopwatch", "start stopwatch", "sw"):
        return "stopwatch"
    if not re.search(r"\b(timer|countdown|remind)\b", q):
        return None
    body = re.sub(r"\b(timer|countdown|set|start|a|for|remind me in|remind)\b", " ", q)
    parts = re.findall(r"(\d+(?:\.\d+)?)\s*([a-z]*)", body)
    if not parts:
        return None
    total = 0.0
    for num, unit in parts:
        mult = _UNITS.get(unit, 60 if unit == "" else None)
        if mult is None:
            return None
        total += float(num) * mult
    return int(total) if 0 < total <= 24 * 3600 else None


def fmt_duration(sec):
    sec = max(0, int(round(sec)))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def nice_duration(sec):
    sec = int(sec)
    if sec % 3600 == 0:
        return f"{sec // 3600} hour" + ("s" if sec >= 7200 else "")
    if sec >= 60 and sec % 60 == 0:
        return f"{sec // 60} min"
    return fmt_duration(sec)


def play_alarm(times=3):
    if not IS_WINDOWS:
        return

    def run():
        try:
            import winsound
            for _ in range(times):
                winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS)
                time.sleep(0.6)
        except Exception:
            pass
    threading.Thread(target=run, daemon=True).start()


def send_paste():
    """Press Ctrl+V in whatever window has focus."""
    if not IS_WINDOWS:
        return
    import ctypes
    u = ctypes.windll.user32
    u.keybd_event(0x11, 0, 0, 0)
    u.keybd_event(0x56, 0, 0, 0)
    u.keybd_event(0x56, 0, 2, 0)
    u.keybd_event(0x11, 0, 2, 0)
