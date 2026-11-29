"""Builds web_demo/: auntie's face on its own, for the phone on the helmet when it can't reach the laptop
(and as a link anyone can open). It is one looping video and nothing else: no loading screen, no hub, no sound.
It starts playing by itself; a tap makes it full screen and keeps the phone awake.

Run:  python make_web_demo.py     then deploy the web_demo folder (npx vercel deploy --prod from inside it).
"""
import shutil
from pathlib import Path

HERE = Path(__file__).parent
SRC, OUT = HERE / "static", HERE / "web_demo"

for sub in ("m", "audio"):                       # start clean, but keep the deploy settings (.vercel)
    shutil.rmtree(OUT / sub, ignore_errors=True)
    (OUT / sub).mkdir(parents=True, exist_ok=True)
for f in (SRC / "m" / "neutral.mp4", SRC / "m" / "neutral.jpg"):
    shutil.copy2(f, OUT / "m" / f.name)
shutil.copy2(SRC / "audio" / "awake.mp4", OUT / "audio" / "awake.mp4")

(OUT / "index.html").write_text("""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, user-scalable=no">
<meta name="apple-mobile-web-app-capable" content="yes">
<title>StudySlapper Auntie</title>
<style>
  html, body { margin: 0; height: 100%; background: #000; overflow: hidden; touch-action: none; }
  /* her still picture sits behind the video, so she is on screen before the video has loaded */
  #auntie, body { background: #000 url(m/neutral.jpg) center / contain no-repeat; }
  #auntie { position: fixed; inset: 0; width: 100%; height: 100%; object-fit: contain; }
  /* phone on its side: her face fills the whole width (eyebrows to mouth). The 43% picks which strip is kept. */
  @media (orientation: landscape) {
    #auntie, body { background-size: cover; background-position: center 43%; }
    #auntie { object-fit: cover; object-position: center 43%; }
  }
</style>
</head>
<body>
<video id="auntie" src="m/neutral.mp4" poster="m/neutral.jpg" autoplay loop muted playsinline webkit-playsinline disablepictureinpicture preload="auto"></video>
<script>
// Auntie plays by herself: a muted video is allowed to start without a tap, on every phone.
const v = document.getElementById("auntie");
v.muted = true;
const go = () => v.play().catch(() => {});
go();
v.addEventListener("canplay", go);
// phones pause video on their own (notification, screen dim, tab switch): keep her going
setInterval(() => { if (v.paused && !document.hidden) go(); }, 1000);

// Keep the screen on. The proper way (a wake lock) and, for phones without it, a tiny clip with a silent sound
// track playing in a corner. Both need one tap, which also makes her full screen.
let awake = null;
async function stayAwake() {
  go();
  try { await navigator.wakeLock?.request("screen"); } catch {}
  if (!awake) {
    awake = document.createElement("video");
    awake.src = "audio/awake.mp4"; awake.loop = true; awake.playsInline = true; awake.setAttribute("playsinline", "");
    awake.style.cssText = "position:fixed;left:0;bottom:0;width:2px;height:2px;opacity:.01;pointer-events:none";
    document.body.appendChild(awake);
  }
  awake.play().catch(() => {});
}
document.addEventListener("click", () => {
  stayAwake();
  try { document.documentElement.requestFullscreen?.().catch(() => {}); } catch {}
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) { go(); if (awake) stayAwake(); } });
</script>
</body>
</html>
""", encoding="utf-8")
files = [f for f in OUT.rglob("*") if f.is_file() and ".vercel" not in f.parts and not f.name.startswith(".")]
print(f"web_demo ready: {len(files)} files, {sum(f.stat().st_size for f in files) / 1e6:.1f} MB")
