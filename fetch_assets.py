"""Downloads mum's faces, mood loops, lip-synced clips and the face-tracking model.
Works on Windows, macOS and Linux:   python fetch_assets.py"""
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
FACES = HERE / "static" / "faces"
BASE = "https://d8j0ntlcm91z4.cloudfront.net/user_3H1AKeN5BX8JpeLewYaJtJHNDDm/"
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"

FILES = {
    "neutral.png": "hf_20261128_124438_15bd824f-97d4-4222-a510-d662c801cacc.png",
    "angry.png": "hf_20261128_124610_0268da95-bf73-437e-b265-f4830c44760e.png",
    "suspicious.png": "hf_20261128_124655_535e4337-75f9-4af5-970a-74e1cea6f0b3.png",
    "shouting.png": "hf_20261128_124610_d2d230ad-8001-475c-83b3-d748a8e385d9.png",
    "disappointed.png": "hf_20261128_124610_0cfae982-b8a8-45c0-8468-57ca5020e5d7.png",
    "proud.png": "hf_20261128_124609_a9f55d78-4437-4d40-b22e-05646388115a.png",
    "neutral.mp4": "hf_20261128_124816_fbb4063c-fa8e-4d36-8ec8-422273b9b0bd.mp4",
    "angry.mp4": "hf_20261128_124816_6d310eca-a578-4dcf-99b3-5f753e9f4c3a.mp4",
    "suspicious.mp4": "hf_20261128_124816_706ca033-d2aa-48aa-abc3-c3ff4e0d0bdf.mp4",
    "shouting.mp4": "hf_20261128_125237_e24a9029-dec7-42a8-b0ae-dcf7dbb57570.mp4",
    "disappointed.mp4": "hf_20261128_125237_52d98072-c313-456e-9a75-8195ce18d9d0.mp4",
    "proud.mp4": "hf_20261128_125630_91cffd31-56ef-4f17-8864-79bb69c0d723.mp4",
    "talk_stupid.mp4": "hf_20261128_135037_99714832-87fd-4565-a2e3-71ad41c573c8.mp4",
    "talk_focus.mp4": "hf_20261128_135037_b004bde9-f4a1-4675-8f40-4205a2ad12c8.mp4",
    "talk_lockin.mp4": "hf_20261128_135157_a5a6b48c-2b2e-4dd0-bb93-d2c6d6c822e5.mp4",
    "talk_notes.mp4": "hf_20261128_135158_5fbf0c44-f7a9-4b46-9572-952690336dff.mp4",
    "talk_wakeup.mp4": "hf_20261128_135322_7a898c09-5e2a-494b-b1b8-ddff69774306.mp4",
}


def get(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        dest.write_bytes(r.read())
    print(f"ok  {dest.name}  ({dest.stat().st_size // 1024} KB)")


FACES.mkdir(parents=True, exist_ok=True)
(HERE / "static" / "audio").mkdir(exist_ok=True)
failed = []
for name, remote in FILES.items():
    try:
        get(BASE + remote, FACES / name)
    except Exception as e:
        failed.append(name)
        print(f"FAILED  {name}: {e}")
try:
    get(MODEL_URL, HERE / "face_landmarker.task")
except Exception as e:
    failed.append("face_landmarker.task")
    print(f"FAILED  face model: {e}")
print("done." if not failed else f"{len(failed)} failed: {', '.join(failed)}")
sys.exit(1 if failed else 0)
