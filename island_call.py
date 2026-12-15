"""
Video calls and quick messages between Dynamic Island users, with friend codes.

How it works: a small hidden web page (Qt WebEngine = Chromium) runs PeerJS. Each island signs in to
the free PeerJS server with its own friend code. Calls and messages then go straight from laptop to
laptop, encrypted by WebRTC; nothing goes through a server of ours. If two networks can't reach each
other directly, PeerJS's free relay (TURN) server carries the (still encrypted) call.
"""
import os
import sys
import json
import random

from PySide6.QtCore import QObject, Signal, Qt, QUrl
from PySide6.QtGui import QColor, QPainterPath, QRegion
from PySide6.QtWidgets import QWidget, QVBoxLayout

ID_PREFIX = "dynisland-v1-"
CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"      # no 0/O, 1/I/L - easy to read out
ORIGIN = QUrl("https://call.dynamicisland.invalid/")  # https = camera allowed; .invalid never resolves
SERVER = None                                        # None = PeerJS cloud; tests set {"host":..,"port":..}


def new_code():
    return "".join(random.choice(CODE_CHARS) for _ in range(6))


def pretty_code(code):
    code = norm_code(code)
    return f"{code[:3]}-{code[3:]}" if len(code) == 6 else code


def norm_code(text):
    return "".join(ch for ch in (text or "").upper() if ch in CODE_CHARS)


def looks_like_code(text):
    t = (text or "").strip().upper().replace("-", "").replace(" ", "")
    return len(t) == 6 and all(ch in CODE_CHARS for ch in t)


def _peerjs_source():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(base, "peerjs.min.js"), encoding="utf-8") as f:
        return f.read()


PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><link rel="icon" href="data:,"><style>
html,body{margin:0;height:100%;background:#0b0b0e;overflow:hidden;font-family:"Segoe UI",system-ui,sans-serif;color:#fff;user-select:none}
#remote{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;background:#0b0b0e}
#local{position:absolute;right:12px;top:12px;width:28%;aspect-ratio:16/9;object-fit:cover;border-radius:12px;
  transform:scaleX(-1);background:#222;box-shadow:0 4px 18px #0008;transition:all .35s ease;z-index:2}
body.alone #local{inset:0;width:100%;height:100%;border-radius:0;right:0;top:0}
#top{position:absolute;left:14px;top:12px;z-index:3;text-shadow:0 1px 6px #000a}
#name{font-size:16px;font-weight:600}#sub{font-size:12.5px;opacity:.8;margin-top:1px}
#bar{position:absolute;left:50%;bottom:14px;transform:translateX(-50%);display:flex;gap:12px;z-index:3;
  transition:opacity .3s}
body.idle #bar{opacity:0}
button{width:44px;height:44px;border-radius:50%;border:0;background:#ffffff2e;backdrop-filter:blur(8px);
  display:flex;align-items:center;justify-content:center;cursor:pointer;padding:0}
button:hover{background:#ffffff45}button.off{background:#fff}button.off svg{fill:#111}
button svg{width:22px;height:22px;fill:#fff}
#end{background:#ff3b30;width:52px}#end:hover{background:#ff5a50}
#note{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:14px;opacity:.85;z-index:1}
</style></head><body class="alone">
<video id="remote" autoplay playsinline></video><video id="local" autoplay playsinline muted></video>
<div id="note"></div>
<div id="top"><div id="name"></div><div id="sub"></div></div>
<div id="bar">
 <button id="mic" title="Mute"><svg viewBox="0 0 24 24"><path d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11z"/></svg></button>
 <button id="cam" title="Camera"><svg viewBox="0 0 24 24"><path d="M17 10.5V7a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-3.5l4 4v-11z"/></svg></button>
 <button id="switch" title="Switch camera" style="display:none"><svg viewBox="0 0 24 24"><path d="M20 5h-3.2L15 3H9L7.2 5H4a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2zm-8 12.5a5 5 0 0 1-4.8-3.6l1.9-.6A3 3 0 0 0 12 15.5a3 3 0 0 0 2.1-.9L13 13.5h4v4l-1.5-1.5a5 5 0 0 1-3.5 1.5zm4.8-5.4A3 3 0 0 0 12 9.5a3 3 0 0 0-2.1.9L11 11.5H7v-4l1.5 1.5A5 5 0 0 1 16.8 10z"/></svg></button>
 <button id="big" title="Bigger / smaller"><svg viewBox="0 0 24 24"><path d="M4 4h6v2H6v4H4zm10 0h6v6h-2V6h-4zM4 14h2v4h4v2H4zm14 4v-4h2v6h-6v-2z"/></svg></button>
 <button id="end" title="Hang up"><svg viewBox="0 0 24 24" style="transform:rotate(135deg)"><path d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.57a1 1 0 0 1-.25 1z"/></svg></button>
</div>
<script>%PEERJS%</script>
<script>
const PREFIX = %PREFIX%, SERVER = %SERVER%;
const DEFAULT_ICE = [{urls: "stun:stun.l.google.com:19302"},
  {urls: ["turn:eu-0.turn.peerjs.com:3478", "turn:us-0.turn.peerjs.com:3478"], username: "peerjs", credential: "peerjsp"}];
let EXTRA_ICE = [];
let pending = {};
let peer = null, me = "", myName = "", local = null, call = null, incoming = null, conns = {};
let callCode = "", t0 = 0, tick = null, ringTimer = null, idleTimer = null, retry = 0, wanted = false;
const $ = id => document.getElementById(id);
function emit(o){ console.log("ISLAND:" + JSON.stringify(o));
  if (o.t === "cam_note") { $("sub").textContent = o.msg; setTimeout(() => { if ($("sub").textContent === o.msg) $("sub").textContent = ""; }, 5000); } }
function code(id){ return (id || "").replace(PREFIX, ""); }
function iceConfig(){ return undefined; }

function start(c, name){
  me = c; myName = name; wanted = true;
  if (peer && !peer.destroyed) peer.destroy();
  const opts = Object.assign({debug: 1}, SERVER || {});
  if (EXTRA_ICE.length && !(SERVER && SERVER.config)) opts.config = {iceServers: DEFAULT_ICE.concat(EXTRA_ICE)};
  peer = new Peer(PREFIX + c, opts);
  peer.on("open", () => { retry = 0; emit({t: "online"}); });
  peer.on("call", c2 => {
    const from = code(c2.peer), meta = c2.metadata || {};
    if (call || incoming) {                       // already busy: tell them
      sendData(from, {t: "busy"}); setTimeout(() => c2.close(), 500); return;
    }
    incoming = c2;
    c2.on("close", () => { if (incoming === c2) { incoming = null; emit({t: "ring_cancel", from}); } });
    emit({t: "ring", from, name: meta.name || ""});
  });
  peer.on("connection", c2 => setupConn(c2));
  peer.on("disconnected", () => { emit({t: "offline"}); if (wanted) setTimeout(() => { if (peer && !peer.destroyed && peer.disconnected) peer.reconnect(); }, 3000); });
  peer.on("error", e => {
    const type = e.type || "error";
    if (type === "peer-unavailable") {
      const m = /dynisland-v1-([A-Z0-9]+)/.exec(String(e.message || e)); const who = m ? m[1] : "";
      if (callCode && (!who || who === callCode) && !(call && call.open)) { endCall("unavailable"); }
      if (who && pending[who]) { const f = pending[who]; delete pending[who]; f(); }
      return;

    }
    if (type === "unavailable-id") {            // our code is still taken by an old session - wait and retry
      if (retry++ < 12) setTimeout(() => start(me, myName), 5000); else emit({t: "error", type, msg: "code in use"});
      return;
    }
    if (type === "network" || type === "server-error" || type === "socket-error" || type === "socket-closed") {
      emit({t: "offline"});
      if (wanted) setTimeout(() => { if (peer && peer.disconnected && !peer.destroyed) peer.reconnect(); else if (!peer || peer.destroyed) start(me, myName); }, 5000);
      return;
    }
    emit({t: "error", type, msg: String(e.message || e)});
  });
}
function stop(){ wanted = false; hangup(true); if (peer) peer.destroy(); peer = null; }

// ── data (messages + call signals) ──
function setupConn(c2){
  const from = code(c2.peer);
  conns[from] = c2;
  c2.on("data", d => {
    if (!d || typeof d !== "object") return;
    if (d.t === "msg") emit({t: "msg", from, name: d.name || "", text: String(d.text || "").slice(0, 2000)});
    else if (d.t === "busy" && from === callCode) endCall("busy");
    else if (d.t === "decline" && from === callCode) endCall("declined");
    else if (d.t === "bye" && from === callCode) endCall("ended");
    else if (d.t === "cancel" && incoming && code(incoming.peer) === from) { incoming.close(); incoming = null; emit({t: "ring_cancel", from}); }
    else if (d.t === "answered" && from === callCode && !t0) {
      clearTimeout(ringTimer); $("sub").textContent = "Connecting…";
      ringTimer = setTimeout(() => { if (!t0) endCall("blocked"); }, 32000);
    }
    else if (d.t === "cam") { $("remote").style.opacity = d.on ? 1 : 0; note(d.on ? "" : "Camera off"); }
    else if (d.t === "file_chunk") {
      // file pieces go to Python as base64 (console lines carry text only)
      const u8 = d.data instanceof Uint8Array ? d.data : new Uint8Array(d.data || []);
      let bin = ""; for (let i = 0; i < u8.length; i += 0x8000) bin += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
      emit({t: "file_chunk", from, id: d.id, seq: d.seq, b64: btoa(bin)});
    }
    else if (typeof d.t === "string" && (d.t.startsWith("listen_") || d.t.startsWith("file_")))
      emit({t: "data", from, d});              // listen-together + file-transfer messages: Python handles them
  });
  c2.on("close", () => { if (conns[from] === c2) delete conns[from]; });
  c2.on("error", () => { if (conns[from] === c2) delete conns[from]; });
}
function sendData(to, obj, onFail, onSent){
  let c2 = conns[to];
  if (c2 && c2.open) { c2.send(obj); if (onSent) onSent(); return; }
  if (!peer || peer.disconnected) { if (onFail) onFail(); return; }
  c2 = peer.connect(PREFIX + to, {reliable: true, metadata: {name: myName}});
  setupConn(c2);
  let ok = false, done = false;
  const fail = () => { if (done || ok) return; done = true; delete pending[to];
    try { c2.close(); } catch (e) {} if (onFail) onFail(); };
  pending[to] = fail;
  c2.on("open", () => { ok = true; delete pending[to]; c2.send(obj); if (onSent) onSent(); });
  setTimeout(fail, 12000);
}
function sendObj(to, obj, tag){
  sendData(to, obj, () => emit({t: "data_failed", to, tag: tag || obj.t}), () => emit({t: "data_sent", to, tag: tag || obj.t}));
}
// one piece of a file; returns how much is still waiting to go out, so Python can pace itself
function sendChunk(to, id, seq, b64){
  const c2 = conns[to];
  if (!c2 || !c2.open) return -1;
  const bin = atob(b64), u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  c2.send({t: "file_chunk", id, seq, data: u8});
  return buffered(to);
}
function buffered(to){
  const c2 = conns[to];
  if (!c2 || !c2.open) return -1;
  const dc = c2.dataChannel || c2._dc;
  return (dc ? dc.bufferedAmount : 0) + ((c2.bufferSize || 0) * 16300);
}
function sendMsg(to, text, id){
  sendData(to, {t: "msg", text, name: myName}, () => emit({t: "msg_failed", to, id}), () => emit({t: "msg_sent", to, id}));
}

// ── calls ──
let prefCam = "";
const VIDEO = {width: {ideal: 960}, height: {ideal: 540}, frameRate: {ideal: 30}};
function camMatch(label){
  const want = (prefCam || "").toLowerCase().trim();
  const have = (label || "").toLowerCase().replace(/\s*\([0-9a-f]{4}:[0-9a-f]{4}\)\s*$/, "").trim();
  return !!(want && have && (have === want || have.startsWith(want) || want.startsWith(have) || have.includes(want)));
}
async function cameras(){
  try { return (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === "videoinput"); }
  catch (e) { return []; }
}
// Cameras that are really a phone or a virtual camera (Phone Link, DroidCam, OBS...) come last:
// opening them can wake your phone or hang, so they are only used if you pick them yourself.
const AWAY = /virtual|phone|mobile|android|iphone|galaxy|pixel|redmi|oneplus|xiaomi|vivo|oppo|realme|poco|motorola|samsung|droidcam|iriun|camo|epoccam|obs|snap ?camera|manycam|xsplit|nvidia broadcast|rear|back|link/i;
const GOOD = /integrated|built-?in|webcam|usb|uvc|hd (web)?cam|facetime|logitech|lifecam|c[0-9]{3,4}\b|brio|razer|elgato/i;
function camScore(label){
  if (camMatch(label)) return 100;
  return (GOOD.test(label) ? 10 : 0) - (AWAY.test(label) ? 30 : 0);
}
function timeout(p, ms){ return Promise.race([p, new Promise((_, no) => setTimeout(() => no(new Error("timeout")), ms))]); }
async function openCam(id){
  const v = id ? Object.assign({deviceId: {exact: id}}, VIDEO) : VIDEO;
  const s = await timeout(navigator.mediaDevices.getUserMedia({video: v}), 7000);
  return s.getVideoTracks()[0];
}
async function getMedia(){
  note("Starting camera…");
  let audio = null, video = null;
  try { audio = (await timeout(navigator.mediaDevices.getUserMedia({audio: {echoCancellation: true, noiseSuppression: true}}), 7000)).getAudioTracks()[0]; }
  catch (e) { emit({t: "cam_log", msg: "mic: " + (e.name || e)}); }
  let cams = await cameras();
  const named = cams.some(d => d.label);
  const tried = new Set();
  if (named) {                                       // we know the names: best camera first
    if (prefCam && !cams.some(d => camMatch(d.label)))
      emit({t: "cam_note", msg: "Your chosen camera isn't plugged in - using another one"});
    cams.sort((x, y) => camScore(y.label) - camScore(x.label));
    for (const d of cams) {
      if (AWAY.test(d.label) && !camMatch(d.label) && cams.some(o => !AWAY.test(o.label) && !tried.has(o.deviceId))) continue;
      tried.add(d.deviceId);
      try { video = await openCam(d.deviceId); emit({t: "cam_log", msg: "camera: " + d.label}); break; }
      catch (e) { emit({t: "cam_log", msg: "camera failed: " + d.label + " (" + (e.message || e.name) + ")"}); }
    }
  }
  if (!video) {                                      // first time (names hidden) or nothing worked: try Windows' default
    try {
      video = await openCam(null);
      // names are readable now - if the default is a phone/virtual camera and a better one exists, use that
      cams = await cameras();
      if (AWAY.test(video.label) && !camMatch(video.label)) {
        const better = cams.filter(d => !AWAY.test(d.label) && d.label !== video.label)
                           .sort((x, y) => camScore(y.label) - camScore(x.label))[0];
        if (better) { try { const v2 = await openCam(better.deviceId); video.stop(); video = v2; } catch (e) {} }
      } else if (prefCam && !camMatch(video.label)) {
        const want = cams.find(d => camMatch(d.label));
        if (want) { try { const v2 = await openCam(want.deviceId); video.stop(); video = v2; } catch (e) {} }
        else emit({t: "cam_note", msg: "Your chosen camera isn't plugged in - using the default"});
      }
    } catch (e) {
      emit({t: "cam_log", msg: "default camera failed (" + (e.message || e.name) + ")"});
      cams = await cameras();                        // permission is granted now, so names are readable
      for (const d of cams.filter(d => !AWAY.test(d.label)).sort((x, y) => camScore(y.label) - camScore(x.label))) {
        try { video = await openCam(d.deviceId); break; } catch (e2) {}
      }
    }
  }
  if (video && prefCam && !camMatch(video.label) && named && cams.some(d => camMatch(d.label)))
    emit({t: "cam_note", msg: "Couldn't open your chosen camera - using " + video.label});
  if (!audio && !video) { note(""); emit({t: "media_error", msg: "no camera or mic"}); return null; }
  const s = new MediaStream([audio, video].filter(Boolean));
  if (!video) note("No camera - voice only"); else note("");
  if (video) emit({t: "cam_log", msg: "using " + video.label});
  updateSwitch();
  return s;
}
async function updateSwitch(){ $("switch").style.display = (await cameras()).length > 1 ? "flex" : "none"; }
async function switchCam(){
  if (!local) return;
  const cams = await cameras(); if (cams.length < 2) return;
  const cur = local.getVideoTracks()[0];
  const curId = cur && cur.getSettings ? cur.getSettings().deviceId : "";
  const i = cams.findIndex(d => d.deviceId === curId);
  const next = cams[(i + 1) % cams.length];
  try {
    const v = await navigator.mediaDevices.getUserMedia({video: Object.assign({deviceId: {exact: next.deviceId}}, VIDEO)});
    const nt = v.getVideoTracks()[0];
    nt.enabled = cur ? cur.enabled : true;
    if (call && call.peerConnection) {
      const snd = call.peerConnection.getSenders().find(x => x.track && x.track.kind === "video");
      if (snd) await snd.replaceTrack(nt);
    }
    if (cur) { cur.stop(); local.removeTrack(cur); }
    local.addTrack(nt); $("local").srcObject = local;
    prefCam = next.label.replace(/\s*\([0-9a-f]{4}:[0-9a-f]{4}\)\s*$/, "");
    emit({t: "cam_switched", name: prefCam});
  } catch (e) { emit({t: "cam_note", msg: "Couldn't open " + next.label}); }
}
function showLocal(s){ local = s; $("local").srcObject = s; }
function ui(name, sub){ $("name").textContent = name; $("sub").textContent = sub || ""; }
function note(t){ $("note").textContent = t || ""; }
function wire(c2){
  call = c2; iceUp = false; gotStream = false; clearTimeout(blockTimer);
  c2.on("stream", s => {
    const v = $("remote");
    if (v.srcObject !== s) v.srcObject = s;
    v.muted = false;
    const p = v.play(); if (p && p.catch) p.catch(e => emit({t: "cam_log", msg: "remote video play: " + (e.name || e)}));
    document.body.classList.remove("alone"); note("");
    clearTimeout(ringTimer);
    gotStream = true;
    if (iceUp) live(c2);
    else {
      $("sub").textContent = "Connecting…";
      clearTimeout(blockTimer);          // whatever the network does, don't wait forever
      blockTimer = setTimeout(() => { if (call === c2 && !t0) endCall("blocked"); }, 25000);
    }
  });
  c2.on("close", () => { if (call === c2) endCall("ended"); });
  c2.on("error", e => { emit({t: "cam_log", msg: "call error: " + (e && (e.type || e.message) || e)}); if (call === c2) endCall("failed"); });
  c2.on("iceStateChanged", st => {
    emit({t: "ice", state: st});
    if (call !== c2) return;
    if (st === "connected" || st === "completed") {
      iceUp = true; clearTimeout(blockTimer);
      if (gotStream) live(c2);
      return;
    }
    if (st === "checking" && !t0) {
      $("sub").textContent = "Connecting…";
      clearTimeout(blockTimer);
      blockTimer = setTimeout(() => { if (call === c2 && !t0) endCall("blocked"); }, 25000);
    }
    if ((st === "disconnected" || st === "failed") && !t0) {
      clearTimeout(blockTimer);                      // never got through: give it a moment, then say why
      blockTimer = setTimeout(() => { if (call === c2 && !t0) endCall("blocked"); }, st === "failed" ? 0 : 6000);
    } else if (st === "failed") endCall("failed");
  });
}
let iceUp = false, gotStream = false, blockTimer = null;
function live(c2){
  if (t0) return;
  t0 = Date.now(); clearTimeout(ringTimer); clearTimeout(blockTimer);
  tick = setInterval(() => { const s2 = Math.floor((Date.now() - t0) / 1000);
    $("sub").textContent = Math.floor(s2 / 60) + ":" + String(s2 % 60).padStart(2, "0"); }, 500);
  emit({t: "connected"});
  startStats(c2);
}
async function placeCall(to, name){
  if (call || incoming) return;
  callCode = to; t0 = 0; ui(name, "Calling…"); note(""); document.body.classList.add("alone");
  const s = await getMedia(); if (!s) { endCall("media"); return; }
  showLocal(s);
  if (!peer || peer.disconnected) { endCall("offline_me"); return; }
  const c2 = peer.call(PREFIX + to, s, {metadata: {name: myName}});
  if (!c2) { endCall("unavailable"); return; }
  wire(c2);
  ringTimer = setTimeout(() => { if (!t0) { sendData(to, {t: "cancel"}); endCall("noanswer"); } }, 35000);
}
async function answer(name){
  if (!incoming) return;
  const c2 = incoming; incoming = null; callCode = code(c2.peer); t0 = 0;
  ui(name, "Connecting…"); document.body.classList.add("alone");
  const s = await getMedia(); if (!s) { c2.close(); endCall("media"); return; }
  showLocal(s); c2.answer(s); wire(c2);
  sendData(callCode, {t: "answered"});
  ringTimer = setTimeout(() => { if (!t0) endCall("blocked"); }, 32000);
}
function decline(){
  if (!incoming) return;
  const from = code(incoming.peer); sendData(from, {t: "decline"});
  const c2 = incoming; incoming = null; setTimeout(() => c2.close(), 400);
}
function hangup(quiet){
  if (incoming) { decline(); }
  if (callCode && call) sendData(callCode, {t: t0 ? "bye" : "cancel"});
  endCall(quiet ? "quiet" : "hangup");
}
// ── what's really happening on the line (logged, and used to help a struggling connection) ──
let statsTimer = null, lastIn = null, eased = false, warned = false, statN = 0;
function startStats(c2){
  clearInterval(statsTimer); lastIn = null; eased = false; warned = false; statN = 0;
  statsTimer = setInterval(async () => {
    if (call !== c2 || !c2.peerConnection) { clearInterval(statsTimer); return; }
    let r; try { r = await c2.peerConnection.getStats(); } catch (e) { return; }
    const byId = {}; r.forEach(x => byId[x.id] = x);
    let vin = null, vout = null, ain = null, pair = null;
    r.forEach(x => {
      if (x.type === "inbound-rtp" && x.kind === "video") vin = x;
      if (x.type === "inbound-rtp" && x.kind === "audio") ain = x;
      if (x.type === "outbound-rtp" && x.kind === "video") vout = x;
      if (x.type === "candidate-pair" && (x.nominated || x.selected) && x.state === "succeeded") pair = x;
    });
    const lc = pair && byId[pair.localCandidateId], rc = pair && byId[pair.remoteCandidateId];
    const relay = !!((lc && lc.candidateType === "relay") || (rc && rc.candidateType === "relay"));
    const now = Date.now();
    const kbps = (cur, prev) => prev && cur ? Math.round((cur.bytes - prev.bytes) * 8 / Math.max(1, cur.t - prev.t)) : 0;
    const cur = {bytes: (vin && vin.bytesReceived) || 0, t: now};
    const vinK = kbps(cur, lastIn); lastIn = cur;
    const st = {t: "stats", relay, route: lc ? lc.candidateType + "/" + (rc ? rc.candidateType : "?") : "?",
                video_in_kbps: vinK, frames_in: vin ? (vin.framesDecoded || 0) : 0,
                size_in: vin && vin.frameWidth ? vin.frameWidth + "x" + vin.frameHeight : "",
                codec: vin && vin.codecId && byId[vin.codecId] ? byId[vin.codecId].mimeType : "",
                video_out_kbps: vout ? Math.round((vout.bytesSent || 0) * 8 / Math.max(1, (now - t0))) : 0,
                limit: vout ? vout.qualityLimitationReason || "" : "",
                audio_in: ain ? (ain.bytesReceived || 0) : 0};
    statN++;
    if (statN <= 3 || statN % 5 === 0) emit(st);         // log: first few, then every 20 s
    // through the (slow) free relay, send a lighter picture so it can actually get through
    if (relay && !eased) { eased = true; ease(c2, 350000, 2); emit({t: "cam_log", msg: "relayed call: sending lighter video"}); }
    // still no picture after a while: say why, on screen
    if (statN >= 3 && st.frames_in === 0 && !warned) {
      warned = true;
      note(relay ? "Video can't get through this network's relay - add your own relay: right-click the island > Calls & messages > Call relay"
                 : "No video from them yet - their camera may be off or blocked");
      emit({t: "cam_log", msg: "no video frames: " + JSON.stringify(st)});
    }
    if (st.frames_in > 0 && warned) { warned = false; note(""); }
  }, 4000);
}
async function ease(c2, bps, scale){
  try {
    const snd = c2.peerConnection.getSenders().find(x => x.track && x.track.kind === "video");
    if (!snd) return;
    const p = snd.getParameters(); if (!p.encodings || !p.encodings.length) p.encodings = [{}];
    p.encodings[0].maxBitrate = bps; p.encodings[0].scaleResolutionDownBy = scale; p.encodings[0].maxFramerate = 20;
    await snd.setParameters(p);
  } catch (e) { emit({t: "cam_log", msg: "ease failed: " + (e.name || e)}); }
}
function endCall(why){
  clearInterval(statsTimer); clearTimeout(blockTimer);
  const had = !!(call || callCode);
  clearTimeout(ringTimer); clearInterval(tick);
  const secs = t0 ? Math.round((Date.now() - t0) / 1000) : 0;
  const c2 = call; call = null;
  if (c2) try { c2.close(); } catch (e) {}
  if (local) { local.getTracks().forEach(t => t.stop()); local = null; }
  $("local").srcObject = null; $("remote").srcObject = null; $("remote").style.opacity = 1;
  document.body.classList.add("alone"); note(""); setBtn("mic", false); setBtn("cam", false);
  const who = callCode; callCode = ""; t0 = 0;
  if (had && why !== "quiet") emit({t: "ended", why, secs, who});
}
function setBtn(id, off){ $(id).classList.toggle("off", off); }
$("mic").onclick = () => { if (!local) return; const tr = local.getAudioTracks()[0]; if (!tr) return;
  tr.enabled = !tr.enabled; setBtn("mic", !tr.enabled); };
$("cam").onclick = () => { if (!local) return; const tr = local.getVideoTracks()[0]; if (!tr) return;
  tr.enabled = !tr.enabled; setBtn("cam", !tr.enabled); if (callCode) sendData(callCode, {t: "cam", on: tr.enabled}); };
$("big").onclick = () => emit({t: "big"});
$("switch").onclick = () => switchCam();
$("end").onclick = () => hangup(false);
function wake(){ document.body.classList.remove("idle"); clearTimeout(idleTimer);
  idleTimer = setTimeout(() => { if (t0) document.body.classList.add("idle"); }, 3500); }
document.addEventListener("mousemove", wake); wake();
emit({t: "loaded"});
</script></body></html>"""


def build_page():
    return (PAGE.replace("%PEERJS%", _peerjs_source())
            .replace("%PREFIX%", json.dumps(ID_PREFIX))
            .replace("%SERVER%", json.dumps(SERVER)))


class _Page:
    """QWebEnginePage that passes 'ISLAND:{...}' console lines to Python and allows camera + mic."""

    @staticmethod
    def make(parent, on_event, log):
        from PySide6.QtWebEngineCore import QWebEnginePage

        class Page(QWebEnginePage):
            def javaScriptConsoleMessage(self, level, msg, line, src):
                if msg.startswith("ISLAND:"):
                    try:
                        on_event(json.loads(msg[7:]))
                    except Exception as e:
                        log(f"call: bad event {e!r}")
                elif level != QWebEnginePage.JavaScriptConsoleMessageLevel.InfoMessageLevel:
                    log(f"call js: {msg[:200]}")

        page = Page(parent)
        # Qt 6.8+: permissionRequested; older: featurePermissionRequested
        if hasattr(page, "permissionRequested"):
            page.permissionRequested.connect(lambda perm: perm.grant())
        if hasattr(page, "featurePermissionRequested"):
            def grant(url, feature):
                try:
                    page.setFeaturePermission(url, feature, QWebEnginePage.PermissionPolicy.PermissionGrantedByUser)
                except Exception:
                    pass
            page.featurePermissionRequested.connect(grant)
        return page


def pregrant(page, log=lambda m: None):
    """Allow camera + mic for the calls page up front (Qt 6.8+). Then the page can read the camera
    NAMES before opening any camera, so it never has to open Windows' default camera blindly -
    which on many laptops is the phone (Phone Link) and makes Windows try to connect to it."""
    try:
        from PySide6.QtWebEngineCore import QWebEnginePermission
        prof = page.profile()
        for t in (QWebEnginePermission.PermissionType.MediaVideoCapture,
                  QWebEnginePermission.PermissionType.MediaAudioCapture):
            prof.queryPermission(ORIGIN, t).grant()
        return True
    except Exception as e:
        log(f"call: can't pre-allow the camera on this Qt version ({e!r})")
        return False


class CallWindow(QWidget):
    """Borderless always-on-top web view placed inside the island during a call."""

    def __init__(self, on_event, log):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        from PySide6.QtWebEngineWidgets import QWebEngineView
        from PySide6.QtWebEngineCore import QWebEngineSettings
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = QWebEngineView(self)
        self.view.setPage(_Page.make(self.view, on_event, log))
        lay.addWidget(self.view)
        pregrant(self.view.page(), log)
        st = self.view.settings()
        st.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        st.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        self.view.page().setBackgroundColor(QColor(11, 11, 14))
        self.setStyleSheet("background:#0b0b0e")
        self.resize(480, 270)

    def resizeEvent(self, e):
        path = QPainterPath()
        path.addRoundedRect(0, 0, self.width(), self.height(), 16, 16)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))
        super().resizeEvent(e)


class Phone(QObject):
    """Python side of the calls page. event(dict) carries everything the page reports."""
    event = Signal(dict)

    def __init__(self, log=lambda m: None):
        super().__init__()
        self.log = log
        self.win = None
        self._loaded = False
        self._queue = []
        self.online = False

    def available(self):
        try:
            import PySide6.QtWebEngineWidgets  # noqa: F401
            _peerjs_source()
            return True
        except Exception as e:
            self.log(f"call: not available ({e!r})")
            return False

    def _on_event(self, ev):
        t = ev.get("t")
        if t == "loaded":
            self._loaded = True
            for code in self._queue:
                self.win.view.page().runJavaScript(code)
            self._queue = []
            return
        was = self.online
        if t == "online":
            self.online = True
        elif t == "offline":
            self.online = False
            if not was:
                self.event.emit(ev)
                return                      # still offline: don't fill the log while it retries
        if t == "cam_log":
            self.log(f"call: {ev.get('msg')}")
            return
        if t == "stats":
            self.log("call stats: " + " ".join(f"{k}={v}" for k, v in ev.items() if k != "t"))
            return
        if t == "file_chunk":
            self.event.emit(ev)
            return
        if t not in ("online",):
            self.log(f"call: {ev}" if t not in ("msg",) else f"call: message from {ev.get('from')}")
        self.event.emit(ev)

    def _js(self, code):
        if self._loaded:
            self.win.view.page().runJavaScript(code)
        else:
            self._queue.append(code)

    def start(self, my_code, my_name):
        if self.win is None:
            self.win = CallWindow(self._on_event, self.log)
            self.win.view.setHtml(build_page(), ORIGIN)
        self._js(f"start({json.dumps(my_code)}, {json.dumps(my_name)})")

    def stop(self):
        if self.win is not None:
            self._js("stop()")
        self.online = False

    def call(self, code, name):
        self._js(f"placeCall({json.dumps(code)}, {json.dumps(name)})")

    def answer(self, name):
        self._js(f"answer({json.dumps(name)})")

    def decline(self):
        self._js("decline()")

    def hangup(self):
        self._js("hangup(false)")

    def send_obj(self, code, obj, tag=""):
        """Send a small JSON message (listen together, file offers) to a friend's island."""
        self._js(f"sendObj({json.dumps(code)}, {json.dumps(obj)}, {json.dumps(tag)})")

    def send_chunk(self, code, fid, seq, data, cb):
        """Send one piece of a file; cb(bytes still queued, or -1 if the connection is gone)."""
        import base64
        b64 = base64.b64encode(data).decode("ascii")
        if self._loaded:
            self.win.view.page().runJavaScript(
                f"sendChunk({json.dumps(code)}, {json.dumps(fid)}, {int(seq)}, '{b64}')", 0, cb)
        else:
            cb(-1)

    def buffered(self, code, cb):
        if self._loaded:
            self.win.view.page().runJavaScript(f"buffered({json.dumps(code)})", 0, cb)
        else:
            cb(-1)

    def send(self, code, text, msg_id=0):
        self._js(f"sendMsg({json.dumps(code)}, {json.dumps(text)}, {int(msg_id)})")

    def set_relay(self, relay):
        """Extra relay (TURN) servers: a dict {"urls", "username", "credential"}, a list of them, or None.
        Applies on the next start()."""
        servers = relay if isinstance(relay, list) else ([relay] if relay else [])
        self._js(f"EXTRA_ICE = {json.dumps(servers)}")


    def set_camera(self, name):
        self._js(f"prefCam = {json.dumps(name or '')}")

    def set_name(self, name):
        self._js(f"myName = {json.dumps(name)}")


def fetch_relays(credentials_url, timeout=10):
    """Relay servers from a provider's credentials link (e.g. Metered Open Relay:
    https://<app>.metered.live/api/v1/turn/credentials?apiKey=...). Returns a list or []."""
    import urllib.request
    if not credentials_url or not credentials_url.startswith("https://"):
        return []
    req = urllib.request.Request(credentials_url, headers={"User-Agent": "DynamicIslandWindows"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    out = []
    for x in (data if isinstance(data, list) else data.get("iceServers", [])):
        if isinstance(x, dict) and x.get("urls"):
            out.append({k: x[k] for k in ("urls", "username", "credential") if k in x})
    return out


OPEN_RELAY_HOST = "staticauth.openrelay.metered.ca"
OPEN_RELAY_SECRET = "openrelayprojectsecret"      # public: Metered's Open Relay, no account needed


def open_relay(hours=24):
    """Metered's free Open Relay (no account) - time-limited credentials made from its public shared
    secret, the standard TURN REST way: username "<expiry>:<name>", password base64(HMAC-SHA1)."""
    import time
    import hmac
    import base64
    import hashlib
    user = f"{int(time.time()) + hours * 3600}:dynamicisland"
    cred = base64.b64encode(hmac.new(OPEN_RELAY_SECRET.encode(), user.encode(), hashlib.sha1).digest()).decode()
    h = OPEN_RELAY_HOST
    return {"urls": [f"turn:{h}:80", f"turn:{h}:80?transport=tcp", f"turn:{h}:443",
                     f"turns:{h}:443?transport=tcp"], "username": user, "credential": cred}
