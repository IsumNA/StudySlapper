"""Laptop webcam eye tracker (MediaPipe Face Landmarker).
Answers four yes/no questions: is there a face, is it looking away, is the head down, are the eyes closed.

What it measures each frame:
  yaw, pitch  real head angles in degrees, from the model's 3D head pose (pitch grows as the head tips down)
  blink       0..1 how shut the eyelids are      (model's eyeBlink score)
  look_down   0..1 how far the eyes point down   (model's eyeLookDown score)
  gaze        where the iris sits sideways inside the eye (0.5 = centred)
  ear         how open the eyes are, measured on the picture (eyelid gap / eye width)
  side        -1..1 how far the eyes are turned left/right (model's eyeLookIn/Out scores)
  up          0..1 how far the eyes point up        (model's eyeLookUp score)
Everything is compared with your own "looking at the lecture" pose, re-measured at every start."""
import json
import math
import threading
import time
from collections import deque
from pathlib import Path

import config as C

CALIB = Path(__file__).parent / "calib.json"
MODEL = Path(__file__).parent / "face_landmarker.task"
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"

# Face Mesh point numbers
NOSE, TOP, CHIN, SIDE_A, SIDE_B = 1, 10, 152, 234, 454
EYES = [  # corner, corner, upper lid, lower lid, iris centre
    (33, 133, 159, 145, 468),
    (362, 263, 386, 374, 473),
]


def features(p):
    """p[i] = (x, y) of mesh point i. Returns head yaw, head pitch, iris position, eye opening."""
    w = (p[SIDE_B][0] - p[SIDE_A][0]) or 1e-6
    h = (p[CHIN][1] - p[TOP][1]) or 1e-6
    yaw = (p[NOSE][0] - p[SIDE_A][0]) / w - 0.5      # 0 = facing camera
    pitch = (p[NOSE][1] - p[TOP][1]) / h             # grows as the head tips down
    gaze = ear = 0.0
    for a, b, up, lo, iris in EYES:
        ew = (p[b][0] - p[a][0]) or 1e-6
        gaze += (p[iris][0] - p[a][0]) / ew / 2      # 0.5 = iris centred
        ear += math.dist(p[up], p[lo]) / abs(math.dist(p[a], p[b]) or 1e-6) / 2
    return {"yaw": yaw, "pitch": pitch, "gaze": gaze, "ear": ear}


def head_angles(m):
    """4x4 head pose matrix -> (yaw, pitch) in degrees. Pitch is positive when the head tips down."""
    x, y, z = m[0][2], m[1][2], m[2][2]              # the direction the face points
    return math.degrees(math.atan2(x, z)), math.degrees(math.asin(max(-1.0, min(1.0, -y))))


# what tells shut eyes from eyes looking down, and how big a difference in each matters
TEACH_SCALE = {"blink": 0.15, "look_down": 0.15, "ear": 0.04, "pitch": 6.0}


def nearer_closed(d, taught):
    """True if this reading is more like the taught 'eyes closed' example than the taught 'looking down' one."""
    dist = lambda kind: sum(((d[k] - taught[kind][k]) / s) ** 2 for k, s in TEACH_SCALE.items())
    return dist("closed") < dist("down")


def down_score(d):
    """How far down she is looking, in degrees: head tip + eyes dropping + eyelids lowering (d = changes from the
    calibrated pose). A glance at the keyboard is mostly eyes and lids with only a degree or two of head, so the head
    angle alone misses it - and with the helmet on the head angle is the least trustworthy of the three."""
    eyes = C.EYE_DEG_DOWN * max(0.0, d["look_down"]) + C.LID_DEG_DOWN * max(0.0, d["blink"])
    return max(d["pitch"], -C.PITCH_FLOOR) + min(C.EYE_DOWN_MAX, eyes)


def classify(f, base, taught=None, down_at=None):
    d = {k: f[k] - base[k] for k in f}
    looking_down = down_score(d) > (down_at or C.LOOK_DOWN_DEG)
    # eyes shut: the model's eyelid score, backed up by how far the eye opening measured on the picture has collapsed
    shut = d["blink"] > C.BLINK_CLOSED or d["blink"] + C.EAR_WEIGHT * max(0.0, -d["ear"]) > C.SHUT_SCORE
    if taught and "closed" in taught and "down" in taught:
        lids = shut or d["blink"] > C.BLINK_LOWERED       # eyelids lowered: asleep, or just looking down at the desk
        closed = lids and nearer_closed(d, taught)        # you showed it both: go by which one this looks like
        down = (looking_down or lids) and not closed
    else:
        closed = shut and d["pitch"] < C.NOD_DEG          # shut, head level = asleep
        down = looking_down and not closed
    # where the eyes point can only be trusted while they are properly open
    blind = closed or down or d["blink"] > C.EYES_UNSURE_LIDS or -d["ear"] > C.EYES_UNSURE_EAR
    if blind:                            # eyes can't be read: go by the head alone
        side = abs(d["yaw"]) > C.YAW_AWAY
    else:
        # Where she is looking = head turn + eye turn. A small head turn with the eyes going the same way is
        # looking away; a head turn with the eyes coming back to the screen is not.
        # (Eyes to the right are read weaker than eyes to the left, so they are scaled up - but not when the head
        # is turned the other way, where the eyes coming back to the screen must still cancel the head turn.)
        eye = C.EYE_DEG * d["side"] * (C.EYE_RIGHT_BOOST if d["side"] > 0 and d["yaw"] > -2 else 1.0)
        side = (abs(d["yaw"] + eye) > C.LOOK_AWAY or abs(d["yaw"]) > C.YAW_MAX
                or abs(d["gaze"]) > C.GAZE_AWAY)
    if blind:
        up = d["pitch"] < -C.PITCH_UP
    else:
        # same idea upwards: head tipped back + eyes up = looking over the laptop; head back but eyes down on the screen is fine
        up = -d["pitch"] + C.EYE_DEG_UP * (d["up"] - d["look_down"]) > C.LOOK_UP
    away = side or up
    return {"closed": closed, "down": down, "away": away}


class Eyes:
    def __init__(self, cam=0, enabled=True):
        self.cam, self.enabled = cam, enabled
        self.running = False
        self._frame_t = 0.0              # when the last webcam frame was analysed
        self.face = False
        self.f = {"yaw": 0.0, "pitch": 0.0, "gaze": 0.5, "side": 0.0, "up": 0.0, "blink": 0.0, "look_down": 0.0, "ear": 0.3}
        self._votes = {k: deque() for k in ("closed", "down", "away")}   # recent (time, yes/no) per flag
        self._base0 = None               # the pose as calibrated; self.base drifts from it as you shift in your seat
        self._adapt_t = 0.0
        self._lost_down = False          # face vanished while the head was going down
        self.flags = {"closed": False, "down": False, "away": False}
        self.sim = None                  # dashboard override: dict of flags or None
        self.base = None
        self.jpeg = None
        self.fps = 0.0
        self._cal = None                 # (end_time, samples)
        self._cal_tries, self._cal_best, self._cal_retries = 0, None, 2      # retries of a shaky calibration, and the steadiest attempt so far
        self._teach = None               # (kind, start_time, end_time, samples): learning 'closed' or 'down'
        self._down_cal = None            # (start_time, end_time, scores): learning how far down the keyboard is
        self.down_at = None              # this wearer's own "looking down" trigger, in degrees (None = the standard one)
        self.taught = {}                 # {"closed": {...}, "down": {...}} your own examples, kept in calib.json
        try:
            self.taught = json.loads(CALIB.read_text()).get("eyes_taught", {})
        except Exception:
            pass
        # no saved pose is loaded: it goes stale the moment the laptop, seat or person changes.
        # The first 2 s of face after start become the "on screen" pose (or press Calibrate eyes).
        if enabled:
            threading.Thread(target=self._run, daemon=True).start()

    def calibrate(self, seconds=1.5, again=False, retries=2):
        """Look at the lecture normally for `seconds`; that pose becomes 'on screen'.
        retries = how many times it may measure again if you were moving (0 = take the first look, for a fixed-length start)."""
        if not again:
            self._cal_tries, self._cal_best, self._cal_retries = 0, None, retries
            self.down_at = None          # a new pose: the learnt "looking down" number belonged to the old one
        self._cal = (time.time() + seconds, [])

    def teach(self, kind, wait=1.0, seconds=2.5):
        """kind = 'closed' or 'down'. Press, do it, hold it: the readings from `wait` to `wait + seconds` are kept."""
        now = time.time()
        self._teach = (kind, now + wait, now + wait + seconds, [])

    def learn_down(self, wait=0.8, seconds=1.5):
        """Look down at your keyboard: how far down that reads becomes your own "looking down" trigger."""
        now = time.time()
        self._down_cal = (now + wait, now + wait + seconds, [])

    def _finish_down(self):
        _, _, s = self._down_cal
        self._down_cal = None
        if len(s) < 5:
            print("[eyes] could not learn your look down: no face seen. Using the standard setting")
            return
        typical = sorted(s)[len(s) // 2]
        if typical < 6:                  # that wasn't a look down (or the camera can't see one): keep the standard number
            print(f"[eyes] that look down only read {typical:.0f} degrees; using the standard setting ({C.LOOK_DOWN_DEG:.0f})")
            self.down_at = None
            return
        self.down_at = max(5.0, min(11.0, 0.55 * typical))       # a bit over half way there counts
        print(f"[eyes] your look down reads {typical:.0f} degrees: anything past {self.down_at:.1f} now counts as looking down")

    def forget(self):
        self.taught = {}
        self._save(eyes_taught={})

    def _save(self, **values):
        d = json.loads(CALIB.read_text()) if CALIB.exists() else {}
        d.update(values)
        CALIB.write_text(json.dumps(d, indent=1))

    def _finish_teach(self):
        kind, _, _, s = self._teach
        self._teach = None
        if len(s) < 5:
            print(f"[eyes] could not learn '{kind}': no face seen")
            return
        self.taught[kind] = {k: sorted(x[k] for x in s)[len(s) // 2] for k in TEACH_SCALE}
        self._save(eyes_taught=self.taught)
        print(f"[eyes] learnt '{kind}'", {k: round(v, 2) for k, v in self.taught[kind].items()})

    def inputs(self):
        if (self._teach or self._down_cal) and self.sim is None:     # showing it an example: nothing you do right now counts
            return {"face": True, "closed": False, "down": False, "away": False, "live": False}
        if self.sim is not None:
            return {"face": True, "closed": False, "down": False, "away": False, **self.sim}
        if not self.running or self.stalled:  # no camera, or it froze: never act on nothing or on a stale picture.
            return {"face": True, "closed": False, "down": False, "away": False, "live": False}   # "live" False = no treats either
        if not self.face:
            if self._lost_down:          # head tipped so far down the camera lost the face: still "down"
                return {"face": True, "closed": False, "down": True, "away": False}
            return {"face": False, "closed": False, "down": False, "away": C.NO_FACE_IS_AWAY}
        return {"face": True, **self.flags}

    @property
    def stalled(self):
        return self.running and time.time() - self._frame_t > 1.0

    def _finish_cal(self):
        _, s = self._cal
        self._cal = None
        if len(s) < 5:
            return
        base = {k: sorted(x[k] for x in s)[len(s) // 2] for k in s[0]}
        # The pose should be one steady look with the eyes open. If the head or eyes travelled a long way during it
        # (still turning back from pressing a button, say), or the eyes were shut, try again - but only twice. After
        # that the steadiest attempt is used, so calibration always finishes within a few seconds. Nothing here
        # judges *where* you were looking: with the screen below the webcam, eyes on the lecture read as "looking
        # down" to the camera, and refusing that left some people uncalibrated for a minute and a half.
        spread = lambda k: (lambda v: v[int(len(v) * 0.9)] - v[int(len(v) * 0.1)])(sorted(x[k] for x in s))
        shaky = spread("yaw") / 12 + spread("pitch") / 14 + spread("side") / 0.45 + (3 if base["blink"] > 0.6 else 0) + (3 if abs(base["yaw"]) > 35 else 0)
        if self._cal_best is None or shaky < self._cal_best[0]:
            self._cal_best = (shaky, base)
        bad = spread("yaw") > 12 or spread("pitch") > 14 or spread("side") > 0.45 or base["blink"] > 0.6 or abs(base["yaw"]) > 35
        if bad and self._cal_tries < self._cal_retries:
            self._cal_tries += 1
            print("[eyes] that look wasn't steady (moving, or eyes shut); measuring once more - keep looking at the lecture")
            self.calibrate(again=True)                   # (keeps the same number of retries)
            return
        base = self._cal_best[1]
        self._cal_tries, self._cal_best = 0, None
        self.base, self._base0 = base, dict(base)
        d = json.loads(CALIB.read_text()) if CALIB.exists() else {}
        d["eyes_base"] = self.base        # kept for reference only
        CALIB.write_text(json.dumps(d, indent=1))
        print("[eyes] calibrated", {k: round(v, 3) for k, v in self.base.items()})

    def _run(self):
        import cv2
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision
        import sys
        # Windows: the DirectShow backend opens the webcam in ~1 s instead of ~10 s
        cap = cv2.VideoCapture(self.cam, cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(self.cam)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        if not cap.isOpened():
            print(f"[eyes] cannot open camera {self.cam}")
            return
        if not MODEL.exists():
            import urllib.request
            print("[eyes] downloading face model (3.6 MB)…")
            urllib.request.urlretrieve(MODEL_URL, MODEL)
        mesh = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(MODEL)),
            running_mode=vision.RunningMode.VIDEO, num_faces=1,
            output_face_blendshapes=True, output_facial_transformation_matrixes=True))
        t0 = time.monotonic()
        self.running = True
        print(f"[eyes] camera {self.cam} running")
        last, n, bad_since = time.time(), 0, None
        self._frame_t = time.time()
        while True:
            ok, frame = cap.read()
            if not ok:
                bad_since = bad_since or time.time()
                if time.time() - bad_since > 3:              # camera stopped delivering: open it again
                    print(f"[eyes] camera {self.cam} stopped sending pictures; reopening it")
                    cap.release()
                    time.sleep(0.5)
                    cap = cv2.VideoCapture(self.cam, cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(self.cam)
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                    bad_since = None
                time.sleep(0.05)
                continue
            bad_since = None
            frame = cv2.flip(frame, 1)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            res = mesh.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb),
                                        int((time.monotonic() - t0) * 1000))
            H, W = frame.shape[:2]
            self._frame_t = time.time()
            if res.face_landmarks:
                lm = res.face_landmarks[0]
                p = [(q.x * W, q.y * H) for q in lm]
                bs = {c.category_name: c.score for c in res.face_blendshapes[0]}
                yaw, pitch = head_angles(res.facial_transformation_matrixes[0])
                geo = features(p)
                raw = {"yaw": yaw, "pitch": pitch, "gaze": geo["gaze"], "ear": geo["ear"],
                       "side": (bs["eyeLookOutLeft"] + bs["eyeLookInRight"] - bs["eyeLookInLeft"] - bs["eyeLookOutRight"]) / 2,
                       "up": (bs["eyeLookUpLeft"] + bs["eyeLookUpRight"]) / 2,
                       "blink": (bs["eyeBlinkLeft"] + bs["eyeBlinkRight"]) / 2,
                       "look_down": (bs["eyeLookDownLeft"] + bs["eyeLookDownRight"]) / 2}
                a = 0.6 if self.face else 1.0            # light smoothing
                self.f = {k: a * raw[k] + (1 - a) * self.f[k] for k in raw}
                self.face = True
                if self.base is None and self._cal is None:
                    self.calibrate()                     # first face seen → auto-calibrate
                if self._cal:
                    self._cal[1].append(dict(self.f))
                    if time.time() > self._cal[0]:
                        self._finish_cal()
                if self.base:
                    now = time.time()
                    if self._teach:
                        if self._teach[1] < now < self._teach[2]:
                            self._teach[3].append({k: self.f[k] - self.base[k] for k in self.f})
                        elif now >= self._teach[2]:
                            self._finish_teach()
                    if self._down_cal:
                        if self._down_cal[0] < now < self._down_cal[1]:
                            self._down_cal[2].append(down_score({k: self.f[k] - self.base[k] for k in self.f}))
                        elif now >= self._down_cal[1]:
                            self._finish_down()
                    seen = classify(self.f, self.base, self.taught, self.down_at)
                    for k, on in seen.items():
                        v = self._votes[k]
                        v.append((now, on))
                        while now - v[0][0] > C.FLAG_WINDOW:
                            v.popleft()
                        share = sum(o for _, o in v) / len(v)
                        self.flags[k] = share >= (C.FLAG_OFF if self.flags[k] else C.FLAG_ON)
                    self._lost_down = self.flags["down"]
                    if not self._cal and not self._teach and not self._down_cal and not any(seen.values()) and not any(self.flags.values()):
                        a = min(now - self._adapt_t, 0.5) / C.ADAPT_SECONDS      # on screen: follow the current pose
                        for k, lim in C.ADAPT_MAX.items():
                            b = self.base[k] + a * (self.f[k] - self.base[k])
                            self.base[k] = max(self._base0[k] - lim, min(self._base0[k] + lim, b))
                    self._adapt_t = now
                for e in EYES:
                    cv2.circle(frame, (int(p[e[4]][0]), int(p[e[4]][1])), 3, (0, 255, 0), -1)
            else:
                self.face = False
            n += 1
            if n % 2 == 0:
                i = self.inputs()
                label = "CALIBRATING" if self._cal else f"LEARNING {self._teach[0].upper()}" if self._teach else ("NO FACE" if not self.face else
                        " ".join(k.upper() for k in ("away", "down", "closed") if i[k]) or "ON SCREEN")
                colour = (0, 200, 0) if label == "ON SCREEN" else (0, 0, 255)
                cv2.putText(frame, label, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, colour, 2)
                small = cv2.resize(frame, (480, int(480 * H / W)))
                ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
                if ok:
                    self.jpeg = buf.tobytes()
            if n % 30 == 0:
                now = time.time()
                self.fps, last = 30 / (now - last), now

    def status(self):
        return {"running": self.running, "stalled": self.stalled, "face": self.face, "fps": round(self.fps, 1), "sim": self.sim,
                "calibrating": bool(self._cal), "calibrated": self.base is not None,
                "learning_down": bool(self._down_cal), "down_at": self.down_at or C.LOOK_DOWN_DEG, "down_learnt": self.down_at is not None,
                "teaching": self._teach[0] if self._teach else None, "taught": sorted(self.taught),
                "f": {k: round(v, 2) for k, v in self.f.items()},
                "base": {k: round(v, 2) for k, v in self.base.items()} if self.base else None,
                "d": {k: round(self.f[k] - self.base[k], 2) for k in self.f} if self.base else None}
