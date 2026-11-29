"""Makes phone-friendly copies of mum's clips so they load fast and never stall mid-demo.
Run after fetch_assets.py:   pip install imageio-ffmpeg   then   python optimize_assets.py

static/faces/*.mp4 (3-4 MB each, 5-15 Mbit/s)  ->  static/m/*.mp4  (small, starts instantly, no sound track)
static/faces/*.png (5 MB each)                 ->  static/m/*.jpg
voice line inside talk_<line>.mp4              ->  static/audio/<line>.mp3  (played separately so phones can't block it)
"""
import subprocess
import sys
from pathlib import Path

import imageio_ffmpeg

FF = imageio_ffmpeg.get_ffmpeg_exe()
HERE = Path(__file__).parent
SRC, OUT, AUDIO = HERE / "static" / "faces", HERE / "static" / "m", HERE / "static" / "audio"
OUT.mkdir(exist_ok=True)
AUDIO.mkdir(exist_ok=True)

# Words to cut out of a clip: (first second, last second) removed from the picture and the sound together,
# so her lips still match. Chosen on whole video frames (24 a second) and at quiet moments between words.
# talk_wakeup: "Wake [the f***] up lah!" -> "Wake up lah!"
CUTS = {"talk_wakeup": (8 / 24, 22 / 24)}

# Lines said too fast to catch: play them at this speed (picture and sound together, voice pitch unchanged).
SPEED = {"talk_focus": 0.75}      # "Focus lah!"


def ff(*args):
    r = subprocess.run([FF, "-y", "-v", "error", *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        print(r.stderr)
        sys.exit(1)


for v in sorted(SRC.glob("*.mp4")):
    dst = OUT / v.name
    vcut = acut = ""
    if v.stem in CUTS:
        a, b = CUTS[v.stem]
        vcut = f"select='not(between(t,{a - 0.01:.4f},{b - 0.01:.4f}))',setpts=N/FRAME_RATE/TB,"
        acut = f"aselect='not(between(t,{a:.4f},{b:.4f}))',asetpts=N/SR/TB,"
    if v.stem in SPEED:
        vcut += f"setpts=PTS/{SPEED[v.stem]},fps=24,"
        acut += f"atempo={SPEED[v.stem]},"
    ff("-i", v, "-an", "-vf", vcut + "scale=720:-2,format=yuv420p", "-c:v", "libx264", "-profile:v", "main", "-preset", "slow",
       "-crf", "27", "-g", "12", "-movflags", "+faststart", dst)
    print(f"{v.name:22} {v.stat().st_size // 1024:5} KB -> {dst.stat().st_size // 1024:4} KB")
    if v.stem.startswith("talk_"):
        mp3 = AUDIO / (v.stem[5:] + ".mp3")
        ff("-i", v, "-vn", "-af", acut + "loudnorm=I=-14:TP=-1", "-ar", "44100", "-ac", "1", "-b:a", "128k", mp3)
        print(f"{'':22} voice -> audio/{mp3.name} ({mp3.stat().st_size // 1024} KB)")
for p in sorted(SRC.glob("*.png")):
    dst = OUT / (p.stem + ".jpg")
    ff("-i", p, "-vf", "scale=720:-2", "-q:v", "4", dst)
    print(f"{p.name:22} {p.stat().st_size // 1024:5} KB -> {dst.stat().st_size // 1024:4} KB")
print("done.")
