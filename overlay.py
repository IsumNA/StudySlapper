"""A small always-on-top START / STOP button for the demo. It floats over a full-screen lecture, so you never
have to leave Panopto to switch the StudySlapper on or off.

    python brain.py --overlay        (starts the hub paused and opens this button)
    python overlay.py                (or open it on its own, next to a hub that is already running)

START: look at the lecture. It waits a moment, learns that pose as "watching" (2 s), then starts slapping.
STOP:  pauses everything. Drag the button by its status line to move it; right-click to close it.
"""
import json
import sys
import threading
import time
import tkinter as tk
import urllib.request

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
BASE = f"http://127.0.0.1:{PORT}/api/"
SETTLE = 1.0        # after pressing START: time to get your eyes back on the lecture
CALIBRATE = 2.3     # then the hub measures your "watching" pose for 2 s


def api(path):
    """Ask the hub something. Returns its status, or None if the hub isn't running."""
    try:
        with urllib.request.urlopen(BASE + path, timeout=1.5) as r:
            return json.load(r)
    except Exception:
        return None


class Overlay:
    def __init__(self):
        self.state = "?"                 # "off" paused, "starting", "on" watching, "nohub"
        self.busy = False
        r = self.root = tk.Tk()
        r.overrideredirect(True)         # no title bar
        r.attributes("-topmost", True)
        r.attributes("-alpha", 0.92)
        r.configure(bg="#14110f")
        self.button = tk.Label(r, text="…", font=("Segoe UI", 15, "bold"), fg="#fff", bg="#3a322c", padx=18, pady=8, cursor="hand2")
        self.button.pack(fill="x", padx=4, pady=(4, 0))
        self.status = tk.Label(r, text="looking for the hub…", font=("Segoe UI", 9), fg="#f3ece4", bg="#14110f", padx=6, pady=3, cursor="fleur")
        self.status.pack(fill="x")
        self.button.bind("<Button-1>", lambda e: self.press())
        for w in (self.status, self.button):
            w.bind("<Button-3>", lambda e: r.destroy())
        self.status.bind("<Button-1>", self._grab)
        self.status.bind("<B1-Motion>", self._drag)
        r.update_idletasks()
        self._home = f"190x{r.winfo_reqheight()}+{r.winfo_screenwidth() - 210}+20"   # top right corner
        r.geometry(self._home)
        self._no_focus()
        r.after(200, lambda: r.geometry(self._home))     # changing the window style can move it: put it back
        threading.Thread(target=self._poll, daemon=True).start()
        self._show()
        self._keep_on_top()

    def _no_focus(self):
        """Windows: clicking the button must not take the keyboard away from the lecture's browser window."""
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            style = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
            ctypes.windll.user32.SetWindowLongW(hwnd, -20, style | 0x08000000 | 0x00000080)   # no-activate, tool window
        except Exception:
            pass

    def _keep_on_top(self):
        self.root.attributes("-topmost", True)       # a browser going full screen can push it under: put it back
        self.root.lift()
        self.root.after(1000, self._keep_on_top)

    def _grab(self, e):
        self._at = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def _drag(self, e):
        self.root.geometry(f"+{e.x_root - self._at[0]}+{e.y_root - self._at[1]}")

    def _poll(self):
        while True:
            if not self.busy:
                s = api("status")
                self.state = "nohub" if s is None else "on" if s.get("armed") else "off"
                self.info = "" if s is None else ("no camera" if not s["eyes"]["running"] else "no face seen" if not s["eyes"]["face"] else "")
            time.sleep(0.5)

    def press(self):
        if self.busy or self.state == "nohub":
            return
        if self.state == "on":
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
        text, colour, note = {
            "on": ("■  STOP", "#c8372d", "watching you"),
            "off": ("▶  START", "#2e8b57", "paused"),
            "starting": ("…", "#e0a030", "look at the lecture"),
            "nohub": ("no hub", "#3a322c", "run: python brain.py"),
        }.get(self.state, ("…", "#3a322c", "looking for the hub…"))
        extra = getattr(self, "info", "")
        self.button.configure(text=text, bg=colour)
        self.status.configure(text=f"{note} · {extra}" if extra and self.state in ("on", "off") else note)
        self.root.after(150, self._show)


if __name__ == "__main__":
    Overlay().root.mainloop()
