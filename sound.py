"""Auntie's voice and the slap sound, played from the laptop's own speakers.

The phone on the helmet is hard to hear and its sound depends on the phone, the browser and the network. The
laptop is right there, so the hub plays the line itself the instant it decides to. Each line is mixed with its
slap sounds (timed to land when the servo arm does) into one clip, because Windows plays one sound at a time.
"""
import io
import subprocess
import sys
import threading
import wave
from pathlib import Path

import numpy as np

import config as C

AUDIO = Path(__file__).parent / "static" / "audio"
RATE = 44100
GAIN = 1.5              # louder than the files, as the phone page plays them; peaks are rounded off, not clipped
SLAP_EVERY = 0.77       # each further slap follows this much later (there and back on the Pico)

_clips, _mixes = {}, {}
ready = False


def _decode(path):
    import imageio_ffmpeg
    raw = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def load():
    """Decode every line once at start-up. Returns False (and says why) if the laptop can't play them."""
    global ready
    try:
        for f in AUDIO.glob("*.mp3"):
            _clips[f.stem] = _decode(f)
        ready = "slap" in _clips and len(_clips) > 1
        if not ready:
            print("[sound] no voice files found in static/audio: the phone will play the sound instead")
    except Exception as e:
        print(f"[sound] can't play from the laptop ({e}): the phone will play the sound instead.  pip install imageio-ffmpeg")
        ready = False
    return ready


def mix(line, slaps):
    """One clip: the voice line (if any) with `slaps` slap sounds laid over it at the moments the arm lands."""
    key = (line, slaps)
    if key not in _mixes:
        voice = _clips.get(line, np.zeros(0, np.float32))
        slap = _clips["slap"]
        # the smack itself sits 120 ms into the slap sound, and the laptop takes a moment to start playing, so by
        # default the slap sound starts at the very beginning of the clip (see SLAP_SOUND_AT in config.py)
        starts = [int((max(0.0, C.SLAP_SOUND_AT) + i * SLAP_EVERY) * RATE) for i in range(min(slaps, 5))]
        out = np.zeros(max([len(voice)] + [s + len(slap) for s in starts]) + RATE // 10, np.float32)
        out[:len(voice)] += voice
        for s in starts:
            out[s:s + len(slap)] += slap
        out = np.tanh(out * GAIN)                        # loud, with peaks rounded off
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
            w.writeframes((out * 32767).astype(np.int16).tobytes())
        _mixes[key] = buf.getvalue()
    return _mixes[key]


def _play(data):
    try:
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(data, winsound.SND_MEMORY)            # a newer sound cuts an older one off
        else:
            player = ["afplay"] if sys.platform == "darwin" else ["aplay", "-q"]
            tmp = Path(__file__).parent / ".line.wav"
            tmp.write_bytes(data)
            subprocess.run(player + [str(tmp)], capture_output=True)
    except Exception as e:
        print(f"[sound] could not play ({e})")


def play(line=None, slaps=0):
    """Say a line and/or slap, now. Returns at once; the sound plays in the background."""
    if not ready or (line not in _clips and not slaps):
        return False
    threading.Thread(target=_play, args=(mix(line, slaps),), daemon=True).start()
    return True
