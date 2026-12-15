"""
Earbuds / headphones: notice when they become the sound output and read their battery
(the same number Windows shows in Settings > Bluetooth & devices).
Mirror: the laptop camera as a mirror inside the island.
"""
import re
import sys
import time
import ctypes
import threading

from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtGui import QImage

IS_WINDOWS = sys.platform == "win32"
HEADPHONE_WORDS = re.compile(r"headphone|headset|hands-?free|earbud|buds|airpods|airdopes|pods|"
                             r"nirvana|rockerz|wh-|wf-|jbl|sony|boat|oneplus|realme|noise|bose|beats", re.I)


# ═══════════════════════════ battery from Windows' device list ═══════════════════════════
class _GUID(ctypes.Structure):
    _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16),
                ("d4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, s):
        h = s.strip("{}").replace("-", "")
        g = cls(int(h[0:8], 16), int(h[8:12], 16), int(h[12:16], 16))
        for i in range(8):
            g.d4[i] = int(h[16 + 2 * i:18 + 2 * i], 16)
        return g


class _DEVPROPKEY(ctypes.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_uint32)]


class _SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint32), ("ClassGuid", _GUID), ("DevInst", ctypes.c_uint32),
                ("Reserved", ctypes.c_void_p)]


_KEY_BATTERY = ("{104EA319-6EE2-4701-BD47-8DDBF425BBE5}", 2)   # Bluetooth battery level (0-100)
_KEY_FRIENDLY = ("{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 14)  # DEVPKEY_Device_FriendlyName
_KEY_NAME = ("{B725F130-47EF-101A-A5F1-02608C9EEBAC}", 10)      # DEVPKEY_NAME


def _key(k):
    return _DEVPROPKEY(_GUID.parse(k[0]), k[1])


def bluetooth_batteries():
    """{device name: battery %} for every device Windows knows a battery level for."""
    out = {}
    if not IS_WINDOWS:
        return out
    sa = ctypes.WinDLL("setupapi", use_last_error=True)
    sa.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    sa.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint32]
    sa.SetupDiEnumDeviceInfo.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_SP_DEVINFO_DATA)]
    sa.SetupDiGetDevicePropertyW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_SP_DEVINFO_DATA),
                                             ctypes.POINTER(_DEVPROPKEY), ctypes.POINTER(ctypes.c_uint32),
                                             ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32),
                                             ctypes.c_uint32]
    sa.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    h = sa.SetupDiGetClassDevsW(None, None, None, 0x2 | 0x4)       # present devices, all classes
    if not h or h == ctypes.c_void_p(-1).value:
        return out
    kb, kf, kn = _key(_KEY_BATTERY), _key(_KEY_FRIENDLY), _key(_KEY_NAME)

    def prop(info, key):
        ptype, need = ctypes.c_uint32(), ctypes.c_uint32()
        buf = ctypes.create_string_buffer(512)
        if not sa.SetupDiGetDevicePropertyW(h, ctypes.byref(info), ctypes.byref(key), ctypes.byref(ptype),
                                            buf, 512, ctypes.byref(need), 0):
            return None
        if ptype.value == 0x3:                     # DEVPROP_TYPE_BYTE
            return buf.raw[0]
        if ptype.value == 0x12:                    # DEVPROP_TYPE_STRING
            return ctypes.wstring_at(buf)
        return None
    try:
        i = 0
        while True:
            info = _SP_DEVINFO_DATA()
            info.cbSize = ctypes.sizeof(_SP_DEVINFO_DATA)
            if not sa.SetupDiEnumDeviceInfo(h, i, ctypes.byref(info)):
                break
            i += 1
            pct = prop(info, kb)
            if pct is None or not (0 <= pct <= 100):
                continue
            name = prop(info, kf) or prop(info, kn)
            if name:
                out[name] = max(pct, out.get(name, -1))
    finally:
        sa.SetupDiDestroyDeviceInfoList(h)
    return out


def _clean(name):
    """'Headphones (boAt Airdopes 141 Hands-Free AG Audio)' -> 'boAt Airdopes 141'."""
    m = re.search(r"\((.*)\)\s*$", name or "")
    n = m.group(1) if m else (name or "")
    n = re.sub(r"\s*(hands-?free( ag)?( audio)?|stereo|avrcp transport|a2dp|le audio)\s*$", "", n, flags=re.I)
    return n.strip()


def battery_for(endpoint_name, table=None):
    """Battery % of the Bluetooth device behind a sound output, or None."""
    table = bluetooth_batteries() if table is None else table
    want = _clean(endpoint_name).lower()
    if not want:
        return None
    best = None
    for name, pct in table.items():
        n = _clean(name).lower()
        if n and (n == want or n in want or want in n):
            best = pct if best is None else max(best, pct)
    return best


def default_output():
    """Friendly name of the current sound output ('Headphones (boAt Airdopes 141)'), or None."""
    try:
        from pycaw.pycaw import AudioUtilities
        dev = AudioUtilities.GetSpeakers()
        return AudioUtilities.CreateDevice(getattr(dev, "_dev", dev)).FriendlyName
    except Exception:
        return None


class EarbudsWatcher(QObject):
    """connected(name, battery or -1) when earbuds become the sound output,
    battery(name, %) when the level changes, gone(name) when they disconnect."""
    connected = Signal(str, int)
    battery = Signal(str, int)
    gone = Signal(str)

    def __init__(self, log=lambda m: None, outputs=default_output, batteries=bluetooth_batteries):
        super().__init__()
        self.log, self._outputs, self._batteries = log, outputs, batteries
        self.current = None           # (clean name, battery %)
        self._stop = False

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            pass
        last_out, last_batt_check = None, 0.0
        first = True
        while not self._stop:
            try:
                out = self._outputs()
                now = time.monotonic()
                if out != last_out:
                    last_out = out
                    pct = battery_for(out, self._batteries()) if out else None
                    last_batt_check = now
                    is_buds = out is not None and (pct is not None or HEADPHONE_WORDS.search(out))
                    if is_buds:
                        name = _clean(out) or out
                        self.current = (name, -1 if pct is None else pct)
                        self.log(f"earbuds: {name} connected, battery {pct}")
                        if not first:                       # not at startup: they were already in
                            self.connected.emit(name, self.current[1])
                    elif self.current:
                        self.log(f"earbuds: {self.current[0]} gone")
                        self.gone.emit(self.current[0])
                        self.current = None
                elif self.current and now - last_batt_check > 60:
                    last_batt_check = now
                    pct = battery_for(out, self._batteries())
                    if pct is not None and pct != self.current[1]:
                        self.current = (self.current[0], pct)
                        self.battery.emit(self.current[0], pct)
                first = False
            except Exception as e:
                self.log(f"earbuds: {e!r}")
            time.sleep(2)


# ═══════════════════════════════════════ cameras ══════════════════════════════════════
def camera_names():
    try:
        from PySide6.QtMultimedia import QMediaDevices
        return [d.description() for d in QMediaDevices.videoInputs()]
    except Exception:
        return []


AWAY_CAMS = re.compile(r"virtual|phone|mobile|android|iphone|galaxy|pixel|redmi|oneplus|xiaomi|vivo|oppo|realme|"
                       r"poco|motorola|samsung|droidcam|iriun|camo|epoccam|obs|snap ?camera|manycam|xsplit|"
                       r"nvidia broadcast|rear|back|link", re.I)
GOOD_CAMS = re.compile(r"integrated|built-?in|webcam|usb|uvc|hd (web)?cam|facetime|logitech|lifecam|"
                       r"c[0-9]{3,4}\b|brio|razer|elgato", re.I)


def pick_camera(name):
    """The camera you chose if it's plugged in; otherwise the best real camera - phone and virtual
    cameras (Phone Link, DroidCam, OBS...) only if there is nothing else."""
    from PySide6.QtMultimedia import QMediaDevices
    cams = list(QMediaDevices.videoInputs())
    want = (name or "").lower().strip()
    if want:
        for d in cams:
            have = d.description().lower()
            if have == want or have.startswith(want) or want.startswith(have):
                return d
    default = QMediaDevices.defaultVideoInput()
    if not cams:
        return default

    def score(d):
        n = d.description()
        return (10 if GOOD_CAMS.search(n) else 0) - (30 if AWAY_CAMS.search(n) else 0) + (1 if d == default else 0)
    return max(cams, key=score)


# ═══════════════════════════════════════ Mirror ═══════════════════════════════════════
class Mirror(QObject):
    """Laptop camera -> frames (QImage, already flipped like a mirror). Camera is on only while open."""
    frame = Signal(QImage)
    failed = Signal(str)

    def __init__(self, get_camera=lambda: ""):
        super().__init__()
        self.get_camera = get_camera
        self.cam = self.session = self.sink = None

    def is_on(self):
        return self.cam is not None

    def start(self):
        if self.cam:
            return
        try:
            from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QVideoSink
        except Exception:
            self.failed.emit("Camera support is missing")
            return
        dev = pick_camera(self.get_camera())
        if dev.isNull():
            self.failed.emit("No camera found")
            return
        self.cam = QCamera(dev)
        # a small format is plenty for the island and keeps it light
        fmts = [f for f in dev.videoFormats() if f.resolution().width() >= 480]
        if fmts:
            fmts.sort(key=lambda f: (abs(f.resolution().width() - 640), -f.maxFrameRate()))
            self.cam.setCameraFormat(fmts[0])
        self.sink = QVideoSink()
        self.sink.videoFrameChanged.connect(self._on_frame)
        self.session = QMediaCaptureSession()
        self.session.setCamera(self.cam)
        self.session.setVideoSink(self.sink)
        self.cam.errorOccurred.connect(lambda err, msg: self.failed.emit(
            "Camera is busy (used by another app?)" if "use" in (msg or "").lower() else (msg or "Camera error")))
        self.cam.start()

    def _on_frame(self, f):
        img = f.toImage()
        if not img.isNull():
            self.frame.emit(img.flipped(Qt.Orientation.Horizontal) if hasattr(img, "flipped")
                            else img.mirrored(True, False))

    def stop(self):
        if self.cam:
            try:
                self.cam.stop()
            except Exception:
                pass
        self.cam = self.session = self.sink = None
