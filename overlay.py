"""The demo overlay: a small always-on-top StudySlapper card with a START / STOP button. It floats over a
full-screen lecture, so you never have to leave Panopto to switch the StudySlapper on or off.

    python brain.py --overlay        (starts the hub paused and opens this)
    python overlay.py                (or open it on its own, next to a hub that is already running)

START: look at the lecture. It waits a moment, learns that pose as "watching" (2 s), then goes live.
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
SETTLE = 1.0        # after pressing START: time to get your eyes back on the lecture
CALIBRATE = 2.3     # then the hub measures your "watching" pose for 2 s

W, H = 340, 104     # card size before screen scaling
KEY = (1, 1, 1)     # this exact colour is see-through (the corners outside the rounded card)
INK, CARD, EDGE, DIM = (243, 236, 228), (22, 18, 16), (58, 50, 44), (150, 138, 126)
GREEN, RED, AMBER, GREY = (52, 168, 105), (226, 62, 50), (236, 170, 50), (90, 80, 72)


def api(path):
    """Ask the hub something. Returns its status, or None if the hub isn't running."""
    try:
        with urllib.request.urlopen(BASE + path, timeout=1.5) as r:
            return json.load(r)
    except Exception:
        return None


def font(size, bold=True):
    for name in (("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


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
            im = Image.new("RGB", (size, size), EDGE)
        mask = Image.new("L", (size * 2, size * 2), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size * 2 - 1, size * 2 - 1), fill=255)
        im.putalpha(mask.resize((size, size), Image.LANCZOS))
        _faces[key] = im
    return _faces[key]


LOOK = {  # state -> (mum's mood, colour, headline, button)
    "off": ("neutral", GREEN, "Paused", "play"),
    "starting": ("neutral", AMBER, "Eyes on the lecture", "wait"),
    "on": ("suspicious", RED, "Mum is watching", "stop"),
    "slap": ("shouting", RED, "SLAP!", "stop"),
    "treat": ("proud", GREEN, "Have a sweet", "stop"),
    "nohub": ("neutral", GREY, "Hub not running", "none"),
}


def render(state, d, t, k=1.0):
    """Draw the whole card. d = numbers from the hub, t = seconds (for the pulse), k = screen scale."""
    mood, colour, headline, button = LOOK.get(state, LOOK["nohub"])
    z = 2 * k                                            # drawn at double size, then shrunk: smooth edges
    px = lambda v: int(round(v * z))
    im = Image.new("RGB", (px(W), px(H)), KEY)
    g = ImageDraw.Draw(im, "RGBA")
    g.rounded_rectangle((0, 0, px(W) - 1, px(H) - 1), radius=px(26), fill=CARD, outline=EDGE, width=px(1.5))

    # mum, in a ring that glows in the state's colour (and breathes while she is watching)
    cx, cy, r = px(52), px(H / 2), px(34)
    pulse = 0.5 + 0.5 * math.sin(t * 3.2) if state in ("on", "starting") else 1.0 if state in ("slap", "treat") else 0.0
    for i in range(6, 0, -1):
        g.ellipse((cx - r - px(2 + i * 1.6), cy - r - px(2 + i * 1.6), cx + r + px(2 + i * 1.6), cy + r + px(2 + i * 1.6)),
                  fill=colour + (int(8 + 26 * pulse * (7 - i) / 6),))
    g.ellipse((cx - r - px(4), cy - r - px(4), cx + r + px(4), cy + r + px(4)), fill=colour)
    g.ellipse((cx - r - px(1.5), cy - r - px(1.5), cx + r + px(1.5), cy + r + px(1.5)), fill=CARD)
    f = face(mood, r * 2)
    im.paste(f, (cx - r, cy - r), f)
    g = ImageDraw.Draw(im, "RGBA")

    # wordmark, headline, numbers
    x = px(102)
    g.text((x, px(15)), "STUDY", font=font(px(11.5)), fill=DIM)
    g.text((x + g.textlength("STUDY", font=font(px(11.5))) + px(1), px(15)), "SLAPPER", font=font(px(11.5)), fill=colour if state != "nohub" else DIM)
    size = 17.0                                          # the headline shrinks to fit beside the button
    while size > 11 and g.textlength(headline, font=font(px(size))) > px(W - 92) - x:
        size -= 0.5
    g.text((x, px(31 + (17 - size) * 0.6)), headline, font=font(px(size)), fill=INK)
    note = d.get("note") or f"{d.get('slaps', 0)} slap{'s' * (d.get('slaps', 0) != 1)}  ·  {d.get('sweets', 0)} sweet{'s' * (d.get('sweets', 0) != 1)}"
    g.text((x, px(57)), "python brain.py" if state == "nohub" else note, font=font(px(11.5), bold=False), fill=DIM)
    # progress to the next sweet
    bar = (x, px(80), px(W - 92), px(86))
    g.rounded_rectangle(bar, radius=px(3), fill=EDGE)
    share = max(0.0, min(1.0, d.get("streak", 0.0))) if state in ("on", "slap", "treat") else 0.0
    if share > 0.02:
        g.rounded_rectangle((bar[0], bar[1], bar[0] + int((bar[2] - bar[0]) * share), bar[3]), radius=px(3), fill=GREEN)

    # the button
    bx, by, br = px(W - 50), px(H / 2), px(28)
    if button != "none":
        g.ellipse((bx - br, by - br, bx + br, by + br), fill=colour)
        g.ellipse((bx - br, by - br, bx + br, by + br), outline=(255, 255, 255, 40), width=px(1.5))
        if button == "play":
            s = px(11)
            g.polygon([(bx - s * 0.7, by - s), (bx - s * 0.7, by + s), (bx + s, by)], fill=(255, 255, 255))
        elif button == "stop":
            s = px(9)
            g.rounded_rectangle((bx - s, by - s, bx + s, by + s), radius=px(2.5), fill=(255, 255, 255))
        else:                                            # three dots, one lit in turn
            for i in range(3):
                lit = int(t * 4) % 3 == i
                g.ellipse((bx + px((i - 1) * 11 - 3), by - px(3), bx + px((i - 1) * 11 + 3), by + px(3)), fill=(255, 255, 255, 255 if lit else 110))
    return im.resize((int(round(W * k)), int(round(H * k))), Image.LANCZOS)


class Overlay:
    def __init__(self):
        try:                                             # sharp on scaled (125% / 150%) Windows screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        self.state, self.busy = "nohub", False
        self.d = {"slaps": 0, "sweets": 0, "streak": 0.0, "note": ""}
        self._was_slapping, self._drawn, self._moved = False, None, False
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

    def _no_focus(self):
        """Windows: clicking the card must not take the keyboard away from the lecture's browser window."""
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
            ctypes.windll.user32.SetWindowLongW(hwnd, -20, style | 0x08000000 | 0x00000080)   # no-activate, tool window
        except Exception:
            pass

    def _keep_on_top(self):
        self.root.attributes("-topmost", True)           # a browser going full screen can push it under: put it back
        self.root.lift()
        self.root.after(1000, self._keep_on_top)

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
        on_button = math.hypot(e.x - (W - 50) * self.k, e.y - H / 2 * self.k) <= 32 * self.k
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
                self.d["streak"] = s["treat"]["streak"] / max(s["treat"]["need"], 0.1)
                e = s["eyes"]
                self.d["note"] = "no camera" if not e["running"] else "camera frozen" if e["stalled"] else "I can't see your face" if not e["face"] else ""
                if not self.busy:
                    self.state = "off" if not s.get("armed") else "slap" if slapping else "treat" if s.get("treat_on") else "on"
            time.sleep(0.25)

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
        try:
            time.sleep(SETTLE)
            api("cal_eyes")              # the pose you hold now becomes "watching the lecture"
            time.sleep(CALIBRATE)
            self.state = "on" if api("arm?on=1") else "nohub"
        finally:
            self.busy = False

    def _show(self):
        moving = self.state in ("on", "starting")
        what = (self.state, tuple(sorted(self.d.items())), round(time.time() * 12) if moving else 0)
        if what != self._drawn:
            self._drawn = what
            self._img = ImageTk.PhotoImage(render(self.state, self.d, time.time(), self.k))
            self.label.configure(image=self._img)
        self.root.after(60 if moving else 150, self._show)


if __name__ == "__main__":
    Overlay().root.mainloop()
