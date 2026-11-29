"""All the numbers you might tune on the day live here."""

# --- how long before mum loses it (seconds) ---
AWAY_LIMIT = 1.5      # eyes/head off the lecture, not writing
DOWN_LIMIT = 2.0      # head or eyes down but hand not writing
CLOSED_LIMIT = 1.5    # eyes shut, head level (blinks are < 0.4 s)
COOLDOWN = 4.0        # quiet time after a slap so the voice line can finish

# --- eye tracking (differences from your calibrated "looking at the screen" pose) ---
LOOK_AWAY = 11.0      # looking sideways: head turn plus where the eyes point, added up, in degrees (lower = more sensitive)
EYE_DEG = 40.0        # ...counting eyes fully to one side as this many degrees (higher = small glances count for more)
EYE_RIGHT_BOOST = 2.0 # ...and eyes to the right count this many times more. The tracker reads this wearer's eyes as moving
                      #    about a third as far to the right as to the left (measured from a recording: -0.45 against +0.15
                      #    for the same kind of glance), so right glances were only just being caught. 1.0 = both sides equal
YAW_AWAY = 16.0       # head turned sideways when the eyes can't be read (shut or looking down), degrees
YAW_MAX = 30.0        # head turned this far is away wherever the eyes point
LOOK_UP = 8.0         # looking up over the screen: head tip plus where the eyes point, added up, in degrees (lower = more sensitive)
EYE_DEG_UP = 40.0     # ...counting eyes fully up (or down) as this many degrees
PITCH_UP = 14.0       # head tipped up when the eyes can't be read (shut), degrees
GAZE_AWAY = 0.12      # iris moved sideways inside the eye (fraction of eye width); reading across a screen is ~0.09
LOOK_DOWN_DEG = 9.0   # looking down at the keyboard or desk: head tip plus the eyes dropping, added up, in degrees (lower = more sensitive)
EYE_DEG_DOWN = 30.0   # ...counting eyes fully down as this many degrees...
EYE_DOWN_MAX = 6.0    # ...but never more than this many: the head has to tip a little too. (Shut eyes also read as "eyes down",
                      #    and with a level head that has to stay "asleep", not "looking down".)
BLINK_CLOSED = 0.30   # eyelids count as lowered when the 0..1 eyelid-shut score rises this much (lower = more sensitive)
# Lowered eyelids mean asleep OR looking down at the desk, and the two look alike to a webcam. Until you press the two
# "Teach" buttons on the dashboard, the head decides: head level = asleep, head tipped down = looking down.
FLAG_WINDOW = 0.8     # each flag is a vote over the last this-many seconds of frames...
FLAG_ON = 0.7         # ...it turns on when this share of them agree (so a few noisy frames can't start a timer)
FLAG_OFF = 0.3        # ...and off again below this share (so one clean frame can't reset a timer)
ADAPT_SECONDS = 10.0  # while you are on screen, the calibrated pose slowly follows how you are sitting now
ADAPT_MAX = {"yaw": 15.0, "pitch": 15.0, "gaze": 0.08, "side": 0.10, "look_down": 0.15}   # ...but never further than this from calibration
NO_FACE_IS_AWAY = True

# --- writing detection (XIAO on the writing hand) ---
WRITE_THRESHOLD = 12.0  # deg/s of hand jitter; overwritten by calibration (calib.json)
WRITE_MAX = 250.0       # above this it's waving, not writing
WRITE_HOLD = 1.5        # still counts as writing this long after the last pen stroke
IMU_WINDOW = 50         # samples (1 s at 50 Hz)

# --- where the sound comes from ---
LAPTOP_AUDIO = True   # True: the laptop's speakers say auntie's lines and the slap sound, and the phone stays silent.
                      # False: the phone on the helmet plays them (as it used to)

# Lining the slap sound up with the real slap. The sound and the servo are both started the instant auntie decides.
SLAP_SOUND_AT = 0.0   # seconds into the clip that the slap sound starts. 0 = straight away (the earliest possible).
                      # Sound still late? raise SLAP_SERVO_DELAY. Sound early? raise this (0.1 = a tenth of a second later)
SLAP_SERVO_DELAY = 0.0  # hold the servo back this long after the sound starts, for when the sound can't come any earlier

# --- slaps per event ---
SLAPS = {"look_away": 1, "stop_writing": 1, "asleep": 1}

# --- the treat dispenser (second servo): mum's reward for locking in ---
TREAT_AFTER = 8.0     # seconds of unbroken focus (eyes on the lecture, or writing) for the first sweet. 0 = dispenser off
TREAT_GROWTH = 1.0    # 1.0 = every sweet takes the same time. 1.5 would make each one take that much longer (8 s, 12 s, 18 s ...)
TREAT_MAX = 120.0     # ...up to this long (only matters when TREAT_GROWTH is above 1)
TREAT_COOLDOWN = 10.0 # after a sweet drops, wait this long before the next count starts
TREAT_GRACE = 1.0     # blinks and glances shorter than this don't touch the streak
TREAT_DRAIN = 3.0     # drifting off for longer burns the streak this many times faster than you earned it
TREAT_SHOW = 3.0      # mum looks proud this long when a sweet drops
TREATS = 1            # sweets per reward
