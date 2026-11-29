# StudySlapper - Raspberry Pi Pico 2 W / 2 WH (MicroPython)
# Swings the slap servo, and slowly turns the treat dispenser's servo half a turn (then back), when the laptop says so.
# The laptop talks to it over the USB cable.
# If an MPU6050 motion sensor is wired up it also streams hand movement (for "is she writing?").
# Without one it still slaps; you fake writing with W / S on the dashboard.
#
# Install: 1. Hold BOOTSEL, plug in USB, drag the MicroPython .uf2 for "Pico 2 W" onto the RP2350 drive
#             (https://micropython.org/download/RPI_PICO2_W/)
#          2. From the project folder:  mpremote cp firmware/studyslapper_pico/main.py :main.py
#                                       mpremote reset
#
# Wiring:  servo signal (orange/yellow) -> GP15  (pin 20)
#          servo +      (red)           -> VBUS  (pin 40, 5 V from USB)
#          servo -      (brown/black)   -> GND   (pin 38)
#  treat dispenser (second servo):  signal -> GP14 (pin 19), + and - shared with the slap servo
#  optional MPU6050:  VCC -> 3V3 OUT (pin 36), GND -> GND, SDA -> GP4 (pin 6), SCL -> GP5 (pin 7)
#
# In  (from laptop):  S1\n = one slap, S2\n = two slaps (S1..S5)
#                     T1\n = drop one treat (T1..T5): the dispenser turns slowly through 180 degrees
#                     ?\n  = are you there? (answers "PICO ok")
# Out (50 lines/s, only with an MPU6050):  ax,ay,az,gx,gy,gz (g and deg/s)
# The on-board LED lights during each slap, so you can test with no servo attached.

import select
import struct
import sys
import time
from machine import I2C, PWM, Pin

SERVO_PIN = 15
REST_ANGLE = 180    # arm parked at one end of the servo's travel...
HIT_ANGLE = -12     # ...and it swings past the far end: 0 is the normal limit, below 0 asks the servo for a little extra.
                    # If it buzzes or strains at the end of a slap it has hit its stop: bring this back towards 0.
SWING_MS = 385      # time allowed for the servo to travel one way (it goes flat out; a bigger swing needs longer)
PULSE_MIN_NS, PULSE_MAX_NS = 350_000, 2_650_000   # the widest signal any servo is sent (normal range is 0.5 to 2.5 ms)

TREAT_PIN = 14
TREAT_SERVO_RANGE = 270  # how far the dispenser servo can turn end to end, in real degrees (180, 270 or 360: it is on its label)
TREAT_FROM = 0      # the dispenser servo rests at this real angle and turns to TREAT_TO
TREAT_TO = 220      # (bigger = it turns further; it can't go past TREAT_SERVO_RANGE). Swap the two to reverse the direction...
TREAT_TURN_MS = 4900  # ...taking this long, so it creeps round gently (bigger = slower)
TREAT_RETURN = True   # True: after each treat it goes back to TREAT_FROM, so every treat turns the same way. False: there one time, back the next
TREAT_BACK_MS = 1500  # ...and the trip back takes this long
TREAT_GAP_MS = 500  # pause between treats when several are asked for
TREAT_STEP_MS = 20  # it moves a tiny step this often

servo = PWM(Pin(SERVO_PIN), freq=50)
gate = PWM(Pin(TREAT_PIN), freq=50)
led = Pin("LED", Pin.OUT)


def angle(deg, s=servo, turns=180):     # 0..turns degrees -> 0.5..2.5 ms pulse; a little beyond either end is allowed
    s.duty_ns(max(PULSE_MIN_NS, min(PULSE_MAX_NS, 500_000 + int(deg * 2_000_000 / turns))))


angle(REST_ANGLE)
angle(TREAT_FROM, gate, TREAT_SERVO_RANGE)

# optional motion sensor
imu = None
try:
    i2c = I2C(0, sda=Pin(4), scl=Pin(5), freq=400_000)
    if 0x68 in i2c.scan():
        i2c.writeto_mem(0x68, 0x6B, b"\x00")    # wake it up
        imu = i2c
except Exception:
    pass

def say(text):
    print(text)


print("PICO ready, motion sensor:", "MPU6050" if imu else "none")

poll = select.poll()
poll.register(sys.stdin, select.POLLIN)

slaps_left = 0
arm_out = False
treats_left = 0
gate_at = float(TREAT_FROM)     # where the dispenser servo is now, degrees
gate_goal = gate_at             # where it is creeping to
gate_back = False               # on the return half of a there-and-back treat
next_gate = 0
cmd = ""
digits = ""
now = time.ticks_ms()
next_move = now
next_sample = now


def feed(c):
    """One character of a command: "S<n>\\n" slap, "T<n>\\n" treat, "?" are you there."""
    global cmd, digits, slaps_left, treats_left
    if c == "?":
        say("PICO ok")
    elif c == "S" or c == "T":
        cmd, digits = c, ""
    elif cmd and c.isdigit():
        digits += c
    elif cmd:
        n = max(1, min(int(digits or "1"), 5))
        if cmd == "S":
            slaps_left += n
        else:
            treats_left = min(treats_left + n, 5)
        cmd = ""


while True:
    now = time.ticks_ms()

    # commands from the laptop
    while poll.poll(0):
        c = sys.stdin.read(1)
        if not c:
            break
        feed(c)
    # treat: creep the dispenser servo through half a turn, a tiny step at a time (never blocks)
    if time.ticks_diff(now, next_gate) >= 0:
        if gate_at != gate_goal:
            step = abs(TREAT_TO - TREAT_FROM) * TREAT_STEP_MS / (TREAT_BACK_MS if gate_back else TREAT_TURN_MS)
            gate_at = min(gate_goal, gate_at + step) if gate_goal > gate_at else max(gate_goal, gate_at - step)
            angle(gate_at, gate, TREAT_SERVO_RANGE)
            next_gate = time.ticks_add(now, TREAT_STEP_MS)
            if gate_at == gate_goal and not (TREAT_RETURN and not gate_back):
                next_gate = time.ticks_add(now, TREAT_GAP_MS)       # this treat is finished
        elif TREAT_RETURN and not gate_back and gate_at != TREAT_FROM:
            gate_goal, gate_back = float(TREAT_FROM), True          # now go back to the start
        elif treats_left > 0:
            treats_left -= 1
            gate_back = False
            gate_goal = float(TREAT_FROM if gate_at == TREAT_TO else TREAT_TO)

    # slap without blocking the sensor stream
    if time.ticks_diff(now, next_move) >= 0:
        if arm_out:
            angle(REST_ANGLE)
            led.off()
            arm_out = False
            next_move = time.ticks_add(now, SWING_MS)
        elif slaps_left > 0:
            angle(HIT_ANGLE)
            led.on()
            arm_out = True
            slaps_left -= 1
            next_move = time.ticks_add(now, SWING_MS)

    # motion sensor at 50 Hz
    if imu and time.ticks_diff(now, next_sample) >= 0:
        next_sample = time.ticks_add(now, 20)
        try:
            ax, ay, az, _, gx, gy, gz = struct.unpack(">7h", imu.readfrom_mem(0x68, 0x3B, 14))
            print("%.3f,%.3f,%.3f,%.2f,%.2f,%.2f" % (ax / 16384, ay / 16384, az / 16384, gx / 131, gy / 131, gz / 131))
        except OSError:
            pass                                 # loose wire: skip this sample

    time.sleep_ms(2)
