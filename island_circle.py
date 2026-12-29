"""Circle to Search: freeze the screen, circle (or drag a box around) anything, then ask Gemini
about it or look it up with Google Lens.

The overlay shows a still picture of the screen the cursor is on. Scribble around something
like on Android, or drag a rectangle: either way the selection is the box around what you drew.
"""
import base64
import os
import time

from PySide6.QtCore import Qt, QRectF, QPointF, QRect, Signal, QBuffer, QIODevice, QTimer
from PySide6.QtGui import (QGuiApplication, QPainter, QColor, QPen, QPainterPath, QImage, QFont,
                           QFontMetrics, QCursor, QLinearGradient, QBrush)
from PySide6.QtWidgets import QWidget

LENS_URL = "https://lens.google.com/v3/upload"
MAX_SIDE = 1600                      # big enough to read, small enough to send quickly
STROKE = [QColor("#4285F4"), QColor("#EA4335"), QColor("#FBBC05"), QColor("#34A853")]


def png_bytes(img):
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def shrink(img):
    if max(img.width(), img.height()) <= MAX_SIDE:
        return img
    return img.scaled(MAX_SIDE, MAX_SIDE, Qt.AspectRatioMode.KeepAspectRatio,
                      Qt.TransformationMode.SmoothTransformation)


def lens_page(png):
    """A tiny local page that hands the picture to Google Lens, like Chrome's 'Search with Google Lens'."""
    b64 = base64.b64encode(png).decode()
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Opening Google Lens…</title></head>
<body style="margin:0;height:100vh;display:grid;place-items:center;background:#111;color:#ccc;font:15px system-ui,sans-serif">
<form id="f" method="POST" enctype="multipart/form-data" action="{LENS_URL}?ep=ccm&amp;s=&amp;st={int(time.time() * 1000)}">
<input type="file" name="encoded_image" id="i" hidden></form>
<p id="m">Opening Google Lens…</p>
<script>
try {{
  const b = atob("{b64}"), u = new Uint8Array(b.length);
  for (let k = 0; k < b.length; k++) u[k] = b.charCodeAt(k);
  const dt = new DataTransfer();
  dt.items.add(new File([u], "circle.png", {{type: "image/png"}}));
  document.getElementById("i").files = dt.files;
  document.getElementById("f").submit();
}} catch (e) {{
  document.getElementById("m").textContent =
    "Couldn't open Google Lens here. Go to lens.google.com and press Ctrl+V - the picture is on your clipboard.";
}}
</script></body></html>"""


def open_in_lens(img, folder, open_url):
    """Write the hand-off page next to the island's data and open it in the default browser.
    The picture also goes on the clipboard, so it can be pasted into Lens if the page can't send it."""
    png = png_bytes(img)
    QGuiApplication.clipboard().setImage(img)
    path = os.path.join(folder, "lens.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(lens_page(png))
    open_url("file:///" + path.replace("\\", "/"))

    def tidy():                                     # it holds a piece of the screen: don't keep it
        try:
            os.remove(path)
        except OSError:
            pass
    QTimer.singleShot(60000, tidy)
    return path


class CircleOverlay(QWidget):
    """Full-screen still of one screen. Emits chosen(action, image) with action "gemini" or "lens"."""
    chosen = Signal(str, QImage)
    closed = Signal()

    def __init__(self, log=lambda m: None, font_fn=None, screen=None):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.log = log
        self.font_fn = font_fn or (lambda px, w=QFont.Weight.Normal: self._font(px, w))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.screen_ = screen or QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self.shot = self.screen_.grabWindow(0)
        self.setGeometry(self.screen_.geometry())
        self.path = None
        self.points = []
        self.sel = None                    # QRectF in widget coordinates
        self.buttons = {}
        self.hover = None
        self.t0 = time.monotonic()
        self._anim = QTimer(self)
        self._anim.timeout.connect(self.update)
        self._anim.start(33)

    @staticmethod
    def _font(px, weight=QFont.Weight.Normal):
        f = QFont("Segoe UI")
        f.setPixelSize(int(px))
        f.setWeight(weight)
        return f

    def start(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    # ── picture ──────────────────────────────────────────────────────────
    def crop(self):
        """The selected part of the still, at full screen resolution."""
        img = self.shot.toImage()
        sx = img.width() / max(1, self.width())
        sy = img.height() / max(1, self.height())
        r = self.sel
        rect = QRect(int(r.left() * sx), int(r.top() * sy), int(r.width() * sx), int(r.height() * sy))
        return shrink(img.copy(rect.intersected(img.rect())))

    # ── input ────────────────────────────────────────────────────────────
    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.close()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.sel:
            self._choose("gemini")

    def mousePressEvent(self, e):
        pos = e.position()
        if e.button() == Qt.MouseButton.RightButton:
            self.close()
            return
        for name, rect in self.buttons.items():
            if rect.contains(pos):
                self._choose(name)
                return
        self.sel, self.buttons = None, {}
        self.points = [pos]
        self.path = QPainterPath(pos)
        self.update()

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self.path is not None:
            self.points.append(pos)
            self.path.lineTo(pos)
        else:
            self.hover = next((n for n, r in self.buttons.items() if r.contains(pos)), None)
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.hover else Qt.CursorShape.CrossCursor)
        self.update()

    def mouseReleaseEvent(self, e):
        if self.path is None:
            return
        box = self.path.boundingRect()
        self.path = None
        if box.width() < 14 or box.height() < 14:      # a click or a tiny scribble: start over
            self.points = []
            self.update()
            return
        self.sel = box.adjusted(-8, -8, 8, 8).intersected(QRectF(self.rect()))
        self.update()

    def _choose(self, action):
        if not self.sel:
            return
        img = self.crop()
        self.log(f"circle: {action} ({img.width()}x{img.height()})")
        self.hide()
        self.chosen.emit(action, img)
        self.close()

    def closeEvent(self, e):
        self._anim.stop()
        self.closed.emit()
        super().closeEvent(e)

    # ── drawing ──────────────────────────────────────────────────────────
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        full = QRectF(self.rect())
        p.drawPixmap(self.rect(), self.shot)
        p.fillRect(full, QColor(0, 0, 0, 120))
        if self.sel:
            p.save()
            clip = QPainterPath()
            clip.addRoundedRect(self.sel, 14, 14)
            p.setClipPath(clip)
            p.drawPixmap(self.rect(), self.shot)
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 235), 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(self.sel, 14, 14)
            self._draw_actions(p)
        if self.path is not None and len(self.points) > 1:
            self._draw_stroke(p)
        if not self.sel and self.path is None:
            self._draw_hint(p, "Circle or drag over anything you want to search  ·  Esc to cancel")
        p.end()

    def _draw_stroke(self, p):
        b = self.path.boundingRect()
        shift = (time.monotonic() - self.t0) * 0.6
        g = QLinearGradient(b.topLeft(), b.bottomRight() + QPointF(1, 1))
        for i, c in enumerate(STROKE + STROKE[:1]):
            g.setColorAt(((i / 4) + shift) % 1.0 if i < 4 else 1.0, c)
        glow = QPen(QColor(255, 255, 255, 60), 14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin)
        p.setPen(glow)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(self.path)
        p.setPen(QPen(QBrush(g), 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(self.path)

    def _draw_hint(self, p, text):
        f = self.font_fn(15, QFont.Weight.DemiBold)
        w = QFontMetrics(f).horizontalAdvance(text) + 40
        box = QRectF((self.width() - w) / 2, 28, w, 40)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 20, 24, 230))
        p.drawRoundedRect(box, 20, 20)
        p.setPen(QColor(255, 255, 255))
        p.setFont(f)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_actions(self, p):
        f = self.font_fn(15, QFont.Weight.DemiBold)
        fm = QFontMetrics(f)
        items = [("gemini", "Ask Gemini"), ("lens", "Google Lens")]
        widths = [fm.horizontalAdvance(t) + 58 for _, t in items]
        total = sum(widths) + 10 * (len(items) - 1) + 12
        h = 48
        x = min(max(8, self.sel.center().x() - total / 2), self.width() - total - 8)
        y = self.sel.bottom() + 14
        if y + h > self.height() - 8:                  # no room below: put the bar above
            y = self.sel.top() - h - 14
        if y < 8:                                       # selection fills the screen: float inside
            y = self.sel.bottom() - h - 14
        bar = QRectF(x, y, total, h)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(22, 22, 26, 240))
        p.drawRoundedRect(bar, h / 2, h / 2)
        bx = bar.left() + 6
        self.buttons = {}
        for (name, label), w in zip(items, widths):
            r = QRectF(bx, bar.top() + 6, w, h - 12)
            self.buttons[name] = r
            p.setBrush(QColor(255, 255, 255, 46 if self.hover == name else 22))
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
            ic = QPointF(r.left() + 22, r.center().y())
            if name == "gemini":
                self._sparkle(p, ic, 9)
            else:
                self._lens(p, ic, 9)
            p.setPen(QColor(255, 255, 255))
            p.setFont(f)
            p.drawText(QRectF(r.left() + 38, r.top(), w - 44, r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
            p.setPen(Qt.PenStyle.NoPen)
            bx += w + 10

    @staticmethod
    def _sparkle(p, c, s):
        path = QPainterPath(QPointF(c.x(), c.y() - s))
        for dx, dy in ((0.22, -0.22), (1, 0), (0.22, 0.22), (0, 1), (-0.22, 0.22), (-1, 0), (-0.22, -0.22)):
            path.lineTo(c.x() + dx * s, c.y() + dy * s)
        path.closeSubpath()
        g = QLinearGradient(c + QPointF(-s, -s), c + QPointF(s, s))
        g.setColorAt(0, QColor("#4285F4"))
        g.setColorAt(1, QColor("#A142F4"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawPath(path)

    @staticmethod
    def _lens(p, c, s):
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i, col in enumerate(STROKE):
            p.setPen(QPen(col, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            p.drawArc(QRectF(c.x() - s * 0.8, c.y() - s * 0.8, s * 1.6, s * 1.6), (45 + i * 90) * 16, 90 * 16)
        p.setPen(QPen(QColor(255, 255, 255), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(c + QPointF(s * 0.6, s * 0.6), c + QPointF(s * 1.05, s * 1.05))
