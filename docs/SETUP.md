# StudySlapper: setup, running and tuning

Everything you need to build and run it. For what it is and how it works, see the [README](../README.md).

One hub program on the laptop. Sensors send it what they see, it decides, the phone and servo react.

```
webcam ──► eyes.py ──┐                        ┌──► phone on helmet: mum video + voice
                     ├──► brain.py (logic.py) ┤
XIAO ─)))► hand.py ─┘         │              └──► Pico ──► servo slap / treat dispenser
(Bluetooth, writing hand)                         (USB wire)
                           /dash (live view, calibration, manual triggers)
```

## Files
| File | Job |
|---|---|
| `brain.py` | The hub. Web server + 10×/s decision loop |
| `logic.py` | The rules (timers, cooldown, which event fires) |
| `eyes.py` | Webcam → face found / looking away / head down / eyes closed |
| `hand.py` | Pico over USB → sends slap and treat commands; reads writing or not if a motion sensor is wired |
| `config.py` | Every threshold and timing |
| `firmware/studyslapper_pico/main.py` | MicroPython program for the Raspberry Pi Pico 2 W / 2 WH |
| `firmware/studyslapper_xiao/` | Arduino sketch for the XIAO nRF52840 Sense: the wireless writing sensor on your hand (Bluetooth) |
| `static/index.html` | Phone page (mum) |
| `static/dash.html` | Dashboard |
| `test_logic.py` | Replays the demo script against the rules |

## Setup (once)
1. `pip install -r requirements.txt`
2. `python fetch_assets.py` (mum stills, mood loops, lip-synced clips, face model), then `pip install imageio-ffmpeg` and `python optimize_assets.py` (small phone copies in `static/m/`, voice lines in `static/audio/`; the phone page uses these), then `python match_frames.py` and `python face_frames.py` (find look-alike frames and where her face is, so switches between clips don't jump or zoom)
3. Put MicroPython on the Pico 2 WH: hold **BOOTSEL** while plugging in USB, then drag the "Pico 2 W" `.uf2` from https://micropython.org/download/RPI_PICO2_W/ onto the `RP2350` drive that appears.
4. Copy the program on (close Thonny first, it holds the port):
   ```
   mpremote cp firmware/studyslapper_pico/main.py :main.py
   mpremote reset
   ```
5. Wire the servo: signal → **GP15** (pin 20), red → **VBUS** (pin 40, 5 V), brown → **GND** (pin 38).
   Tune `REST_ANGLE` / `HIT_ANGLE` at the top of `main.py`: the further apart, the harder the hit. Start with nobody's head in the way.
   No servo yet? The Pico's on-board LED lights during each slap.
6. Treat dispenser (optional): a second servo, signal → **GP14** (pin 19), power and ground shared with the slap servo. For each treat it creeps slowly through half a turn, then goes back to where it started.
   Set `TREAT_SERVO_RANGE` to how far your servo can turn (180, 270 or 360), then tune `TREAT_TURN_MS` (how slow), `TREAT_FROM` / `TREAT_TO` (which half of its travel it uses, in real degrees; swap them to reverse the direction) and `TREAT_BACK_MS` (how fast it goes back) at the top of `main.py`. Copy `main.py` to the Pico again after any change.
7. Writing detection: the **XIAO nRF52840 Sense**, strapped to the back of the writing hand, over Bluetooth.
   In the Arduino IDE (board package **Seeed nRF52 mbed-enabled Boards**, library **ArduinoBLE**) open `firmware/studyslapper_xiao/studyslapper_xiao.ino`, pick the board **XIAO nRF52840 Sense** and its port, and upload.
   Power it from USB or a 3.7 V LiPo on its battery pads, turn the laptop's Bluetooth on, and the hub finds it by itself (`[hand] hand sensor connected over Bluetooth`; the XIAO's blue LED lights). No pairing in Windows settings.
   No XIAO? Press **W** / **S** on the dashboard, or wire an **MPU6050** to the Pico (VCC → 3V3 OUT pin 36, GND → GND, SDA → GP4 pin 6, SCL → GP5 pin 7).

## Run
```
python brain.py
```
- Dashboard: http://localhost:8080/dash
- Phone: open the printed URL, tap once. Laptop on the phone's hotspot if venue Wi-Fi blocks it.
- For the demo: `python brain.py --overlay` starts paused and puts a small START / STOP button on top of everything, including a full-screen lecture. Press START: for three seconds look at the dot in the middle of the screen, then at your keyboard when the arrow appears. It learns both and goes live. Drag it by its status line; right-click closes it.
- Test one part at a time: `--no-cam`, `--no-pico`, `--no-bluetooth`, `--cam 1`, `--port COM5` (Windows) or `--port /dev/cu.usbmodemXXXX` (Mac)

## Test the eye tracking before the hardware exists
```
python brain.py --no-pico
```
The phone only ever shows mum (always a playing video) and plays her voice, plus a slap sound each time the servo swings (or would). With no Pico plugged in the motor is simulated on the dashboard: the **Output** panel shows `SLAP ×N` when the servo would fire.

Open the dashboard. The **Output** panel shows the line mum says and whether the motor would slap; the terminal prints the same. Press **W** / **S** on the dashboard to pretend you are writing / stopped. Open `http://localhost:8080` in a second tab to see and hear mum.

## Calibrate (30 s, on the dashboard)
1. Sit as you would for the lecture, look at it, press **Calibrate eyes**. (It also does this by itself on the first face it sees after every start, so start it while looking at the lecture.) The line under the webcam shows each live reading next to the value that triggers it.
2. (Needs the XIAO or another motion sensor.) Hand still on the desk → **Calibrate still**. Then write normally → **Calibrate writing**.
The hand one is saved to `calib.json` and reused. The eye one is redone every run; redo it if you move the laptop or your seat.

## Rules (`config.py`)
| Sensors say | For | Mum |
|---|---|---|
| Writing | any time | proud, never slaps |
| Locked in (eyes on lecture, or writing) | 8 s unbroken | proud, drops a sweet. Then a 10 s cooldown before the count starts again from 0 |
| Not writing, eyes on lecture | any time | neutral |
| Not writing, looking away or no face | 1.5 s | slap, "stupid" / "focus" |
| Not writing, head or eyes down | 2 s | slap, "taking notes or wha" |
| Not writing, eyes closed, head level | 1.5 s | slap, "wake up" |
After a slap: 4 s cooldown, then it can fire again.

Treat rules (`TREAT_*` in `config.py`): blinks and glances under 1 s don't touch the streak; drifting off for longer drains it three times as fast as you earned it; a slap wipes it; no camera means no treats. The dashboard shows the streak bar and has a **Test treat** button.

## If it misbehaves
- Slaps while you watch: press **Calibrate eyes** while looking at the lecture; then raise `LOOK_AWAY` / `GAZE_AWAY`. (The pose also re-centres by itself over ~10 s while you are on screen.)
- Sleeping not caught at all: lower `BLINK_CLOSED` (0.30 → 0.22). Glasses glare makes this harder.
- Asleep and looking down get mixed up: on the dashboard press **Teach: eyes closed**, close your eyes for 4 s, then **Teach: looking down** and look down at your desk for 4 s. It keeps your examples in `calib.json` and tells the two apart from them. **Forget** goes back to the simple rule (head level = asleep, head tipped down = looking down).
- Something misbehaved and you want to know why: `debug_trace.csv` holds the last 10 minutes of what the sensors saw (5 rows a second, with every event).
- Looking up over the laptop not caught: lower `LOOK_UP` (8 → 6). Caught while you watch: raise it. The dashboard shows the live "looking up" number.
- Looking sideways not caught: lower `LOOK_AWAY` (11 → 9). One side weaker than the other: `EYE_RIGHT_BOOST` (above 1 strengthens right, below 1 strengthens left), or raise `EYE_DEG` so small eye glances count for more. The dashboard shows the live "looking sideways" number.
- Looking down at the keyboard or desk not caught: press START on the overlay again and really look at your keyboard when the arrow shows (it learns the trigger from that look), or lower `LOOK_DOWN_DEG` (8 → 6). Caught while you read the bottom of the screen: raise it. The dashboard shows the live "looking down" number.
- Phone screen goes dark: the page keeps the screen on by itself and the dashboard's status line says `(screen kept on)` when that is working. If it says `SCREEN MAY SLEEP`, set the phone's auto-lock / screen timeout to Never for the demo, and keep it off low power mode (which overrides everything).
- Sound comes from the laptop's speakers by default (`LAPTOP_AUDIO = True` in `config.py`): auntie's lines and the slap sound play there and the phone stays silent. Turn the laptop's volume up. Set it to `False` to have the phone play them instead.
- No sound on the phone (only when `LAPTOP_AUDIO = False`): volume up, silent mode off, reload and tap again. The dashboard's status line says `SOUND ... tap the phone screen` when the phone has gone quiet on its own; one tap anywhere on mum fixes it.
- Writing not detected: check the XIAO's blue LED is on (laptop connected), recalibrate hand, or lower `WRITE_THRESHOLD`; strap the sensor tight to the back of the hand.
- Servo twitches or the Pico resets on a slap: servo is pulling too much from USB — add a capacitor (470 µF+) across servo 5V/GND, or power the servo separately with shared ground.
- Test slap does nothing: read the line under **Motor** on the dashboard. "Program is NOT answering" = `main.py` isn't on the Pico (step 4; close Thonny first). "Connected and answering" and the Pico's LED blinks on a slap = the code is fine, so it's the servo: signal on GP15, red on VBUS (5 V), brown on GND.
- Sensors dead on stage: dashboard → **Fire by hand**. Phone dead: long-press its screen for buttons.

Manual API: `/event/<name>?slap=N`, `/api/slap?n=1`, `/api/treat?n=1`, `/api/arm?on=0|1`, `/api/sim?away=1&writing=0`, `/api/sim?off=1`.
