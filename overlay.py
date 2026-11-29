"""The demo overlay: a small always-on-top StudySlapper card with a START / STOP button. It floats over a
full-screen lecture, so you never have to leave Panopto to switch the StudySlapper on or off.

    python brain.py --overlay        (starts the hub paused and opens this)
    python overlay.py                (or open it on its own, next to a hub that is already running)

START: three seconds. A dot appears in the middle of the screen: look at it (that pose becomes "watching").
       Then an arrow at the bottom sends you to your keyboard (that becomes "looking down"). Then it is live.
STOP:  pauses everything. Drag the card to move it; right-click to close it.
Mum's face on the card shows what she is doing: waiting, watching you, shouting (slap) or proud (sweet).
"""
import json
import math
import sys
import threading
import time
import tkinter as tk
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageTk

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
BASE = f"http://127.0.0.1:{PORT}/api/"
FACES = Path(__file__).parent / "static" / "m"
SETTLE = 0.7         # START pressed: the dot appears, and your eyes get this long to reach it
WATCH = 1.0          # ...then your "watching" pose is measured for this long
DOWN_WAIT = 0.5      # ...then the arrow sends you to the keyboard: this long to get there
DOWN_LOOK = 0.6      # ...and this long measuring your look down.   Total: 3 seconds, every time

# ---------- the look ----------
# A sticker: cream card, thick ink outline, hard offset shadow. The colours are mum's: the ink and lilac of her
# floral blouse, chilli for a slap, jade for a sweet, marigold while she makes up her mind.
W, H = 372, 120     # whole window before screen scaling (the card plus its shadow)
CARD_BOX = (3, 3, W - 9, H - 9)
BX, BY, BR = W - 57, (H - 6) / 2, 27      # the round button
KEY = (1, 1, 1)     # this exact colour is see-through (outside the rounded card)
CREAM, PAPER, INK = (255, 243, 222), (240, 224, 196), (27, 21, 48)
CHILLI, JADE, MARIGOLD, LILAC = (240, 67, 58), (25, 195, 125), (255, 182, 39), (183, 156, 255)
BLUE = (66, 135, 245)   # the pause after a sweet

def api(path):
    """Ask the hub something. Returns its status, or None if the hub isn't running."""
    try:
        with urllib.request.urlopen(BASE + path, timeout=1.5) as r:
            return json.load(r)
    except Exception:
        return None



_fonts = {}


def font(size, style="body"):
    """Bahnschrift (the DIN road-sign face) for labels, Gill Sans Ultra Bold Condensed for the big line."""
    key = (int(size), style)
    if key not in _fonts:
        choices = {"big": [("GILLUBCD.TTF", None), ("bahnschrift.ttf", b"Bold Condensed"), ("impact.ttf", None), ("arialbd.ttf", None)],
                   "label": [("bahnschrift.ttf", b"Bold Condensed"), ("arialbd.ttf", None), ("DejaVuSans-Bold.ttf", None)],
                   "body": [("bahnschrift.ttf", b"SemiBold SemiCondensed"), ("arial.ttf", None), ("DejaVuSans.ttf", None)]}[style]
        f = None
        for name, variation in choices:
            try:
                f = ImageFont.truetype(name, int(size))
                if variation:
                    f.set_variation_by_name(variation)
                break
            except Exception:
                f = None
        _fonts[key] = f or ImageFont.load_default()
    return _fonts[key]


def spaced(g, xy, text, f, fill, gap):
    """Text with wider letter spacing. Returns where it ends."""
    x, y = xy
    for ch in text:
        g.text((x, y), ch, font=f, fill=fill)
        x += g.textlength(ch, font=f) + gap
    return x - gap


_faces = {}


def face(mood, size):
    """Mum's face for a mood, cropped to her head and cut into a circle."""
    key = (mood, size)
    if key not in _faces:
        try:
            im = Image.open(FACES / f"{mood}.jpg").convert("RGB")
            w, h = im.size
            side = int(w * 0.94)                                         # hair to chin
            left, top = (w - side) // 2, int(h * 0.385 - side / 2)       # her head sits a little above the middle
            im = im.crop((left, top, left + side, top + side)).resize((size, size), Image.LANCZOS)
        except OSError:
            im = Image.new("RGB", (size, size), PAPER)
        mask = Image.new("L", (size * 2, size * 2), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size * 2 - 1, size * 2 - 1), fill=255)
        im.putalpha(mask.resize((size, size), Image.LANCZOS))
        _faces[key] = im
    return _faces[key]


LOOK = {  # state -> (mum's mood, accent, card colour, tag, headline, button)
    "off": ("neutral", JADE, CREAM, "PAUSED", "Auntie's on a break", "play"),
    "starting": ("neutral", MARIGOLD, CREAM, "GET READY", "Look at the dot", "wait"),
    "learning": ("neutral", MARIGOLD, CREAM, "HOLD STILL", "Look at the dot", "wait"),
    "downcal": ("neutral", LILAC, CREAM, "ONE MORE", "Look at keyboard", "wait"),
    "on": ("suspicious", CHILLI, CREAM, "LIVE", "Auntie is watching", "stop"),
    "slap": ("shouting", CHILLI, CHILLI, "OUCH", "SLAP!", "stop"),
    "treat": ("proud", JADE, JADE, "LOCKED IN", "Have a sweet", "stop"),
    "nohub": ("neutral", PAPER, CREAM, "OFFLINE", "Hub not running", "none"),
}


WARN = {  # which slap timer is running -> (mum's mood, headline)
    "away": ("suspicious", "Oi. Look here"),
    "down": ("suspicious", "Taking notes?"),
    "closed": ("disappointed", "Are you asleep?"),
}


def render(state, d, t, k=1.0):
    """Draw the whole card. d = numbers from the hub, t = seconds (for the blinking), k = screen scale."""
    mood, accent, card, tag, headline, button = LOOK.get(state, LOOK["nohub"])
    # about to get slapped: the bar turns red and fills as the timer runs out, like the dashboard's
    danger = d.get("danger", 0.0) if state == "on" else 0.0
    if danger > 0.03:
        mood, headline = WARN.get(d.get("why"), WARN["away"])
    writing = state == "on" and d.get("writing") and danger <= 0.03
    if writing:                                          # the hand sensor says you are taking notes: she approves
        mood, tag, headline = "proud", "WRITING", "Good. Keep writing"
    z = 2 * k                                            # drawn at double size, then shrunk: smooth edges
    px = lambda v: int(round(v * z))
    box = lambda x0, y0, x1, y1: (px(x0), px(y0), px(x1), px(y1))
    im = Image.new("RGB", (px(W), px(H)), KEY)
    g = ImageDraw.Draw(im, "RGBA")
    x0, y0, x1, y1 = CARD_BOX
    line = px(2.6)
    g.rounded_rectangle(box(x0 + 6, y0 + 6, x1 + 6, y1 + 6), radius=px(24), fill=INK)                 # hard shadow
    g.rounded_rectangle(box(x0, y0, x1, y1), radius=px(24), fill=card, outline=INK, width=line)
    loud = card != CREAM                                 # the whole card changes colour for a slap or a sweet

    # mum: a photo sticker with a coloured disc peeking out behind it
    cx, cy, r = 57, BY, 37
    g.ellipse(box(cx - r + 5, cy - r + 5, cx + r + 5, cy + r + 5), fill=INK)
    g.ellipse(box(cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3), fill=CREAM if loud else JADE if writing else accent, outline=INK, width=line)
    f = face(mood, px(r * 2 - 8))
    im.paste(f, (px(cx) - f.width // 2, px(cy) - f.height // 2), f)
    g = ImageDraw.Draw(im, "RGBA")
    g.ellipse(box(cx - r + 4, cy - r + 4, cx + r - 4, cy + r - 4), outline=INK, width=px(2))

    # wordmark and the state tag
    x = 108
    end = spaced(g, (px(x), px(15)), "STUDY", font(px(13), "label"), INK, px(1.4))
    end = spaced(g, (end + px(1.4), px(15)), "SLAPPER", font(px(13), "label"), CREAM if loud else CHILLI, px(1.4))
    tf = font(px(10.5), "label")
    tw = sum(g.textlength(c, font=tf) + px(1.2) for c in tag) - px(1.2)
    blink = state == "on" and int(t * 2) % 2 == 0
    dot = px(11) if state in ("on", "slap") else 0
    tx0 = end + px(8)
    g.rounded_rectangle((tx0, px(13.5), tx0 + tw + dot + px(14), px(30.5)), radius=px(8.5), fill=INK)
    if dot:
        g.ellipse((tx0 + px(7), px(18.5), tx0 + px(14), px(25.5)), fill=JADE if writing else CHILLI if (blink or state == "slap") and not loud else CREAM if loud else (120, 60, 70))
    spaced(g, (tx0 + px(7) + dot, px(16)), tag, tf, CREAM, px(1.2))

    # the big line shrinks to fit beside the button
    size = 25.0
    room = px(BX - BR - 10) - px(x)
    while size > 13 and g.textlength(headline, font=font(px(size), "big")) > room:
        size -= 0.5
    g.text((px(x), px(35 + (25 - size) * 0.55)), headline, font=font(px(size), "big"), fill=INK)

    slaps, sweets = d.get("slaps", 0), d.get("sweets", 0)
    note = d.get("note") or f"{slaps} slap{'s' * (slaps != 1)}   /   {sweets} sweet{'s' * (sweets != 1)}"
    if not d.get("note") and d.get("cool", 0) > 0 and state in ("on", "treat"):
        note = f"{sweets} sweet{'s' * (sweets != 1)}   /   counting again in {d.get('cool_s', 0):.0f}s"
    g.text((px(x), px(66)), "run  python brain.py" if state == "nohub" else note, font=font(px(12.5), "body"), fill=INK + (200,))

    # progress to the next sweet: a chunky outlined bar
    bx0, bx1, by0, by1 = x, BX - BR - 12, 88, 98
    g.rounded_rectangle(box(bx0, by0, bx1, by1), radius=px(5), fill=CREAM if loud else PAPER, outline=INK, width=px(2))
    share = max(0.0, min(1.0, d.get("streak", 0.0))) if state in ("on", "slap", "treat") else 0.0
    fill = INK if loud else JADE
    cool = d.get("cool", 0.0) if state in ("on", "treat") else 0.0
    if danger > 0.03:
        share, fill = min(1.0, danger), CHILLI
    elif cool > 0:                                       # just had a sweet: a blue bar fills until the count starts again
        share, fill = max(0.07, 1.0 - cool), BLUE
    if share > 0.06:
        g.rounded_rectangle(box(bx0, by0, bx0 + (bx1 - bx0) * share, by1), radius=px(5), fill=fill, outline=INK, width=px(2))

    # the button: same sticker treatment
    if button != "none":
        g.ellipse(box(BX - BR + 4, BY - BR + 5, BX + BR + 4, BY + BR + 5), fill=INK)
        g.ellipse(box(BX - BR, BY - BR, BX + BR, BY + BR), fill=CREAM if loud else accent, outline=INK, width=line)
        if button == "play":
            s = 11
            g.polygon([(px(BX - s * 0.62), px(BY - s)), (px(BX - s * 0.62), px(BY + s)), (px(BX + s * 1.05), px(BY))], fill=INK)
        elif button == "stop":
            s = 9
            g.rounded_rectangle(box(BX - s, BY - s, BX + s, BY + s), radius=px(2.5), fill=INK)
        elif d.get("count"):                             # 3, 2, 1
            num = str(d["count"])
            nf = font(px(30), "big")
            g.text((px(BX) - g.textlength(num, font=nf) / 2, px(BY - 19)), num, font=nf, fill=INK)
        else:                                            # three dots, one bigger in turn
            for n in range(3):
                rr = 4.2 if int(t * 4) % 3 == n else 2.8
                g.ellipse(box(BX + (n - 1) * 11 - rr, BY - rr, BX + (n - 1) * 11 + rr, BY + rr), fill=INK)
    return im.resize((int(round(W * k)), int(round(H * k))), Image.LANCZOS)


def render_dot(t, k=1.0, down=False):
    """The calibration target: a marigold dot in the middle of the screen that says where to look. Then (down=True)
    a lilac arrow at the bottom of the screen that sends your eyes to the keyboard."""
    size, z = 150, 2 * k
    px = lambda v: int(round(v * z))
    im = Image.new("RGB", (px(size), px(size)), KEY)
    g = ImageDraw.Draw(im, "RGBA")
    c, r = size / 2, 30 + 4 * math.sin(t * 5)            # it breathes, so the eye is drawn to it
    g.ellipse((px(c - r + 5), px(c - r + 6), px(c + r + 5), px(c + r + 6)), fill=INK)
    g.ellipse((px(c - r), px(c - r), px(c + r), px(c + r)), fill=LILAC if down else MARIGOLD, outline=INK, width=px(3))
    if down:                                             # a chunky arrow pointing down
        g.polygon([(px(c - 14), px(c - 4)), (px(c + 14), px(c - 4)), (px(c), px(c + 15))], fill=INK)
        g.rectangle((px(c - 5), px(c - 16), px(c + 5), px(c - 3)), fill=INK)
    else:
        g.ellipse((px(c - 7), px(c - 7), px(c + 7), px(c + 7)), fill=INK)
    text = "KEYBOARD" if down else "LOOK HERE"
    f = font(px(13), "label")
    w = sum(g.textlength(ch, font=f) + px(1.5) for ch in text) - px(1.5)
    g.rounded_rectangle((px(c) - w / 2 - px(9), px(118), px(c) + w / 2 + px(9), px(140)), radius=px(11), fill=INK)
    spaced(g, (px(c) - w / 2, px(121)), text, f, CREAM, px(1.5))
    return im.resize((int(round(size * k)), int(round(size * k))), Image.LANCZOS)


class Overlay:
    def __init__(self):
        try:                                             # sharp on scaled (125% / 150%) Windows screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        self.state, self.busy = "nohub", False
        self.d = {"slaps": 0, "sweets": 0, "streak": 0.0, "note": "", "danger": 0.0, "why": "", "writing": False, "count": 0, "cool": 0.0, "cool_s": 0}
        self._was_slapping, self._drawn, self._moved = False, None, False
        self._dot_win = None
        r = self.root = tk.Tk()
        self.k = max(1.0, r.winfo_fpixels("1i") / 96.0)
        r.overrideredirect(True)                         # no title bar
        r.attributes("-topmost", True)
        key = "#%02x%02x%02x" % KEY
        r.configure(bg=key)
        try:
            r.attributes("-transparentcolor", key)       # Windows: rounded corners
        except tk.TclError:
            pass
        self.label = tk.Label(r, bd=0, bg=key, cursor="hand2")
        self.label.pack()
        self.label.bind("<Button-1>", self._down)
        self.label.bind("<B1-Motion>", self._drag)
        self.label.bind("<ButtonRelease-1>", self._up)
        self.label.bind("<Button-3>", lambda e: r.destroy())
        w, h = int(round(W * self.k)), int(round(H * self.k))
        self._home = f"{w}x{h}+{r.winfo_screenwidth() - w - int(24 * self.k)}+{int(24 * self.k)}"     # top right corner
        r.geometry(self._home)
        self._no_focus()
        r.after(200, lambda: r.geometry(self._home))     # changing the window style can move it: put it back
        threading.Thread(target=self._poll, daemon=True).start()
        self._show()
        self._keep_on_top()

    def _no_focus(self, window=None):
        """Windows: clicking the card must not take the keyboard away from the lecture's browser window."""
        try:
            import ctypes
            window = window or self.root
            hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
            style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
            ctypes.windll.user32.SetWindowLongW(hwnd, -20, style | 0x08000000 | 0x00000080)   # no-activate, tool window
        except Exception:
            pass

    def _keep_on_top(self):
        self.root.attributes("-topmost", True)           # a browser going full screen can push it under: put it back
        self.root.lift()
        self.root.after(1000, self._keep_on_top)

    # the "look here" dot in the middle of the screen, shown while it learns your watching pose
    def _dot(self, show, down=False):
        if show and self._dot_win is None:
            w = self._dot_win = tk.Toplevel(self.root)
            key = "#%02x%02x%02x" % KEY
            w.overrideredirect(True); w.attributes("-topmost", True); w.configure(bg=key)
            try:
                w.attributes("-transparentcolor", key)
            except tk.TclError:
                pass
            side = int(round(150 * self.k))
            self._dot_label = tk.Label(w, bd=0, bg=key)
            self._dot_label.pack()
            self._no_focus(w)
        elif not show and self._dot_win is not None:
            self._dot_win.destroy()
            self._dot_win = self._dot_where = None
        if self._dot_win is not None:
            side = int(round(150 * self.k))
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            where = f"{side}x{side}+{(sw - side) // 2}+{sh - side - int(10 * self.k) if down else (sh - side) // 2}"   # middle, or bottom edge
            if where != getattr(self, "_dot_where", None):
                self._dot_where = where
                self._dot_win.geometry(where)
            self._dot_img = ImageTk.PhotoImage(render_dot(time.time(), self.k, down))
            self._dot_label.configure(image=self._dot_img)

    # a click on the round button toggles; a drag anywhere moves the card
    def _down(self, e):
        self._at, self._moved = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y()), False
        self._press_at = (e.x_root, e.y_root)

    def _drag(self, e):
        if abs(e.x_root - self._press_at[0]) + abs(e.y_root - self._press_at[1]) > 6:
            self._moved = True
        if self._moved:
            self.root.geometry(f"+{e.x_root - self._at[0]}+{e.y_root - self._at[1]}")

    def _up(self, e):
        on_button = math.hypot(e.x - BX * self.k, e.y - BY * self.k) <= (BR + 5) * self.k
        if not self._moved and on_button:
            self.press()

    def _poll(self):
        while True:
            s = api("status")
            if s is None:
                if not self.busy:
                    self.state = "nohub"
            else:
                slapping = bool(s.get("motor_on"))
                if slapping and not self._was_slapping:
                    self.d["slaps"] += int(s.get("slaps") or 1)
                self._was_slapping = slapping
                self.d["sweets"] = s["treat"]["given"]
                self.d["streak"] = round(s["treat"]["streak"] / max(s["treat"]["need"], 0.1), 2)
                self.d["writing"] = bool(s["inputs"].get("writing"))
                wait = s["treat"].get("wait", 0.0)
                self.d["cool"] = round(min(1.0, wait / max(s["treat"].get("cooldown") or 10.0, 0.1)), 2)
                self.d["cool_s"] = math.ceil(wait)
                timers = {k: s["timers"].get(k, 0.0) for k in ("away", "down", "closed")}
                why = max(timers, key=timers.get)
                self.d["danger"], self.d["why"] = round(timers[why], 2), why if timers[why] > 0 else ""
                e = s["eyes"]
                self.d["note"] = "no camera" if not e["running"] else "camera frozen" if e["stalled"] else "I can't see your face" if not e["face"] else ""
                if not self.busy:
                    self.state = "off" if not s.get("armed") else "slap" if slapping else "treat" if s.get("treat_on") else "on"
            time.sleep(0.1)

    def press(self):
        if self.busy or self.state == "nohub":
            return
        if self.state != "off":
            api("arm?on=0")
            self.state = "off"
            return
        self.busy, self.state = True, "starting"
        threading.Thread(target=self._start, daemon=True).start()

    def _start(self):
        """START: three seconds, always. Look at the dot (1.7 s), then at the keyboard (1.3 s), then it is live."""
        try:
            self.d["count"] = 0
            time.sleep(SETTLE)                   # the dot appears: time for your eyes to get to it
            self.state = "learning"
            api(f"cal_eyes?seconds={WATCH}&retries=0")   # the pose you hold now becomes "watching the lecture"
            time.sleep(WATCH + 0.05)
            # then one look down at the keyboard, so "looking down" is measured on you and not guessed
            self.state = "downcal"
            api(f"cal_down?wait={DOWN_WAIT}&seconds={DOWN_LOOK}")
            time.sleep(DOWN_WAIT + DOWN_LOOK + 0.1)
            self.state = "on" if api("arm?on=1") else "nohub"
        finally:
            self.d["count"], self.busy = 0, False

    def _show(self):
        self._dot(self.state in ("starting", "learning", "downcal"), down=self.state == "downcal")
        moving = self.state in ("on", "starting", "learning", "downcal")
        what = (self.state, tuple(sorted(self.d.items())), int(time.time() * 4) if moving else 0)
        if what != self._drawn:
            self._drawn = what
            self._img = ImageTk.PhotoImage(render(self.state, self.d, time.time(), self.k))
            self.label.configure(image=self._img)
        self.root.after(50, self._show)


if __name__ == "__main__":
    Overlay().root.mainloop()
