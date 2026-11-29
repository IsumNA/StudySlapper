# Servo test on its own - nothing to do with the laptop program.
# Stop brain.py and close Thonny first (only one program can use the Pico's port), then from the project folder:
#
#     python -m mpremote connect COM7 run firmware/servo_test.py
#
# It runs straight from the laptop and does not replace main.py on the Pico.
# Afterwards:  python -m mpremote connect COM7 reset     (starts main.py again)
#
# What you should see: the on-board LED blinks at every step and the servo moves to
# middle -> one side -> other side, three times, then sweeps slowly.

import time
from machine import PWM, Pin

PIN = 15            # GP number the servo's signal wire is on (GP15 = physical pin 20, bottom-left corner, USB at the top)

led = Pin("LED", Pin.OUT)
servo = PWM(Pin(PIN), freq=50)


def pulse(ms):      # 1.5 ms = middle; 1.0 and 2.0 ms = the safe ends every servo accepts
    servo.duty_ns(int(ms * 1_000_000))
    led.toggle()
    print("GP%d pulse %.2f ms" % (PIN, ms))


print("servo test on GP%d - watch the servo" % PIN)
for _ in range(3):
    for ms in (1.5, 1.0, 2.0):
        pulse(ms)
        time.sleep(0.8)

print("slow sweep")
for step in list(range(10, 21)) + list(range(20, 9, -1)):
    pulse(step / 10)
    time.sleep(0.15)

print("the angles main.py uses: rest 20 deg, hit 110 deg")
for deg in (20, 110, 20, 110, 20):
    pulse(0.5 + deg * 2 / 180)
    time.sleep(0.5)

servo.deinit()
led.off()
print("done. LED blinked but the servo never moved = wiring or power, not code.")
