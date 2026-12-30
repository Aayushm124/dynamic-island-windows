"""
"Video in island": when a YouTube video is playing and you switch to another tab or app,
the video continues inside the island; switch back and it hands the video back to the tab.
"""
import os
import re
import sys
import json
import threading
import urllib.parse
import urllib.request

from PySide6.QtCore import Qt, QObject, Signal, QUrl
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget, QVBoxLayout

IS_WINDOWS = sys.platform == "win32"
BROWSERS = ("chrome", "msedge", "brave", "opera", "vivaldi", "firefox", "arc", "yandex")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def prepare_webengine():
    """Call before QApplication: keep our player out of Windows' media controls, allow autoplay."""
    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    # software video decoding: some laptops' graphics drivers show other people's call video (and
    # sometimes YouTube) as black inside Qt's browser engine; the CPU handles call-sized video easily
    extra = ("--disable-features=HardwareMediaKeyHandling,MediaSessionService --autoplay-policy=no-user-gesture-required"
             " --disable-accelerated-video-decode"
             # memory: one page process for the call engine and the video player, no spare ones
             " --renderer-process-limit=1 --disable-extensions --disable-component-update")
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (flags + " " + extra).strip()
    try:
        from PySide6.QtCore import QCoreApplication
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    except Exception:
        pass


def webengine_available():
    """Is the browser engine installed? Checked without loading it (loading it costs ~30 MB)."""
    try:
        import importlib.util
        return importlib.util.find_spec("PySide6.QtWebEngineWidgets") is not None
    except Exception:
        return False


def is_browser(app_id):
    a = (app_id or "").lower()
    return any(b in a for b in BROWSERS)


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def loose(s):
    """Letters and digits only (any language), so emoji / punctuation differences don't matter."""
    return re.sub(r"[\W_]+", " ", (s or "").lower()).strip()


def title_in_window(title, window_title):
    t = loose(title)[:32].strip()
    return bool(t) and t in loose(window_title)


# ── foreground window (Windows) ────────────────────────────────────────────
def foreground_info():
    """(window title, hwnd, process id) of the window you're using."""
    if not IS_WINDOWS:
        return "", 0, 0
    import ctypes
    from ctypes import wintypes as wt
    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = wt.HWND
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return "", 0, 0
    buf = ctypes.create_unicode_buffer(512)
    u.GetWindowTextW(hwnd, buf, 512)
    pid = wt.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return buf.value, int(hwnd), pid.value


def bring_to_front(hwnd):
    if not IS_WINDOWS or not hwnd:
        return
    try:
        import ctypes
        u = ctypes.windll.user32
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, 9)        # SW_RESTORE
        u.SetForegroundWindow(hwnd)
    except Exception:
        pass


# ── find the YouTube video from its title + channel ────────────────────────
def _walk_results(node, out):
    """Collect (videoId, title, channel) from YouTube's page data, old and new layouts."""
    if isinstance(node, dict):
        vr = node.get("videoRenderer")
        if isinstance(vr, dict) and vr.get("videoId"):
            t = "".join(r.get("text", "") for r in (vr.get("title") or {}).get("runs", [])) \
                or (vr.get("title") or {}).get("simpleText", "")
            ch = "".join(r.get("text", "") for r in (vr.get("ownerText") or vr.get("longBylineText") or {}).get("runs", []))
            out.append((vr["videoId"], t, ch))
        lk = node.get("lockupViewModel")
        if isinstance(lk, dict) and lk.get("contentId") and lk.get("contentType", "").endswith("VIDEO"):
            meta = ((lk.get("metadata") or {}).get("lockupMetadataViewModel") or {})
            t = (meta.get("title") or {}).get("content", "")
            out.append((lk["contentId"], t, ""))
        for v in node.values():
            _walk_results(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk_results(v, out)


def youtube_find_video(title, channel=""):
    q = f"{title} {channel}".strip()
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(q) + "&hl=en"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
                                               "Cookie": "CONSENT=YES+1; SOCS=CAI"})
    with urllib.request.urlopen(req, timeout=10) as r:
        html = r.read().decode("utf-8", "ignore")
    found = []
    m = re.search(r"var ytInitialData\s*=\s*(\{.*?\});\s*</script>", html, flags=re.S) or \
        re.search(r'ytInitialData"\]\s*=\s*(\{.*?\});', html, flags=re.S)
    if m:
        try:
            _walk_results(json.loads(m.group(1)), found)
        except Exception:
            pass
    if not found:   # last resort: any video ids on the page
        found = [(v, "", "") for v in re.findall(r'"videoId":"([\w-]{11})"', html)]
    if not found:
        return None
    want, wch = norm(title), norm(channel)
    for vid, t, ch in found:
        if norm(t) == want and (not wch or not ch or wch in norm(ch) or norm(ch) in wch):
            return vid
    for vid, t, ch in found:
        if norm(t) == want:
            return vid
    for vid, t, ch in found:
        if want[:30] and want[:30] in norm(t):
            return vid
    return found[0][0]


class VideoFinder(QObject):
    found = Signal(str, str)       # title, video id ("" if not found)

    def __init__(self, log=lambda m: None):
        super().__init__()
        self.log = log

    def find(self, title, channel):
        def run():
            vid = ""
            try:
                vid = youtube_find_video(title, channel) or ""
                self.log(f"video: lookup '{title[:50]}' -> {vid or 'not found'}")
            except Exception as e:
                self.log(f"video: lookup failed: {e!r}")
                vid = ""
            self.found.emit(title, vid)
        threading.Thread(target=run, daemon=True).start()


# ── the little window that plays the video inside the island ───────────────
ORIGIN = "https://dynamicisland.app"      # the "website" our player says it's on (YouTube requires one)

PAGE = """<!doctype html><html><head>
<meta name="referrer" content="strict-origin-when-cross-origin">
<style>html,body{margin:0;background:#000;overflow:hidden;height:100%}
#p,iframe{position:absolute;inset:0;width:100%;height:100%;border:0;border-radius:12px;overflow:hidden}</style>
</head><body><div id="p"></div>
<script>
window.ytReady = false; window.ytErr = 0;
var tag = document.createElement('script');
tag.src = "https://www.youtube.com/iframe_api";
document.head.appendChild(tag);
function onYouTubeIframeAPIReady() {
  window.ytp = new YT.Player('p', {
    videoId: '__VID__', width: '100%', height: '100%',
    playerVars: {autoplay: 0, start: __START__, playsinline: 1, rel: 0, modestbranding: 1,
                 iv_load_policy: 3, fs: 0, origin: '__ORIGIN__'},
    events: {onReady: function () { window.ytReady = true; },
             onError: function (e) { window.ytErr = e.data || 1; },
             onStateChange: function (e) {
               if (e.data === 1 && window.wantUnmute) {
                 try { window.ytp.unMute(); window.ytp.setVolume(100); } catch (x) {}
                 window.wantUnmute = false;
               }
             }}
  });
}
</script></body></html>"""


def build_page(vid, start):
    """(html, base url) for the player page. Tests replace this."""
    html = PAGE.replace("__VID__", vid).replace("__START__", str(int(start))).replace("__ORIGIN__", ORIGIN)
    return html, QUrl(ORIGIN + "/")


JS = r"""
(function(cmd, t){
  var p = window.ytp;
  var ok = !!(p && window.ytReady && p.getCurrentTime);
  var v = document.querySelector('video');
  if (cmd === 'time') return ok ? p.getCurrentTime() : (v ? v.currentTime : -1);
  if (cmd === 'play') {
    if (window.ytErr) return 'error';
    if (ok) {
      var s0 = p.getPlayerState ? p.getPlayerState() : -1;
      try { if (t >= 0 && Math.abs(p.getCurrentTime() - t) > 1.5) p.seekTo(t, true); } catch (e) {}
      if (s0 === 1) {
        if (window.wantUnmute) { try { p.unMute(); p.setVolume(100); } catch (e) {} window.wantUnmute = false; }
        return 'playing';
      }
      // starting muted is always allowed; the sound comes on once it is playing
      try { p.mute(); } catch (e) {}
      window.wantUnmute = true;
      p.playVideo();
      return 'ok';
    }
    if (v) {
      if (t >= 0 && Math.abs(v.currentTime - t) > 1.5) v.currentTime = t;
      if (!v.paused) { v.muted = false; return 'playing'; }
      v.muted = true; window.wantUnmute = true;
      var pr = v.play(); if (pr && pr.then) pr.then(function () { v.muted = false; });
      return 'ok';
    }
    return 'wait';
  }
  if (cmd === 'pause') {
    if (ok && p.pauseVideo) { p.pauseVideo(); return 'ok'; }
    if (v) { v.pause(); return 'ok'; }
    return 'wait';
  }
  if (cmd === 'status') {
    var tt = ok ? p.getCurrentTime() : (v ? v.currentTime : -1);
    var st = ok && p.getPlayerState ? p.getPlayerState() : (v ? (v.paused ? 2 : 1) : -1);
    return JSON.stringify([tt, st === 1 || st === 3]);
  }
  if (cmd === 'error') return !!window.ytErr;
  return null;
})(%s, %s)
"""


def _make_interceptor():
    """Make sure every request to YouTube's player carries our 'website' as Referer."""
    from PySide6.QtWebEngineCore import QWebEngineUrlRequestInterceptor

    class Interceptor(QWebEngineUrlRequestInterceptor):
        def interceptRequest(self, info):
            host = info.requestUrl().host()
            if host.endswith("youtube.com") or host.endswith("youtube-nocookie.com"):
                info.setHttpHeader(b"Referer", (ORIGIN + "/").encode())
    return Interceptor()


class VideoWindow(QWidget):
    """Borderless always-on-top web view placed exactly inside the island."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWebEngineCore import QWebEngineSettings
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = QWebEngineView(self)
        lay.addWidget(self.view)
        st = self.view.settings()
        st.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        try:
            self._interceptor = _make_interceptor()
            self.view.page().profile().setUrlRequestInterceptor(self._interceptor)
        except Exception:
            self._interceptor = None
        self.view.page().setBackgroundColor(QColor(0, 0, 0))
        self.setStyleSheet("background:#000")
        self.vid = None

    def load(self, vid, start):
        html, base = build_page(vid, start)
        self.view.setHtml(html, base)
        self.vid = vid

    def js(self, cmd, t=0.0, cb=None):
        code = JS % (json.dumps(cmd), float(t))
        if cb is None:
            self.view.page().runJavaScript(code)
        else:
            self.view.page().runJavaScript(code, 0, cb)

    def stop(self):
        self.js("pause")
