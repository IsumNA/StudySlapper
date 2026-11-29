"""Works out where to enter each mood loop so a switch between clips lands on a look-alike frame.
Run after optimize_assets.py:   python match_frames.py     (writes static/m/match.json, read by the phone page)

end[talk][mood]     = second of `mood` that looks most like the last frame of the talk clip
mood[a][b][i]       = second of `b` that looks most like frame i of `a`
"""
import json
from pathlib import Path

import cv2
import numpy as np

M = Path(__file__).parent / "static" / "m"
clips, fps = {}, 24.0
for p in sorted(M.glob("*.mp4")):
    cap = cv2.VideoCapture(str(p))
    fps = cap.get(cv2.CAP_PROP_FPS) or fps
    frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(cv2.resize(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), (72, 128)).astype(np.float32).ravel())
    clips[p.stem] = np.stack(frames)

moods = [n for n in clips if not n.startswith("talk_")]
talks = [n for n in clips if n.startswith("talk_")]


def best(frame, loop):
    """(index, difference) of the frame in `loop` closest to `frame`."""
    d = np.abs(loop - frame).mean(axis=1)
    i = int(d.argmin())
    return i, float(d[i])


out = {"fps": fps, "end": {}, "mood": {}}
for t in talks:
    out["end"][t] = {}
    for m in moods:
        i, d = best(clips[t][-1], clips[m])
        out["end"][t][m] = round(i / fps, 3)
        print(f"{t:12} -> {m:12} enter at {i / fps:4.2f}s  difference {d:4.1f} (was {np.abs(clips[m][0] - clips[t][-1]).mean():4.1f} from the start)")
for a in moods:
    out["mood"][a] = {}
    for b in moods:
        if a != b:
            hits = [best(f, clips[b]) for f in clips[a]]
            out["mood"][a][b] = [round(i / fps, 3) for i, _ in hits]
            print(f"{a:12} -> {b:12} average difference {np.mean([d for _, d in hits]):4.1f} (was {np.abs(clips[b][0] - clips[a]).mean():4.1f})")
(M / "match.json").write_text(json.dumps(out, separators=(",", ":")))
print("wrote", M / "match.json")
