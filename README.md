# StudySlapper

**Keeps you and your lecture IN SYNC. Asian mum style 😎**

How many times have you sat through a lecture on Panopto, then caught yourself rewinding for the tenth time
because you keep zoning out? Our attention spans are fried.

So we built the StudySlapper: a helmet with an Asian mum on your forehead. She watches you watch the lecture.
Look away and you get shouted at and slapped. Because what better way to make you focus than being watched and
shouted at by an Asian mum?

**Meet her:** https://studyslapper.vercel.app. That link is just her face, as the phone on the helmet shows it; the
eye tracking, hand sensor, her voice and the slapping need the helmet and the laptop.

Built at Cam Hack. Setup and tuning: [docs/SETUP.md](docs/SETUP.md).

## What she does

| You | For | Mum |
|---|---|---|
| Look away from the lecture | 1.5 s | "What you doing, stupid?" / "Focus lah!" and a slap |
| Fall asleep | 1.5 s | "Wake up lah!" and two slaps |
| Look down and take notes | as long as you like | leaves you alone. She's proud |
| Look down but stop writing | 2 s | "You taking notes or wha?" and a slap |
| Lock in | 8 s | proud, and she dispenses a sweet |

"But what if I'm looking away because I'm taking notes?" That's the whole problem. To a webcam, asleep, reading
your notes and writing all look the same: head down, eyelids lowered. So there's a motion sensor on your
writing hand, and writing overrides the slap. Stop writing, and it doesn't.

## How it fits together

```mermaid
flowchart LR
    cam[Laptop webcam] --> eyes["eyes.py<br/>face mesh, head pose,<br/>gaze, eyelids"]
    xiao["XIAO nRF52840 Sense<br/>on the writing hand"] -. Bluetooth LE .-> hand["hand.py<br/>writing or not"]
    eyes --> logic["logic.py<br/>timers, cooldowns,<br/>focus streak"]
    hand --> logic
    logic --> brain["brain.py<br/>hub, 10 decisions/s"]
    brain -- WebSocket --> phone["Phone on the helmet<br/>mum's face and voice"]
    brain -- USB serial --> pico["Pico 2 W"]
    pico --> slap[Slap servo]
    pico --> treat[Sweet dispenser servo]
    brain -- WebSocket --> dash["Dashboard<br/>live view, calibration"]
```

Three processors, two wireless links and four programs in three languages:

| Part | Runs on | Language | File |
|---|---|---|---|
| Eye tracking, rules, hub, web server | Laptop | Python (asyncio + threads) | `eyes.py` `logic.py` `brain.py` `hand.py` |
| Mum's face and voice, dashboard | Phone / browser | JavaScript, Web Audio | `static/index.html` `static/dash.html` |
| Slap and dispenser servos | Raspberry Pi Pico 2 W | MicroPython | `firmware/studyslapper_pico/main.py` |
| Writing sensor | Seeed XIAO nRF52840 Sense | C++ (Arduino, BLE) | `firmware/studyslapper_xiao/` |
| Asset pipeline | Laptop | Python, ffmpeg, OpenCV | `optimize_assets.py` `match_frames.py` `face_frames.py` |

## The interesting problems

### 1. Where are you looking? Head pose plus eyes, not either alone

`eyes.py` runs MediaPipe's face landmarker on the webcam at 30 fps and takes three things from it: the 3D head
pose matrix (turned into real yaw and pitch angles), the eye blendshape scores (how far each eye is turned in,
out, up or down, and how shut it is), and the raw iris position inside the eye.

Head angle alone fails: people turn their head a little and their eyes a lot. Eye direction alone fails: turn
your head left and look back at the screen with your eyes, and you are still watching. So gaze is the sum:

```
looking sideways = head yaw + 40° × eye turn                    (triggers past 13°)
looking up       = −head pitch + 40° × (eyes up − eyes down)    (triggers past 8°)
looking down     = head pitch + eyes down, up to 6°              (triggers past 9°)
```

A head turn with the eyes going the same way adds up to "away". A head turn with the eyes coming back cancels
out. The same trick catches looking up over the top of the laptop while ignoring someone who just leans back.
The upward rule came from data: the hub logs every sensor reading to `debug_trace.csv`, and the recording
showed real "looking up" moved the head only 10 to 17 degrees, under the head-only threshold we started with.

### 2. Asleep, or looking down at your notes?

Lowered eyelids mean either. Out of the box the head decides: lids lowered with a level head is asleep, lids
lowered with the head tipped is looking down. That breaks for people who look down with only their eyes, so the
dashboard has two **Teach** buttons. Close your eyes for a few seconds, then look at your desk for a few
seconds. It stores the median of four features for each (eyelid score, eyes-down score, measured eye opening,
head pitch) and from then on classifies by scaled distance to whichever example is nearer. Two examples, no
training run, and it persists between sessions.

If the head tips so far that the camera loses the face entirely, it remembers the head was on its way down and
keeps calling it "down" instead of "left the room".

### 3. Everyone sits differently, and nobody sits still

Every threshold is a difference from your own pose, not an absolute number. The first two seconds of face after
start-up become "looking at the lecture" (it rejects the calibration and retries if your eyes were shut or your
head was turned). While you are on screen that baseline then slowly follows you as you slump over an hour,
with a clamp so it can never drift far enough to accept looking away as normal.

Noise is handled by voting, not by smoothing the picture: each flag is a vote over the last 0.8 s of frames,
turning on at 70% agreement and off below 30%. A few bad frames cannot start a timer and one good frame cannot
reset one. Blinks never fire anything.

### 4. Is the hand writing?

The XIAO is strapped to the back of the writing hand and streams its gyroscope 50 times a second over Bluetooth
LE. The firmware talks to the on-board LSM6DS3 motion sensor directly over I2C register writes (no driver
library), including setting the sensor's power pin to high drive so it starts reliably, and exposes the data as
a Nordic UART service with each reading packed to fit one 20-byte packet.

On the laptop, "writing" is hand jitter: the mean distance of each gyro reading from the average of the last
second. A still hand scores about 2, writing 15 to 60, waving 250+. Two five-second calibrations (hand still,
then writing) set the threshold at the geometric mean of the two, and anything above the waving ceiling is
ignored, so shaking your hand around does not count as taking notes.

### 5. Making a generated face feel alive on a phone

Mum is a set of generated video clips: silent mood loops and five lip-synced lines. Getting those to play like
one continuous person in a phone browser took more work than the hardware.

- **Lip sync that survives any speaker.** The voice is played through Web Audio and is the clock. Every video
  frame (`requestVideoFrameCallback`) is compared with the audio position, corrected for the measured output
  latency of that phone or Bluetooth speaker, and the clip's playback rate is nudged to close the gap. If the
  audio engine has been suspended, the line falls back to a plain audio element instead of going silent.
- **No visible cuts.** `match_frames.py` compares every frame of every clip and precomputes, for each moment of
  each clip, the look-alike frame to enter the next clip on. The page starts the new clip there and cross-fades
  only once the browser has really drawn its first frame, so there is never a blank or frozen moment.
- **No jump zooms.** In some clips she leans into the camera. `face_frames.py` measures her face position and
  size in every frame, and on each switch the incoming clip is scaled and shifted so her face lands exactly
  where it was, then eases back out, like her leaning back. At the cut her on-screen face size changes by under
  2%, where it used to jump by 28%.
- **Phones fight you.** Sound and video only unlock inside a real tap, engines get suspended behind your back,
  amplifiers power down after a few silent seconds and swallow short lines. The page pre-loads every clip into
  memory, plays an inaudible hiss to keep the audio path awake, reports its sound state to the dashboard so a
  silent phone is flagged before the demo, and re-unlocks on any touch.
- **The slap has a sound**, generated with ElevenLabs and scheduled to land when the servo arm does.

### 6. Rules you can test without the hardware

`logic.py` is pure: it takes booleans and a clock and returns events. That let us write `test_logic.py`, which
replays the whole demo script and the awkward cases (blinks, glances, writing with eyes down, drifting off
without quite being slapped, no camera) in milliseconds, with synthetic faces for the eye classifier.

The focus reward is deliberately hard to game: blinks and glances under a second are free, drifting off for
longer drains the streak three times faster than you earned it, a slap wipes it, and there is no credit while
mum is still telling you off or when the camera has no live picture.

### 7. Firmware that never blocks

The Pico runs one loop that reads commands, swings the slap arm and creeps the dispenser round, all on
timestamps with no `sleep` in the motion paths, so a slow dispenser turn never delays a slap. The dispenser
servo moves in sub-degree steps every 20 ms to turn gently, with the servo's real travel as a setting.

### 8. Built to survive a live demo

- The dashboard shows what every sensor believes, with the live number next to the threshold that triggers it.
- A floating always-on-top card (`python brain.py --overlay`) starts and stops it from on top of a full-screen
  lecture, re-calibrates to your pose on every start, and shows mum's mood, slaps, sweets and your focus streak.
- Every part can be faked or run alone (`--no-cam`, `--no-pico`, simulated inputs, fire-by-hand buttons).
- The hub detects a frozen camera and stops acting on a stale picture; a busy or stuck Pico can never stall the
  decision loop; lost Bluetooth and serial links reconnect by themselves.
- If the phone is reached through a public tunnel, a guard exposes only mum's page, never the webcam or controls.

<img src="docs/overlay.png" width="340" alt="The demo overlay in each state: paused, calibrating, watching, slap, sweet">

## Run it

```
pip install -r requirements.txt
python brain.py --no-pico          # eye tracking and mum, no hardware needed
python test_logic.py               # the rule tests
```

Dashboard at http://localhost:8080/dash, mum at the address it prints. Full hardware setup, wiring, calibration
and troubleshooting: [docs/SETUP.md](docs/SETUP.md).

## Hardware

- Raspberry Pi Pico 2 W, two hobby servos (slap arm, sweet dispenser)
- Seeed XIAO nRF52840 Sense on the writing hand
- A phone, a laptop with a webcam, and a helmet to hold it all

## Credits

Face tracking by [MediaPipe](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker). Mum's
face and video clips are AI-generated; she is not a real person. Slap sound generated with ElevenLabs.
