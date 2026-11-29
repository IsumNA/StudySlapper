"""Auntie's voice and the slap sound, played from the laptop's own speakers.

The phone on the helmet is hard to hear and its sound depends on the phone, the browser and the network. The
laptop is right there, so the hub plays the line itself the instant it decides to.

Speed matters: the slap sound has to land with the servo arm. The sound card is opened once at start-up and kept
running, and each line is mixed straight into it, so a sound starts within a few hundredths of a second. (Windows'
simple "play this file" call takes over a quarter of a second to get going, which made the slap sound late; it is
kept only as a fallback.)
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
_stream, _playing, _lock = None, [], threading.Lock()      # the open sound card, and the clips sounding right now
ready = False
latency = None          # seconds between asking for a sound and hearing it, as the sound card reports it


def _decode(path):
    import imageio_ffmpeg
    raw = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def _trim(clip, quiet=0.05):
    """Cut the silence off the front of a clip, so the sound starts the moment it is asked for."""
    loud = np.flatnonzero(np.abs(clip) > quiet * np.abs(clip).max())
    return clip[max(0, int(loud[0]) - RATE // 200):] if len(loud) else clip


def _feed(out, frames, _time, _status):
    """Called by the sound card a few hundred times a second: hand it the next slice of whatever is playing."""
    out.fill(0)
    with _lock:
        for clip in _playing[:]:
            n = min(frames, len(clip[0]) - clip[1])
            out[:n, 0] += clip[0][clip[1]:clip[1] + n]
            clip[1] += n
            if clip[1] >= len(clip[0]):
                _playing.remove(clip)


def _open():
    global _stream, latency
    import sounddevice as sd
    _stream = sd.OutputStream(samplerate=RATE, channels=1, dtype="float32", latency="low", callback=_feed)
    _stream.start()
    latency = float(_stream.latency)


def load():
    """Decode every line once and open the sound card. Returns False (and says why) if the laptop can't play them."""
    global ready
    try:
        for f in AUDIO.glob("*.mp3"):
            _clips[f.stem] = _trim(_decode(f))
        ready = "slap" in _clips and len(_clips) > 1
        if not ready:
            print("[sound] no voice files found in static/audio: the phone will play the sound instead")
            return False
    except Exception as e:
        print(f"[sound] can't play from the laptop ({e}): the phone will play the sound instead.  pip install imageio-ffmpeg")
        ready = False
        return False
    try:
        _open()
    except Exception as e:
        print(f"[sound] fast playback isn't available ({e}); using the slower Windows player.  pip install sounddevice")
    return ready


def mix(line, slaps):
    """One clip: the voice line (if any) with `slaps` slap sounds laid over it at the moments the arm lands."""
    key = (line, slaps)
    if key not in _mixes:
        voice = _clips.get(line, np.zeros(0, np.float32))
        slap = _clips["slap"]
        # the slap sound starts at the very beginning of the clip by default (see SLAP_SOUND_AT in config.py)
        starts = [int((max(0.0, C.SLAP_SOUND_AT) + i * SLAP_EVERY) * RATE) for i in range(min(slaps, 5))]
        out = np.zeros(max([len(voice)] + [s + len(slap) for s in starts]) + RATE // 10, np.float32)
        out[:len(voice)] += voice
        for s in starts:
            out[s:s + len(slap)] += slap
        _mixes[key] = np.tanh(out * GAIN).astype(np.float32)        # loud, with peaks rounded off
    return _mixes[key]


def _wav(clip):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((clip * 32767).astype(np.int16).tobytes())
    return buf.getvalue()


def _play_slow(clip):
    try:
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(_wav(clip), winsound.SND_MEMORY)      # a newer sound cuts an older one off
        else:
            player = ["afplay"] if sys.platform == "darwin" else ["aplay", "-q"]
            tmp = Path(__file__).parent / ".line.wav"
            tmp.write_bytes(_wav(clip))
            subprocess.run(player + [str(tmp)], capture_output=True)
    except Exception as e:
        print(f"[sound] could not play ({e})")


def play(line=None, slaps=0):
    """Say a line and/or slap, now. Returns at once; the sound plays in the background."""
    global _stream
    if not ready or (line not in _clips and not slaps):
        return False
    clip = mix(line, slaps)
    if _stream is not None:
        try:
            if not _stream.active:                       # the sound card went away (headphones pulled?): open it again
                _stream.close()
                _open()
            with _lock:
                if line in _clips:                       # a new line cuts off the one she was saying; slaps just add
                    _playing.clear()
                _playing.append([clip, 0])
            return True
        except Exception as e:
            print(f"[sound] fast playback failed ({e}); using the slower player")
            _stream = None
    threading.Thread(target=_play_slow, args=(clip,), daemon=True).start()
    return True
