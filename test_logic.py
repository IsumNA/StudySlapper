"""Replays the demo script against the rules. Run: python test_logic.py"""
import config as C
from logic import Logic
from hand import jitter, busy
from eyes import features, classify, head_angles
import math, random

def run(steps):
    L, t, out = Logic(), 0.0, []
    for dur, i in steps:
        base = dict(face=True, away=False, down=False, closed=False, writing=False); base.update(i)
        for _ in range(int(dur * 10)):
            t += 0.1
            r = L.update(t, base)
            if r: out.append((round(t, 1), *r))
    return out

demo = run([(5, {}), (4, dict(away=True)), (5, {}), (3, dict(down=True, writing=True)),
            (4, dict(down=True)), (5, {}), (3.5, dict(closed=True)), (3, {})])
print(demo)
names = [e[1] for e in demo]
assert names == ["look_away", "ok", "writing", "ok", "stop_writing", "ok", "asleep", "ok"], names   # and no treats: never 8 s clean
assert abs(demo[0][0] - 5.0 - C.AWAY_LIMIT) < 0.3 and demo[0][2] == 1   # 5 s fine, then the away limit
assert [e for e in demo if e[1] == "asleep"][0][2] == C.SLAPS["asleep"]
# blinks never trigger; writing with 'eyes closed'+'away' (looking at page) never triggers
assert run([(0.3, dict(closed=True)), (2, {})] * 3) == []
assert [e[1] for e in run([(6, dict(down=True, closed=True, away=True, writing=True))])] == ["writing"]

# treats: 8 s locked in earns a sweet, mum looks proud, then back to normal
ev = lambda steps: [(t, n) for t, n, _ in run(steps)]
r = ev([(C.TREAT_AFTER + 6, {})]); assert [n for _, n in r] == ["treat", "ok"] and abs(r[0][0] - C.TREAT_AFTER) < 0.5, r
assert abs(r[1][0] - r[0][0] - C.TREAT_SHOW) < 0.3, r
# writing counts as locked in, even with the head down
assert "treat" in [n for _, n in ev([(22, dict(down=True, writing=True))])]
# blinks and a quick glance don't break the streak
assert "treat" in [n for _, n in ev([(6, {}), (0.3, dict(closed=True)), (2, {}), (0.8, dict(away=True)), (3, {})])]
# getting slapped wipes it: 6 s good + slap + 6 s good is not 8 s
assert [n for _, n in ev([(6, {}), (2.5, dict(away=True)), (6, {})])] == ["look_away", "ok"]
# drifting off without quite getting slapped still costs more than it earned
L = Logic(); t = 0.0
for dur, away in [(6, False), (1.4, True), (0.1, False)]:
    for _ in range(int(dur * 10)):
        t += 0.1; L.update(t, dict(face=True, away=away, down=False, closed=False, writing=False))
assert 4.0 < L.streak < 5.5, L.streak
# after a sweet there is a cooldown, then the count starts again from 0; the next one takes TREAT_GROWTH times as long (1.0 = the same)
r = ev([(30, {})]); gaps = [t for t, n in r if n == "treat"]
assert len(gaps) == 2 and abs(gaps[1] - gaps[0] - C.TREAT_COOLDOWN - C.TREAT_AFTER * C.TREAT_GROWTH) < 0.5, r
# no camera = no treats
assert ev([(40, dict(live=False))]) == []
# keeps slapping if you stay away: after the limit, then every cooldown
want = [C.AWAY_LIMIT + n * C.COOLDOWN for n in range(3)]
r = run([(want[2] + 1, dict(away=True))]); assert len(r) == 3 and all(abs(a - b) < 0.4 for a, b in zip([e[0] for e in r], want)), r
# no face counts as away
assert run([(4, dict(face=False, away=True))])[0][1] == "look_away"

# hand jitter: still vs writing-like vs waving
random.seed(1)
still = [[random.gauss(0, 1) for _ in range(3)] for _ in range(50)]
write = [[40 * math.sin(i * 1.3) + random.gauss(0, 5), 30 * math.cos(i * 0.9), random.gauss(0, 8)] for i in range(50)]
print("jitter still %.1f writing %.1f" % (jitter(still), jitter(write)))
assert jitter(still) < C.WRITE_THRESHOLD < jitter(write) < C.WRITE_MAX
# one jerk of the hand in an otherwise still second is loud enough to pass the jitter test, but it isn't writing
jerk = [[random.gauss(0, 1) + (150 if 20 <= i < 28 else 0), random.gauss(0, 1), random.gauss(0, 1)] for i in range(50)]
level = C.WRITE_THRESHOLD * 0.4
print("busy still %.2f writing %.2f jerk %.2f (jerk jitter %.1f)" % (busy(still, level), busy(write, level), busy(jerk, level), jitter(jerk)))
assert jitter(jerk) > C.WRITE_THRESHOLD and busy(jerk, level) < C.WRITE_BUSY <= busy(write, level) and busy(still, level) < C.WRITE_BUSY

# eye features on a synthetic face
def face(yaw=0.0, pitch=0.0, gaze=0.0, open_=1.0):
    p = {10: (100, 0), 152: (100, 200), 234: (0, 100), 454: (200, 100), 1: (100 + 200 * yaw, 110 + 200 * pitch)}
    for a, b, up, lo, iris in [(33, 133, 159, 145, 468), (362, 263, 386, 374, 473)]:
        x0 = 40 if a == 33 else 120
        p[a], p[b] = (x0, 80), (x0 + 40, 80)
        p[up], p[lo] = (x0 + 20, 80 - 6 * open_), (x0 + 20, 80 + 6 * open_)
        p[iris] = (x0 + 20 + 40 * gaze, 80)
    return p
assert abs(features(face(gaze=0.15))["gaze"] - features(face())["gaze"] - 0.15) < 1e-6

# head pose matrix -> degrees: head turned 30 deg, head tipped 20 deg down
rad = math.radians
assert [round(a) for a in head_angles([[math.cos(rad(30)), 0, math.sin(rad(30))], [0, 1, 0], [-math.sin(rad(30)), 0, math.cos(rad(30))]])] == [30, 0]
assert [round(a) for a in head_angles([[1, 0, 0], [0, math.cos(rad(20)), -math.sin(rad(20))], [0, math.sin(rad(20)), math.cos(rad(20))]])] == [0, 20]

base = dict(yaw=2.0, pitch=9.0, gaze=0.5, side=0.02, up=0.05, blink=0.06, look_down=0.13, ear=0.28)       # a real laptop-webcam resting pose
c = lambda **k: classify({**base, **{n: base[n] + v for n, v in k.items()}}, base)
assert c() == dict(closed=False, down=False, away=False)
assert c(yaw=25)["away"] and c(yaw=-25)["away"] and c(gaze=0.15)["away"] and c(pitch=-20)["away"]
assert c(pitch=15)["down"] and c(pitch=7, look_down=0.4)["down"] and not c(pitch=7)["down"]
assert c(blink=0.5)["closed"] and not c(blink=0.13)["closed"]             # normal eyelid wobble isn't sleep
assert c(side=0.5)["away"] and c(side=-0.5)["away"] and not c(side=-0.25)["away"] and not c(side=0.1)["away"]   # eyes only, head still
assert c(yaw=8, side=0.15)["away"] and c(yaw=-5, side=-0.45)["away"]    # the two glances as recorded: right is mostly head, left mostly eyes
assert not c(yaw=-12, side=0.3)["away"]                                 # head left, eyes back on the screen: the right-eye boost must not flip it
assert c(yaw=-8, side=-0.3)["away"] and c(yaw=8, side=0.3)["away"]       # small head turn + eyes the same way, either side
assert not c(yaw=12, side=-0.3)["away"] and c(yaw=35, side=-0.6)["away"]  # eyes back on the screen is fine, unless the head is right round
assert not c(blink=0.5, gaze=0.15)["away"]              # closed eyes aren't 'looking away'
assert c(pitch=-8, up=0.2)["away"] and c(pitch=-13)["away"]            # looking up over the laptop: head a bit, eyes a bit
assert not c(pitch=-6)["away"] and not c(pitch=-12, look_down=0.25)["away"]   # a small tip, or leaning back with eyes still on the screen, is fine
assert c(pitch=-5, look_down=-0.2)["away"] and c(pitch=-9)["away"]            # eyes lifting off a low screen + a small head tip = over the laptop
assert c(pitch=6, look_down=0.15)["down"] and c(pitch=10)["down"]             # keyboard glance: a little head, a little eyes
assert not c(pitch=5)["down"] and not c(pitch=2, look_down=0.1)["down"]       # reading the bottom of the screen is fine
assert not c(look_down=0.15)["down"] and not c(blink=0.2)["down"]     # eyes drifting to the bottom of the screen, or a slow blink, is fine
# readings recorded with the helmet on: a look at the keyboard is nearly all eyes and eyelids, the head barely moves
assert c(pitch=1.7, look_down=0.17, blink=0.16)["down"] and c(pitch=2.4, look_down=0.06, blink=0.21)["down"]
assert c(pitch=-1.7, look_down=0.16, blink=0.21) == dict(closed=False, down=True, away=False)     # ...and it isn't sleep
assert c(pitch=-3.5, look_down=0.19, blink=0.50)["closed"]                                        # this is
# eyes shut where the eyelid score only reached 0.36: the measured eye opening collapsing settles it
assert c(blink=0.36, look_down=0.30, ear=-0.17) == dict(closed=True, down=False, away=False)
assert c(blink=0.22, look_down=0.22, ear=-0.10, pitch=2) == dict(closed=False, down=True, away=False)     # looking down closes them less
# half-shut eyes point nowhere reliable: they must not read as "looking away"
assert not c(blink=0.30, side=-0.6, gaze=0.2, up=0.4)["away"] and c(blink=0.30, yaw=20)["away"]
# a look down learnt from the wearer: more than half way to it counts, less doesn't
cd = lambda at, **k: classify({**base, **{n: base[n] + v for n, v in k.items()}}, base, None, at)
assert cd(6.0, pitch=3, look_down=0.1)["down"] and not cd(11.0, pitch=3, look_down=0.1)["down"]
# lowered eyelids: head level = asleep, head tipped down = looking down at the desk
assert c(blink=0.45, look_down=0.45) == dict(closed=True, down=False, away=False)
assert c(blink=0.45, look_down=0.45, pitch=7) == dict(closed=False, down=True, away=False)
assert c(blink=0.80, look_down=0.45)["closed"] and c(blink=0.50)["closed"]
# once it has been shown both, it goes by which example a reading is nearer to, even with the head level
taught = {"closed": dict(blink=0.50, look_down=0.35, ear=-0.20, pitch=1.0), "down": dict(blink=0.40, look_down=0.60, ear=-0.12, pitch=2.0)}
t = lambda **k: classify({**base, **{n: base[n] + v for n, v in k.items()}}, base, taught)
assert t(blink=0.48, look_down=0.38, ear=-0.19)["closed"] and not t(blink=0.48, look_down=0.38, ear=-0.19)["down"]
assert t(blink=0.42, look_down=0.58, ear=-0.13)["down"] and not t(blink=0.42, look_down=0.58, ear=-0.13)["closed"]
print("ALL OK")
