"""Momo, the island's pet monkey.

Momo leans on the right end of the island in its own little see-through window that follows
the island around. It reacts to what the island knows (music, a running timer = focus mode,
night / you being away) and it gets hungry. You earn bananas by doing good things:

    finish a timer            +1 per 25 min (at least 10 min), stopping early earns nothing
    take your break           +1 if you step away 3+ min within 10 min of finishing one
    tick off a reminder       +1
    open the island each day  +1, and +1 more on every 3rd day of a streak
    listen together           +1 (twice a day at most)

Hunger drops slowly while the island runs (a full Momo lasts about a day) and pauses while
your PC is off. Momo never gets sick and never nags: it just looks droopy until you feed it.
"""
import json
import math
import os
import random
import sys
import time
from datetime import date, datetime, timedelta

from PySide6.QtCore import Qt, QTimer, QPointF, QRectF, QPoint, QRect, Signal
from PySide6.QtGui import (QPainter, QColor, QPen, QBrush, QPainterPath, QFont, QFontMetrics, QCursor)
from PySide6.QtWidgets import QWidget, QApplication

BROWN, DARK, LIGHT, PINK, INK = (QColor("#8a5a3b"), QColor("#5e3b25"), QColor("#efc9a0"),
                                 QColor("#f19a9a"), QColor("#2a1a12"))
ORANGE, YELLOW = QColor("#ff9f0a"), QColor("#ffd60a")
FULL_HOURS = 30.0                     # 100% -> 0% hunger over this much island time
HUNGRY_AT = 25.0
FEED_FILLS = 35.0


# ── state ────────────────────────────────────────────────────────────────────
class PetState:
    def __init__(self, path, log=lambda s: None):
        self.path = path
        self.log = log
        self.name = "Momo"
        self.hunger = 80.0            # 100 = full
        self.mood = 70.0
        self.bananas = 2              # a little welcome gift
        self.streak = 0
        self.last_day = ""
        self.earned_today = {}        # reason -> count, reset daily
        self.fed_total = 0
        self._last = time.time()
        self._load()
        self._last = time.time()      # hunger pauses while the island wasn't running

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            for k in ("name", "hunger", "mood", "bananas", "streak", "last_day", "earned_today", "fed_total"):
                if k in d:
                    setattr(self, k, d[k])
        except FileNotFoundError:
            pass
        except Exception as e:
            self.log(f"pet: couldn't read save ({e!r})")

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({k: getattr(self, k) for k in ("name", "hunger", "mood", "bananas", "streak",
                                                          "last_day", "earned_today", "fed_total")}, f)
            os.replace(tmp, self.path)
        except Exception as e:
            self.log(f"pet: couldn't save ({e!r})")

    def tick(self, now=None):
        """Let time pass (only while the island runs). Returns bananas earned from a new day."""
        now = now or time.time()
        dt = max(0.0, min(now - self._last, 600.0))      # a long gap (sleep/hibernate) doesn't count
        self._last = now
        self.hunger = max(0.0, self.hunger - dt * 100.0 / (FULL_HOURS * 3600))
        target = 35.0 if self.hunger < HUNGRY_AT else 60.0
        self.mood += (target - self.mood) * min(1.0, dt / 7200.0)
        today = date.fromtimestamp(now).isoformat()
        if today != self.last_day:
            yesterday = (date.fromtimestamp(now) - timedelta(days=1)).isoformat()
            self.streak = self.streak + 1 if self.last_day == yesterday else 1
            self.last_day = today
            self.earned_today = {}
            gift = 1 + (1 if self.streak % 3 == 0 else 0)
            self.bananas += gift
            self.save()
            return gift
        return 0

    def earn(self, reason, n=1, daily_cap=None):
        if n <= 0:
            return 0
        got = self.earned_today.get(reason, 0)
        if daily_cap is not None:
            n = max(0, min(n, daily_cap - got))
        if n <= 0:
            return 0
        self.earned_today[reason] = got + n
        self.bananas += n
        self.mood = min(100.0, self.mood + 4)
        self.log(f"pet: +{n} banana ({reason}), {self.bananas} saved")
        self.save()
        return n

    def feed(self):
        if self.bananas <= 0 or self.hunger >= 99.5:
            return False
        self.bananas -= 1
        self.hunger = min(100.0, self.hunger + FEED_FILLS)
        self.mood = min(100.0, self.mood + 10)
        self.fed_total += 1
        self.save()
        return True

    def pat(self):
        self.mood = min(100.0, self.mood + 8)

    @property
    def hungry(self):
        return self.hunger < HUNGRY_AT


def banana_count(n):
    return f"{n} banana" + ("" if n == 1 else "s")


# ── drawing (the concept's shapes, in a 120 x 150 box) ───────────────────────
def _arc(p, path_d):
    p.drawPath(path_d)


def _qpath(*cmds):
    path = QPainterPath()
    for c in cmds:
        op = c[0]
        if op == "M":
            path.moveTo(*c[1:])
        elif op == "L":
            path.lineTo(*c[1:])
        elif op == "Q":
            path.quadTo(*c[1:])
        elif op == "C":
            path.cubicTo(*c[1:])
    return path


def _stroke(p, color, width, path):
    p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


def _fill(p, color):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)


def draw_banana(p, x, y, rot=0.0, s=1.0):
    p.save()
    p.translate(x, y)
    p.rotate(rot)
    p.scale(s, s)
    body = _qpath(("M", 0, 0), ("C", 6, 12, 22, 15, 32, 5), ("C", 24, 9, 11, 7, 4, -3))
    body.closeSubpath()
    p.setPen(QPen(QColor("#c9a400"), 1))
    p.setBrush(YELLOW)
    p.drawPath(body)
    _stroke(p, QColor("#6b4b1d"), 2.4, _qpath(("M", 0, 0), ("L", -3, -3)))
    p.restore()


CAP, CAP_DARK = QColor("#e0564b"), QColor("#b8413a")
SCARF, CREAM = QColor("#2f9e8f"), QColor("#f4f1ea")
COAT, COAT_DARK = QColor("#d4913a"), QColor("#6b4a2b")


def cold_level(temp):
    """How bundled up Momo gets for an outside temperature in degrees C (None = unknown)."""
    if temp is None:
        return 0
    if temp <= 6:
        return 3
    if temp <= 12:
        return 2
    if temp <= 18:
        return 1
    return 0


def draw_monkey(p, rect, eyes="open", mouth="smile", tilt=0.0, hold="", wear="", prop="",
                pupil=(0.0, 0.0), tail=0.0, squash=1.0, cold=0):
    """Draw the monkey scaled into rect (keeps the 120x150 proportions).
    cold: 0 none, 1 woolly cap, 2 + scarf, 3 + coat (see cold_level)."""
    s = min(rect.width() / 120.0, rect.height() / 150.0)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.translate(rect.center().x() - 60 * s, rect.bottom() - 150 * s)
    p.scale(s, s)
    if squash != 1.0:                                   # a little breath / bounce
        p.translate(58, 150)
        p.scale(1.0 / squash ** 0.5, squash)
        p.translate(-58, -150)
    # tail (behind), swaying
    p.save()
    p.translate(80, 118)
    p.rotate(tail)
    p.translate(-80, -118)
    _stroke(p, BROWN, 5.5, _qpath(("M", 80, 118), ("C", 108, 124, 114, 92, 98, 84), ("C", 88, 79, 84, 92, 92, 95)))
    p.restore()
    # legs (dangling)
    _stroke(p, BROWN, 9, _qpath(("M", 50, 118), ("L", 47, 140)))
    _stroke(p, BROWN, 9, _qpath(("M", 66, 118), ("L", 69, 140)))
    _fill(p, LIGHT)
    p.drawEllipse(QPointF(46, 143), 6.5, 4)
    p.drawEllipse(QPointF(70, 143), 6.5, 4)
    # body + arms + head tilt together
    p.save()
    p.translate(58, 100)
    p.rotate(tilt)
    p.translate(-58, -100)
    _fill(p, BROWN)
    p.drawEllipse(QPointF(58, 84), 15, 10)            # neck: head and body always join
    if cold >= 3:                                       # warm coat
        _fill(p, COAT)
        p.drawEllipse(QPointF(58, 103), 24, 22)
        _stroke(p, COAT_DARK, 1.6, _qpath(("M", 58, 84), ("L", 58, 124)))
        _fill(p, COAT_DARK)
        for yy in (96, 105, 114):
            p.drawEllipse(QPointF(62.5, yy), 1.9, 1.9)
    else:
        p.drawEllipse(QPointF(58, 103), 24, 22)
        _fill(p, LIGHT)
        p.drawEllipse(QPointF(58, 108), 14, 13)
    if hold == "up":
        arms = ((("M", 38, 96), ("Q", 22, 86, 26, 70)), (("M", 78, 96), ("Q", 94, 86, 90, 70)))
    elif hold == "front":
        arms = ((("M", 38, 96), ("Q", 34, 106, 46, 108)), (("M", 78, 96), ("Q", 82, 106, 70, 108)))
    else:
        arms = ((("M", 38, 96), ("Q", 28, 108, 36, 118)), (("M", 78, 96), ("Q", 88, 108, 80, 118)))
    for a in arms:
        _stroke(p, COAT if cold >= 3 else BROWN, 8, _qpath(*a))
        if cold >= 3:                                   # paws peeking out of the sleeves
            _fill(p, BROWN)
            p.drawEllipse(QPointF(a[-1][-2], a[-1][-1]), 4.2, 4.2)
    if cold >= 2:                                       # scarf, with one end hanging
        p.save()
        p.translate(64, 86)
        p.rotate(-8)
        _fill(p, SCARF)
        p.drawRoundedRect(QRectF(-4, 0, 9, 22), 3, 3)
        _stroke(p, CREAM, 1.6, _qpath(("M", -3.5, 8), ("L", 4.5, 8)))
        _stroke(p, CREAM, 1.6, _qpath(("M", -3.5, 14), ("L", 4.5, 14)))
        for fx in (-2.5, 0.5, 3.5):
            _stroke(p, SCARF, 1.4, _qpath(("M", fx, 22), ("L", fx, 25.5)))
        p.restore()
        _fill(p, SCARF)
        p.drawRoundedRect(QRectF(39, 78, 38, 12), 6, 6)
        for sx in (47, 58, 69):
            _stroke(p, CREAM, 1.6, _qpath(("M", sx, 79), ("L", sx - 2, 89)))
    if prop == "book":
        _fill(p, QColor("#3b82c4"))
        p.drawRoundedRect(QRectF(38, 94, 40, 26), 3, 3)
        _fill(p, QColor("#f4f1ea"))
        p.drawRect(QRectF(41, 97, 16, 20))
        p.drawRect(QRectF(59, 97, 16, 20))
        p.setPen(QPen(QColor("#9aa3ad"), 1.2))
        for yy in (102, 106, 110):
            p.drawLine(QPointF(44, yy), QPointF(54, yy))
            p.drawLine(QPointF(62, yy), QPointF(72, yy))
    elif prop == "banana_eat":
        draw_banana(p, 34, 74, -60, 1.0)
    elif prop == "banana_up":
        draw_banana(p, 44, 12, -8, 1.0)
    # head
    p.save()
    p.translate(58, 60)
    p.rotate(tilt)
    p.translate(-58, -60)
    _fill(p, BROWN)
    p.drawEllipse(QPointF(25, 48), 13, 13)
    p.drawEllipse(QPointF(91, 48), 13, 13)
    _fill(p, LIGHT)
    p.drawEllipse(QPointF(25, 48), 7, 7)
    p.drawEllipse(QPointF(91, 48), 7, 7)
    _fill(p, BROWN)
    p.drawEllipse(QPointF(58, 48), 32, 32)
    tuft = _qpath(("M", 40, 28), ("Q", 46, 20, 52, 27), ("Q", 58, 18, 64, 27), ("Q", 70, 20, 76, 28))
    tuft.closeSubpath()
    _fill(p, DARK)
    p.drawPath(tuft)
    _fill(p, LIGHT)
    p.drawEllipse(QPointF(48, 46), 13, 13)
    p.drawEllipse(QPointF(68, 46), 13, 13)
    p.drawEllipse(QPointF(58, 61), 20, 15)
    c = QColor(PINK)
    c.setAlphaF(0.55)
    _fill(p, c)
    p.drawEllipse(QPointF(41, 60), 5, 3)
    p.drawEllipse(QPointF(75, 60), 5, 3)
    _fill(p, DARK)
    p.drawEllipse(QPointF(55, 57), 1.4, 1.4)
    p.drawEllipse(QPointF(61, 57), 1.4, 1.4)
    # eyes
    dx, dy = pupil
    if eyes == "open":
        _fill(p, INK)
        p.drawEllipse(QPointF(49 + dx, 46 + dy), 4.6, 4.6)
        p.drawEllipse(QPointF(67 + dx, 46 + dy), 4.6, 4.6)
        _fill(p, QColor(255, 255, 255))
        p.drawEllipse(QPointF(50.6 + dx, 44.4 + dy), 1.6, 1.6)
        p.drawEllipse(QPointF(68.6 + dx, 44.4 + dy), 1.6, 1.6)
    elif eyes == "droopy":
        _fill(p, INK)
        p.drawEllipse(QPointF(49 + dx, 48), 4.2, 4.2)
        p.drawEllipse(QPointF(67 + dx, 48), 4.2, 4.2)
        _fill(p, LIGHT)
        p.drawRect(QRectF(43, 40, 12, 7))
        p.drawRect(QRectF(61, 40, 12, 7))
        _stroke(p, INK, 1.6, _qpath(("M", 43, 47), ("L", 55, 46)))
        _stroke(p, INK, 1.6, _qpath(("M", 61, 46), ("L", 73, 47)))
    else:
        shapes = {"closed": ((44, 47, 49, 42, 54, 47), (62, 47, 67, 42, 72, 47)),
                  "happy": ((44, 48, 49, 41, 54, 48), (62, 48, 67, 41, 72, 48)),
                  "sleep": ((44, 46, 49, 50, 54, 46), (62, 46, 67, 50, 72, 46))}[eyes]
        for a, b, cx, cy, e1, e2 in shapes:
            _stroke(p, INK, 2.5, _qpath(("M", a, b), ("Q", cx, cy, e1, e2)))
    # mouth
    if mouth == "smile":
        _stroke(p, INK, 2.2, _qpath(("M", 51, 64), ("Q", 58, 70, 65, 64)))
    elif mouth == "frown":
        _stroke(p, INK, 2.2, _qpath(("M", 51, 67), ("Q", 58, 62, 65, 67)))
    elif mouth == "open":
        _fill(p, INK)
        p.drawEllipse(QPointF(58, 66), 5, 4)
        _fill(p, PINK)
        p.drawEllipse(QPointF(58, 67.5), 3, 1.6)
    elif mouth == "o":
        _fill(p, INK)
        p.drawEllipse(QPointF(58, 65), 2.6, 2.2)
    elif mouth == "chew":
        _stroke(p, INK, 2.2, _qpath(("M", 52, 64), ("Q", 55, 67, 58, 64), ("Q", 61, 67, 64, 64)))
    # things it wears move with the head
    if cold >= 1:                                       # woolly cap with a pom-pom
        cap = _qpath(("M", 27, 33), ("C", 26, 2, 90, 2, 89, 33))
        cap.closeSubpath()
        _fill(p, CAP)
        p.drawPath(cap)
        _stroke(p, CAP_DARK, 1.4, _qpath(("M", 46, 12), ("Q", 44, 20, 44, 28)))
        _stroke(p, CAP_DARK, 1.4, _qpath(("M", 70, 12), ("Q", 72, 20, 72, 28)))
        _fill(p, CAP_DARK)
        p.drawRoundedRect(QRectF(24, 26, 68, 10), 5, 5)
        _fill(p, CREAM)
        p.drawEllipse(QPointF(58, 6), 6, 6)
    if wear == "headphones":
        _stroke(p, QColor("#48484c"), 8, _qpath(("M", 25, 38), ("C", 23, 0, 93, 0, 91, 38)))
        _stroke(p, QColor("#6a6a70"), 2.4, _qpath(("M", 29, 28), ("C", 31, 6, 85, 6, 87, 28)))
        for x0 in (10, 76):
            _fill(p, QColor("#2c2c2e"))
            p.drawRoundedRect(QRectF(x0, 30, 30, 36), 13, 13)
            _fill(p, ORANGE)
            p.drawRoundedRect(QRectF(x0 + 3.5, 33.5, 23, 29), 10, 10)
        hl = QColor("#ffd27a")
        hl.setAlphaF(0.7)
        _stroke(p, hl, 2, _qpath(("M", 18, 40), ("L", 18, 56)))
        _stroke(p, hl, 2, _qpath(("M", 98, 40), ("L", 98, 56)))
    elif wear == "glasses":
        p.setPen(QPen(INK, 2.4))
        p.setBrush(QColor(255, 255, 255, 56))
        p.drawEllipse(QPointF(49, 46), 8.5, 8.5)
        p.drawEllipse(QPointF(67, 46), 8.5, 8.5)
        p.drawLine(QPointF(57.5, 46), QPointF(58.5, 46))
        p.setPen(QPen(INK, 2))
        p.drawLine(QPointF(40.5, 45), QPointF(33, 42))
        p.drawLine(QPointF(75.5, 45), QPointF(83, 42))
    p.restore()   # head
    p.restore()   # body
    p.restore()


def draw_bowl(p, x, y, s=1.0):
    p.save()
    p.translate(x, y)
    p.scale(s, s)
    bowl = _qpath(("M", -4, 0), ("L", 40, 0), ("Q", 38, 16, 18, 16), ("Q", -2, 16, -4, 0))
    bowl.closeSubpath()
    _fill(p, QColor("#c7ccd6"))
    p.drawPath(bowl)
    _fill(p, QColor("#8e8e93"))
    p.drawEllipse(QPointF(18, 0), 22, 4)
    p.restore()


def _px_font(px, weight=QFont.Weight.Normal):
    f = QFont("Segoe UI")
    f.setPixelSize(max(1, int(round(px))))
    f.setWeight(weight)
    return f


# ── the little window that follows the island ────────────────────────────────
PET_W, PET_H = 38, 48                 # the monkey itself (logical px)
WIN_W, WIN_H = 74, 66                 # room for notes, z's, hearts, the bowl


class PetWindow(QWidget):
    """Draws Momo next to the island and handles pats, double-clicks and the hover card."""
    def __init__(self, state, get_ctx, get_anchor, log=lambda s: None, font_fn=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setFixedSize(WIN_W, WIN_H)
        self.state = state
        self.get_ctx = get_ctx
        self.get_anchor = get_anchor
        self.log = log
        self.font_fn = font_fn or _px_font
        self.t0 = time.monotonic()
        self.anim = None                  # (kind, until, extra)
        self.blink_at = time.monotonic() + 3
        self.last_input = time.monotonic()
        self._last_cursor = QCursor.pos()
        self.card = PetCard(self)
        self._hover_timer = QTimer(self, singleShot=True, interval=450, timeout=self._maybe_show_card)
        self._hide_card_timer = QTimer(self, singleShot=True, interval=500, timeout=self._maybe_hide_card)
        self.timer = QTimer(self, timeout=self._frame)
        self.timer.start(40)
        self.save_timer = QTimer(self, timeout=self.state.save)
        self.save_timer.start(5 * 60 * 1000)
        self.ctx = {}
        self.break_until = 0

    # what Momo is doing right now
    def mood(self):
        now = time.monotonic()
        if self.anim and now < self.anim[1]:
            return self.anim[0]
        c = self.ctx
        if c.get("away") or c.get("night_idle"):
            return "sleep"
        if c.get("focus"):
            return "focus"
        if c.get("playing"):
            return "music"
        if self.state.hungry:
            return "hungry"
        return "idle"

    def play(self, kind, secs, extra=None):
        self.anim = (kind, time.monotonic() + secs, extra)
        self.update()

    def celebrate(self, n):
        if n > 0:
            self.play("cheer", 3.2, n)

    def _idle_seconds(self):
        if sys.platform == "win32":
            try:
                import ctypes

                class LII(ctypes.Structure):
                    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
                lii = LII()
                lii.cbSize = ctypes.sizeof(LII)
                if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
                    return (ctypes.windll.kernel32.GetTickCount() - lii.dwTime) / 1000.0
            except Exception:
                pass
        pos = QCursor.pos()
        if pos != self._last_cursor:
            self._last_cursor = pos
            self.last_input = time.monotonic()
        return time.monotonic() - self.last_input

    def idle_seconds(self):
        return self._idle_seconds()

    def _frame(self):
        try:
            self.ctx = self.get_ctx() or {}
        except Exception as e:
            self.ctx = {}
            self.log(f"pet: context failed ({e!r})")
        gift = self.state.tick()
        if gift:
            self.celebrate(gift)
        if self.break_until and time.time() < self.break_until and self.idle_seconds() >= 180:
            self.break_until = 0                       # you stepped away after a timer: well done
            got = self.state.earn("break", 1, daily_cap=8)
            if got:
                self.celebrate(got)
        elif self.break_until and time.time() >= self.break_until:
            self.break_until = 0
        if not self.ctx.get("visible", True):
            if self.isVisible():
                self.hide()
                self.card.hide()
            return
        a = self.get_anchor()
        if a is None:
            return
        x = a.right() + 1                         # just past the pill's rounded end
        y = a.top() + 1
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)
        if not self.isVisible():
            self.show()
            self.raise_()
        if self.card.isVisible():
            self.card.place()
            self.card.update()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        t = time.monotonic() - self.t0
        mood = self.mood()
        c = self.ctx
        body = QRectF(2, 1, PET_W, PET_H)
        eyes, mouth, tilt, hold, wear, prop, squash = "open", "smile", 0.0, "", "", "", 1.0
        tail = math.sin(t * 1.6) * 7
        pupil = self._pupil()
        now = time.monotonic()
        if now > self.blink_at:
            if now > self.blink_at + 0.13:
                self.blink_at = now + random.uniform(2.5, 6.0)
            else:
                eyes = "closed"
        if mood == "music":
            beat = float(c.get("beat", 0.0))
            amp = 5 + 9 * min(1.0, float(c.get("level", 0.3)) * 1.5)
            tilt = math.sin(t * 2 * math.pi * 1.05) * amp
            squash = 1.0 - 0.05 * beat
            eyes, wear, tail = "closed", "headphones", math.sin(t * 6.6) * 12
        elif mood == "focus":
            eyes, mouth, hold, wear, prop = ("open" if eyes == "open" else "closed"), "o", "front", "glasses", "book"
            pupil = (math.sin(t * 0.7) * 1.2, 1.0)                  # reading
            tail = math.sin(t * 0.8) * 3
        elif mood == "hungry":
            eyes, mouth, tilt = "droopy", "frown", 4 + math.sin(t * 0.9) * 1.5
            tail = math.sin(t * 0.8) * 3
        elif mood == "sleep":
            eyes, mouth, tilt = "sleep", "o", 12
            squash = 1.0 + 0.025 * math.sin(t * 1.6)
            tail = 2
        elif mood == "eat":
            eyes, mouth, hold, prop = "happy", ("chew" if int(t * 6) % 2 else "smile"), "front", "banana_eat"
        elif mood == "cheer":
            eyes, mouth, hold, prop = "happy", "open", "up", "banana_up"
            squash = 1.0 + 0.06 * abs(math.sin(t * 9))
        elif mood == "pat":
            eyes, mouth, tilt = "happy", "smile", math.sin(t * 10) * 4
        elif mood == "trick":
            k = 1.0 - max(0.0, self.anim[1] - now) / 1.0 if self.anim else 1.0
            tilt = 360 * k
            eyes, mouth = "happy", "open"
        draw_monkey(p, body, eyes=eyes, mouth=mouth, tilt=tilt, hold=hold, wear=wear, prop=prop,
                    pupil=pupil, tail=tail, squash=squash, cold=cold_level(c.get("temp")))
        # little things around it
        f = self.font_fn(12, QFont.Weight.Bold)
        if mood == "music":
            p.setFont(f)
            for i, (ox, oy) in enumerate(((44, 6), (54, 20), (46, 34))):
                ph = (t * 0.8 + i * 0.33) % 1.0
                col = QColor(255, 210, 122, int(255 * (1 - ph)))
                p.setPen(col)
                p.drawText(QPointF(ox + 4 * math.sin(ph * 6), oy - ph * 10 + 10), "\u266a")
        elif mood == "sleep":
            for i, (ox, oy, sz) in enumerate(((42, 14, 13), (50, 8, 11), (57, 3, 9))):
                ph = (t * 0.35 + i * 0.3) % 1.0
                p.setFont(self.font_fn(sz, QFont.Weight.Bold))
                p.setPen(QColor(185, 212, 255, int(230 * (1 - ph * 0.6))))
                p.drawText(QPointF(ox + ph * 3, oy + 8 - ph * 6), "z")
        elif mood == "hungry":
            draw_bowl(p, 40, 46, 0.45)
        elif mood in ("pat", "eat"):
            for i in range(2):
                ph = (t * 0.9 + i * 0.5) % 1.0
                self._heart(p, QPointF(46 + i * 9, 16 - ph * 12), 3.2, int(255 * (1 - ph)))
        elif mood == "cheer":
            n = self.anim[2] if self.anim else 1
            p.setFont(self.font_fn(13, QFont.Weight.Bold))
            p.setPen(YELLOW)
            p.drawText(QPointF(43, 16), f"+{n}")
        p.end()

    @staticmethod
    def _heart(p, c, r, alpha):
        path = QPainterPath()
        path.moveTo(c.x(), c.y() + r)
        path.cubicTo(c.x() - r * 2, c.y() - r * 0.2, c.x() - r * 0.9, c.y() - r * 1.8, c.x(), c.y() - r * 0.6)
        path.cubicTo(c.x() + r * 0.9, c.y() - r * 1.8, c.x() + r * 2, c.y() - r * 0.2, c.x(), c.y() + r)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 143, 163, alpha))
        p.drawPath(path)

    def _pupil(self):
        cur = QCursor.pos()
        me = self.mapToGlobal(QPoint(int(2 + PET_W / 2), int(1 + PET_H * 0.3)))
        dx, dy = cur.x() - me.x(), cur.y() - me.y()
        d = math.hypot(dx, dy) or 1.0
        k = min(1.0, d / 120.0) * 1.6
        return dx / d * k, dy / d * k

    # interaction
    def _on_monkey(self, pos):
        return QRectF(0, 0, PET_W + 6, PET_H + 4).contains(QPointF(pos))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            self.card.show_menu(e.globalPosition().toPoint())
            return
        if e.button() == Qt.MouseButton.LeftButton and self._on_monkey(e.position()):
            if self.mood() == "sleep":
                self.last_input = time.monotonic()
            self.state.pat()
            self.play("pat", 1.4)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._on_monkey(e.position()):
            self.play("trick", 1.0)

    def enterEvent(self, e):
        self._hide_card_timer.stop()
        self._hover_timer.start()

    def leaveEvent(self, e):
        self._hover_timer.stop()
        self._hide_card_timer.start()

    def _maybe_show_card(self):
        if self.underMouse():
            self.card.place()
            self.card.show()
            self.card.raise_()

    def _maybe_hide_card(self):
        if not self.underMouse() and not self.card.underMouse():
            self.card.hide()

    def feed(self):
        if self.state.feed():
            self.play("eat", 2.6)
            self.log(f"pet: fed, hunger {self.state.hunger:.0f}%, {self.state.bananas} left")
            return True
        return False


class PetCard(QWidget):
    """Hover card: name, hunger, mood, bananas, streak, Feed / Rename."""
    W, H = 260, 214

    def __init__(self, pet):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setFixedSize(self.W, self.H)
        self.pet = pet
        self.btns = {}
        self.hover = None

    def place(self):
        g = self.pet.geometry()
        scr = QApplication.screenAt(g.center()) or QApplication.primaryScreen()
        area = scr.availableGeometry()
        x = min(g.right() - self.W + 20, area.right() - self.W - 4)
        self.move(max(area.left() + 4, x), g.bottom() + 2)

    def leaveEvent(self, e):
        self.pet._hide_card_timer.start()

    def enterEvent(self, e):
        self.pet._hide_card_timer.stop()

    def paintEvent(self, _):
        st = self.pet.state
        f = self.pet.font_fn
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 245))
        p.drawRoundedRect(r, 20, 20)
        x, y, w = 16.0, 14.0, r.width() - 32
        p.setFont(f(15, QFont.Weight.Bold))
        p.setPen(QColor(255, 255, 255))
        p.drawText(QRectF(x, y, w, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, st.name)
        p.setFont(f(11))
        p.setPen(QColor(152, 152, 159))
        streak = f"{st.streak}-day streak" if st.streak > 1 else "Day 1"
        p.drawText(QRectF(x, y, w, 20), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, streak)
        y += 28
        for label, val, col in (("Hunger" if st.hunger >= 25 else "Hungry!", st.hunger, YELLOW),
                                ("Mood", st.mood, QColor("#ff8fa3"))):
            p.setFont(f(12))
            p.setPen(QColor(209, 209, 214))
            p.drawText(QRectF(x, y, w, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)
            p.setFont(f(12, QFont.Weight.DemiBold))
            p.setPen(QColor(255, 255, 255))
            p.drawText(QRectF(x, y, w, 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{val:.0f}%")
            y += 17
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(44, 44, 46))
            p.drawRoundedRect(QRectF(x, y, w, 5), 2.5, 2.5)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(x, y, w * max(0.0, min(1.0, val / 100)), 5), 2.5, 2.5)
            y += 14
        draw_banana(p, x + 2, y + 6, 0, 0.42)
        p.setFont(f(12.5))
        p.setPen(QColor(255, 255, 255))
        p.drawText(QRectF(x + 22, y, w - 22, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   banana_count(st.bananas) + " saved")
        y += 24
        self.btns = {}
        bx = x
        for key, label, bg, fg in (("feed", "Feed", YELLOW, QColor(28, 28, 30)),
                                   ("rename", "Rename", QColor(44, 44, 46), QColor(255, 255, 255))):
            fm = QFontMetrics(f(12.5, QFont.Weight.DemiBold))
            bw = fm.horizontalAdvance(label) + 28
            b = QRectF(bx, y, bw, 28)
            self.btns[key] = b
            dis = key == "feed" and (st.bananas <= 0 or st.hunger >= 99.5)
            c = QColor(bg)
            if dis:
                c.setAlpha(90)
            elif self.hover == key:
                c = c.lighter(115)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(b, 14, 14)
            p.setFont(f(12.5, QFont.Weight.DemiBold))
            p.setPen(fg if not dis else QColor(120, 120, 120))
            p.drawText(b, Qt.AlignmentFlag.AlignCenter, label)
            bx += bw + 8
        y += 36
        p.setFont(f(11))
        p.setPen(QColor(152, 152, 159))
        tip = ("No bananas yet: finish a timer, take your break or tick off a reminder." if st.bananas <= 0
               else "Earn bananas: finish a timer, take your break, tick off a reminder, come back daily.")
        p.drawText(QRectF(x, y, w, 34), int(Qt.TextFlag.TextWordWrap) | int(Qt.AlignmentFlag.AlignLeft), tip)
        p.end()

    def mouseMoveEvent(self, e):
        h = next((k for k, b in self.btns.items() if b.contains(e.position())), None)
        if h != self.hover:
            self.hover = h
            self.setCursor(Qt.CursorShape.PointingHandCursor if h else Qt.CursorShape.ArrowCursor)
            self.update()

    def mousePressEvent(self, e):
        for k, b in self.btns.items():
            if b.contains(e.position()):
                if k == "feed":
                    self.pet.feed()
                elif k == "rename":
                    self.rename()
                self.update()
                return

    def rename(self):
        from PySide6.QtWidgets import QInputDialog
        name, ok = QInputDialog.getText(None, "Rename your pet", "Name:", text=self.pet.state.name)
        if ok and name.strip():
            self.pet.state.name = name.strip()[:20]
            self.pet.state.save()
            self.update()

    def show_menu(self, pos):
        from PySide6.QtWidgets import QMenu
        st = self.pet.state
        m = QMenu()
        a = m.addAction(f"Feed {st.name}  ({banana_count(st.bananas)})", self.pet.feed)
        a.setEnabled(st.bananas > 0 and st.hunger < 99.5)
        m.addAction("Rename…", self.rename)
        m.exec(pos)
