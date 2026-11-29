"""Builds web_demo/: a copy of mum's phone page that works on its own, with no laptop hub behind it,
so it can be put on the web (e.g. Vercel) as a shareable demo. Tapping mum stands in for the sensors: no buttons on screen.
Run:  python make_web_demo.py     then deploy the web_demo folder."""
import shutil
from pathlib import Path

HERE = Path(__file__).parent
SRC, OUT = HERE / "static", HERE / "web_demo"

for sub in ("m", "audio"):
    (OUT / sub).mkdir(parents=True, exist_ok=True)
for f in list((SRC / "m").glob("*.mp4")) + [SRC / "m" / "neutral.jpg", SRC / "m" / "match.json", SRC / "m" / "face.json"]:
    shutil.copy2(f, OUT / "m" / f.name)
for f in list((SRC / "audio").glob("*.mp3")) + [SRC / "audio" / "awake.mp4"]:
    shutil.copy2(f, OUT / "audio" / f.name)

page = (SRC / "index.html").read_text(encoding="utf-8")


def swap(old, new):
    global page
    assert page.count(old) == 1, old[:60]
    page = page.replace(old, new)


# no laptop to connect to, and no buttons on screen: each tap on mum sets off her next reaction, in turn.
# Never show the red "link down" dot.
swap("  connect();\n  wakeLock();", """  const acts = [["look_away", 1], ["stop_writing", 1], ["asleep", 2], ["lock_in", 1], ["writing", 0], ["look_away", 1], ["ok", 0]];
  let act = 0;
  setTimeout(() => document.addEventListener("click", () => {
    const [name, slaps] = acts[act++ % acts.length];
    trigger(name); if (slaps) slapSound(slaps);
  }), 0);
  wakeLock();""")
swap("  #status.ok { display: none; }", "  #status, #status.ok { display: none; }")
swap("<small>turn the phone's volume up and silent mode off<br>long-press anywhere later for test buttons</small>",
     "<small>StudySlapper demo. Turn your sound on.<br>The real one watches you through a webcam and a sensor on your writing hand; "
     "here, tap her to set her off.</small>")
swap("""for (const name of Object.keys(EVENTS)) {
  const b = document.createElement("button"); b.textContent = name; b.onclick = () => trigger(name); test.appendChild(b);
}""", "")
swap("""document.addEventListener("touchstart", () => { press = setTimeout(() => document.body.classList.toggle("testing"), 800); });""", "")
(OUT / "index.html").write_text(page, encoding="utf-8")
size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file() and ".vercel" not in f.parts)
print(f"web_demo ready: {sum(1 for f in OUT.rglob('*') if f.is_file() and '.vercel' not in f.parts)} files, {size / 1e6:.1f} MB")
