"""
Gemini AI for the Dynamic Island: streaming answers, "this song" context, lyric translation.
Your API key stays on your PC (in %APPDATA%\\DynamicIsland\\island_settings.json).
"""
import re
import base64
import json
import time
import threading
import urllib.error
import urllib.request

from PySide6.QtCore import QObject, Signal

API = "https://generativelanguage.googleapis.com/v1beta/models/"
# tried in order; the next one is used if a model is busy, over its free limit, or not available
FAST = "gemini-3.5-flash-lite"       # quickest: answers start in about a second
SMART = "gemini-3.8-flash"           # cleverer, a little slower
# how long each model "thinks" before it starts writing (lower = faster first word)
THINKING = {FAST: "MINIMAL", SMART: "LOW"}
KEY_PAGE = "https://aistudio.google.com/apikey"

SYSTEM = """You are the AI built into "Dynamic Island", a small widget at the top of the user's Windows laptop.
Answer in the user's language and style (they may mix Hindi/Punjabi with English).
Be brief and useful: usually under 120 words, short paragraphs or bullet points, light markdown (**bold**, lists).
Give longer answers only when asked (for example a full translation).
Context about what is happening on the laptop is given below. Use it only when the question needs it:
"this song", "the lyrics", "this line" mean the song that is playing now; "this", "the text I copied" or
"what I copied" mean the clipboard text. If song lyrics are not provided, say you don't have the exact lyrics
and explain from what you know about the song instead of inventing lines."""


class GeminiError(Exception):
    pass


def friendly(e):
    t = str(e)
    if isinstance(e, urllib.error.HTTPError):
        code = e.code
        try:
            body = e.read().decode("utf-8", "ignore")
        except Exception:
            body = ""
        if code == 400 and ("API_KEY_INVALID" in body or "API key not valid" in body):
            return "That Gemini key isn't valid - copy it again from AI Studio"
        if code == 403:
            return "Gemini refused this key (check it, or Gemini may not be available on it)"
        if code == 429:
            return "Free Gemini limit reached for now - try again in a minute"
        if code >= 500:
            return "Gemini is busy - try again"
        return f"Gemini error {code}"
    if "urlopen error" in t or "timed out" in t.lower():
        return "Couldn't reach Gemini - check your internet"
    return t[:90]


def _post(model, key, body, stream, timeout=60):
    if model in THINKING and "generationConfig" in body:
        body = dict(body, generationConfig=dict(body["generationConfig"],
                                                thinkingConfig={"thinkingLevel": THINKING[model]}))
    url = API + model + (":streamGenerateContent?alt=sse" if stream else ":generateContent")
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "x-goog-api-key": key})
    return urllib.request.urlopen(req, timeout=timeout)


def _texts(obj):
    out = []
    for c in (obj.get("candidates") or [])[:1]:
        for part in ((c.get("content") or {}).get("parts") or []):
            if part.get("text") and not part.get("thought"):
                out.append(part["text"])
    return "".join(out)


def _with_fallback(key, body, stream, on_text=None, models=None):
    """Run the request on the first model that works. Returns the full text."""
    last = None
    for model in (models or [FAST, SMART]):
        try:
            with _post(model, key, body, stream) as r:
                if not stream:
                    return _texts(json.loads(r.read().decode("utf-8")))
                full = ""
                for raw in r:
                    line = raw.decode("utf-8", "ignore").strip()
                    if not line.startswith("data:"):
                        continue
                    try:
                        piece = _texts(json.loads(line[5:].strip()))
                    except Exception:
                        continue
                    if piece:
                        full += piece
                        if on_text:
                            on_text(full)
                return full
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 400 and model in THINKING:
                try:
                    msg = e.read().decode("utf-8", "ignore")
                except Exception:
                    msg = ""
                if "thinking" in msg.lower():           # model doesn't take this setting: drop it
                    THINKING.pop(model, None)
                    return _with_fallback(key, body, stream, on_text, models)
                e.read = lambda m=msg: m.encode()
            if e.code in (404, 429, 500, 503):      # try the next model
                continue
            raise
        except Exception as e:
            last = e
            raise
    raise last or GeminiError("No Gemini model available")


class Gemini(QObject):
    chunk = Signal(int, str)          # request id, text so far
    done = Signal(int, str)           # request id, full text
    failed = Signal(int, str)         # request id, friendly message
    translated = Signal(object, object)   # song key, list of lines (or "same" / None)
    translated_part = Signal(object, object)   # song key, {line index: text} as they arrive
    key_checked = Signal(bool, str)

    def __init__(self, get_key, log=lambda m: None, get_speed=lambda: "fast"):
        super().__init__()
        self.get_key, self.log, self.get_speed = get_key, log, get_speed

    def models(self):
        return [SMART, FAST] if self.get_speed() == "smart" else [FAST, SMART]

    def has_key(self):
        return bool((self.get_key() or "").strip())

    # ── questions ──────────────────────────────────────────────────────────
    def ask(self, rid, history, context, image=None):
        """history: [("user"|"model", text), ...] ending with the new question.
        image: PNG bytes the conversation is about (Circle to Search), sent with the first question."""
        key = (self.get_key() or "").strip()
        contents = [{"role": "user" if role == "user" else "model", "parts": [{"text": text}]}
                    for role, text in history]
        if image:
            first = next((c for c in contents if c["role"] == "user"), None)
            if first:
                first["parts"].insert(0, {"inline_data": {"mime_type": "image/png",
                                                          "data": base64.b64encode(image).decode()}})
        body = {"contents": contents,
                "systemInstruction": {"parts": [{"text": SYSTEM + "\n\n" + context}]},
                "generationConfig": {"maxOutputTokens": 2048}}

        def run():
            try:
                t0 = time.monotonic()
                first = []

                def on_text(t):
                    if not first:
                        first.append(1)
                        self.log(f"gemini: first words after {time.monotonic() - t0:.1f}s")
                    self.chunk.emit(rid, t)
                full = _with_fallback(key, body, True, on_text=on_text, models=self.models())
                self.done.emit(rid, full)
            except Exception as e:
                msg = friendly(e)
                self.log(f"gemini: {msg} ({e!r})")
                self.failed.emit(rid, msg)
        threading.Thread(target=run, daemon=True).start()

    # ── key check ──────────────────────────────────────────────────────────
    def check_key(self):
        key = (self.get_key() or "").strip()
        body = {"contents": [{"role": "user", "parts": [{"text": "Reply with just: ok"}]}],
                "generationConfig": {"maxOutputTokens": 1024}}

        def run():
            try:
                _with_fallback(key, body, False, models=[FAST, SMART])
                self.key_checked.emit(True, "Ready - ask from the search bar")
            except Exception as e:
                msg = friendly(e)
                self.log(f"gemini: key check: {msg} ({e!r})")
                self.key_checked.emit(False, msg)
        threading.Thread(target=run, daemon=True).start()

    # ── lyrics ─────────────────────────────────────────────────────────────
    def translate_lyrics(self, song_key, title, artist, lines, lang="English", start=0):
        """Streams the translation: translated_part(key, {line index: text}) as lines arrive,
        then translated(key, [text per line]) - or "same" if it's already in that language."""
        key = (self.get_key() or "").strip()
        # each different line once (choruses repeat a lot), starting from the line being sung now
        uniq, where = [], {}
        order = list(range(max(0, start), len(lines))) + list(range(0, max(0, start)))
        for i in order:
            t = (lines[i] or "").strip()
            if not t or t == "♪":
                continue
            if t not in where:
                where[t] = []
                uniq.append(t)
            where[t].append(i)
        if not uniq:
            self.translated.emit(song_key, None)
            return
        numbered = "\n".join(f"{n + 1}|{t}" for n, t in enumerate(uniq))
        prompt = (f'Song: "{title}" by {artist}. Lyric lines, each as number|text:\n{numbered}\n\n'
                  f'Translate each line into natural {lang} that keeps the meaning and feeling (slang by '
                  f'meaning, not word-for-word; {lang} in its normal script). Reply ONLY with lines '
                  f'"number|translation", same numbers, same order, nothing else. If the lyrics are already '
                  f'in {lang}, reply only: SAME')
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": 8192}}
        out = [""] * len(lines)
        state = {"buf": "", "got": 0, "same": False}

        def take(line):
            line = line.strip().strip("`")
            if line.upper().startswith("SAME"):
                state["same"] = True
                return
            m = re.match(r"^(\d+)\s*[|.:)\-]\s*(.*)$", line)
            if not m:
                return
            n = int(m.group(1)) - 1
            if 0 <= n < len(uniq) and m.group(2).strip():
                part = {}
                for i in where[uniq[n]]:
                    out[i] = m.group(2).strip()
                    part[i] = out[i]
                state["got"] += 1
                self.translated_part.emit(song_key, part)

        def on_text(full):
            new = full[len(state["buf"]):]
            state["buf"] = full
            pending = state.setdefault("pending", "") + new
            *done, state["pending"] = pending.split("\n")
            for line in done:
                take(line)

        def run():
            t0 = time.monotonic()
            try:
                _with_fallback(key, body, True, on_text=on_text, models=[FAST, SMART])  # quick model
                take(state.get("pending", ""))
                self.log(f"gemini: translation took {time.monotonic() - t0:.1f}s "
                         f"({state['got']}/{len(uniq)} lines)")
                if state["same"] and not state["got"]:
                    self.translated.emit(song_key, "same")
                elif state["got"]:
                    self.translated.emit(song_key, out)
                else:
                    raise GeminiError("no translated lines")
            except Exception as e:
                self.log(f"gemini: translation failed ({e!r})")
                self.translated.emit(song_key, out if state["got"] else None)
        threading.Thread(target=run, daemon=True).start()


# ── deciding what context to send ──────────────────────────────────────────
SONG_WORDS = re.compile(r"\b(song|lyrics?|line|singer|singing|track|verse|chorus|meaning|gaana|gana|gaane|geet|"
                        r"this one|ye wala|matlab)\b", re.I)
CLIP_WORDS = re.compile(r"\b(copied|clipboard|this text|this message|this paragraph|this email|this code|"
                        r"this error|selected|above|this)\b", re.I)
CLIP_VERBS = re.compile(r"^\s*(summari[sz]e|translate|explain|fix|rewrite|reply|shorten|improve|simplify|"
                        r"make it|turn (this|it)|bullet)", re.I)
DAY_WORDS = re.compile(r"\b(today|tomorrow|schedule|class(es)?|exam|meeting|calendar|week|plan)\b", re.I)
QUESTION = re.compile(r"(\?\s*$)|^\s*(what|why|how|who|when|where|which|explain|translate|summari[sz]e|"
                      r"meaning|define|tell me|write|give me|kya|kaise|kyu|kyun|kaun|kab)\b", re.I)


def wants_song(q):
    return bool(SONG_WORDS.search(q))


def wants_clip(q):
    return bool(CLIP_VERBS.search(q)) or bool(CLIP_WORDS.search(q))


def looks_like_question(q):
    q = q.strip()
    return q.startswith("?") or bool(QUESTION.search(q)) or len(q.split()) >= 5
