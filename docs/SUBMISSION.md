# StudySlapper: submission write-up

Ready to paste into the submission form. Sections follow the usual Devpost fields.

**Tagline:** An Asian mum that lives on your forehead and slaps you when you zone out of a lecture.

**Links:** Repo: https://github.com/IsumNA/StudySlapper · Try mum: https://studyslapper.vercel.app

## Inspiration

You are watching a lecture. Next thing you know five minutes have gone and you are completely out of sync. We
all know the feeling, and we all know the one person who would never have let it happen. So we put her on a
helmet.

## What it does

You wear the helmet. A phone on the front is mum's face, a servo arm is her hand, and a second servo is a sweet
dispenser.

- Look away from the lecture for 1.5 s: "What you doing, stupid?" and a slap.
- Look down without writing for 2 s: "You taking notes or wha?" and a slap.
- Close your eyes for 1.5 s: "Wake up lah!" and two slaps.
- Look down and actually write: she is proud, and never slaps.
- Stay locked in for 8 s: she is proud and the dispenser gives you a sweet.

A laptop webcam tracks your head, eyes and eyelids. A sensor strapped to your writing hand tells real
note-taking from just staring at your desk.

## How we built it

Three processors, two wireless links, four programs in three languages.

- **Laptop (Python):** MediaPipe face landmarks at 30 fps give a 3D head pose, eye-direction scores and iris
  position. We combine head turn and eye turn into one gaze angle, compare everything against the wearer's own
  calibrated pose, and vote over a 0.8 s window so noise cannot trigger a slap. A pure rules engine turns that
  into events ten times a second and an asyncio hub sends them out over WebSockets and USB serial.
- **Writing hand (C++ on a XIAO nRF52840 Sense):** reads the on-board motion sensor over raw I2C and streams
  the gyroscope at 50 Hz over Bluetooth LE. The laptop scores hand jitter and calibrates a personal threshold
  between "still" and "writing".
- **Helmet (MicroPython on a Pico 2 W):** a non-blocking loop that swings the slap servo and creeps the
  dispenser servo round slowly, so neither ever delays the other.
- **Mum (JavaScript in the phone's browser):** generated video loops and lip-synced lines, with the voice
  played through Web Audio as the master clock and each video frame nudged to stay in sync with it.

## Challenges we ran into

- **Asleep, reading notes and writing all look identical to a webcam.** Head down, eyelids lowered. We split
  them with the hand sensor, with head pitch, and with a two-example "teach it" classifier for people who look
  down using only their eyes.
- **Eyes versus head.** Head angle alone missed glances; eye direction alone punished people who turned their
  head but kept watching. Adding the two fixed both. We found the right thresholds by logging every reading to
  a trace file and reading back the moments it got wrong.
- **Phones do not want to play video and sound on command.** Autoplay locks, suspended audio engines, speakers
  that go to sleep and swallow a one-second line, and lip sync that drifts differently on every device.
- **Generated clips do not cut together.** We precompute look-alike frames between every pair of clips, and
  measure her face in every frame so each switch lines her up and eases out, with no jump cuts or sudden zooms.
- **Hardware at 2 a.m.** A servo with more travel than we assumed, two boards fighting over which serial port
  is which, and a motion sensor that needs its power pin driven hard before it will start.

## Accomplishments that we're proud of

- It tells note-taking from zoning out, which was the open question in our original plan.
- It calibrates itself to whoever sits down in two seconds, and keeps adapting as they slump.
- The rules are covered by tests that replay the whole demo without any hardware.
- Every sensor can be faked and every action fired by hand, so the demo survives a dead part.
- Mum holds a conversation's worth of timing: her lips match her voice and the slap sound lands with the arm.

## What we learned

Sensor fusion beats a better single sensor. Calibrating to the person beats tuning a global threshold.
Recording what the sensors saw is faster than guessing why something misfired. And browsers on phones are the
hardest embedded platform in the project.

## What's next

Run the eye tracking on the phone so the laptop is not needed, read the lecture audio to know when notes are
worth taking, and a gentler arm for long lectures.

## Built with

Python, asyncio, aiohttp, MediaPipe, OpenCV, Bluetooth LE (bleak, ArduinoBLE), MicroPython, Raspberry Pi Pico
2 W, Seeed XIAO nRF52840 Sense, JavaScript, Web Audio, WebSockets, ffmpeg, ElevenLabs, Vercel.

## How it meets the judging criteria

Cam Hack's published criteria in 2024 and 2025 were Concept, Creativity, Execution and Presentation.

- **Concept:** one sentence anyone gets, about a problem every student has.
- **Creativity:** a wearable with a face, a hand and a reward, and an honest attempt at the hard version of the
  problem (are you really taking notes?) instead of "eyes off screen = bad".
- **Execution:** computer vision, an IMU wearable over Bluetooth, two microcontrollers, real-time rules with
  tests, and a synced audio-video character in a phone browser, all working together end to end.
- **Presentation:** the demo is the story. Zone out, get slapped. Take notes, get left alone. Lock in, get a
  sweet. A public link lets judges meet mum themselves.
