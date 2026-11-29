"""Measures where mum's face is, and how big, in every frame of every phone clip -> static/m/face.json.
The phone page uses it when it switches clips: the new clip starts lined up with her face as it was in the old
one and eases back to normal, so a switch never looks like a sudden zoom or a cut.
Run after optimize_assets.py:   python face_frames.py"""
import json
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mpp
from mediapipe.tasks.python import vision

HERE = Path(__file__).parent
M = HERE / "static" / "m"
finder = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
    base_options=mpp.BaseOptions(model_asset_path=str(HERE / "face_landmarker.task")), num_faces=1))

out = {}
for clip in sorted(M.glob("*.mp4")):
    cap = cv2.VideoCapture(str(clip))
    fps, rows, last = cap.get(cv2.CAP_PROP_FPS) or 24, [], None
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        h, w = frame.shape[:2]
        found = finder.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))).face_landmarks
        if found:
            p = found[0]
            left, right, chin = (np.array([p[i].x * w, p[i].y * h]) for i in (33, 263, 152))
            eyes = (left + right) / 2
            # size = eye line to chin (as a share of the picture's height), place = the point between the eyes
            last = [round(float(np.linalg.norm(chin - eyes)) / h, 4), round(float(eyes[0]) / w, 4), round(float(eyes[1]) / h, 4)]
        rows.append(last)
    first = next((r for r in rows if r), [0.32, 0.5, 0.35])
    out[clip.stem] = {"fps": round(fps, 3), "f": [r or first for r in rows]}
    sizes = [r[0] for r in out[clip.stem]["f"]]
    print(f"{clip.stem:14} {len(rows):3} frames, face size {min(sizes):.3f} to {max(sizes):.3f}")
(M / "face.json").write_text(json.dumps(out, separators=(",", ":")))
print("wrote", M / "face.json")
