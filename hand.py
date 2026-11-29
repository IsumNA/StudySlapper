"""The microcontrollers.
The Pico 2 W moves the servos: it gets slap and treat commands over the USB cable.
The XIAO nRF52840 Sense on the writing hand is the wireless motion sensor: it is found over Bluetooth
("StudySlapperHand"), and its readings decide 'writing or not'.
(A motion sensor wired to the Pico works too.)"""
import asyncio
import json
import math
import threading
import time
from collections import deque
from pathlib import Path

import config as C

CALIB = Path(__file__).parent / "calib.json"

# Bluetooth is only for the hand sensor: it offers a wireless serial port (the standard "Nordic UART" service)
BLE_SENSOR = "StudySlapperHand"        # the XIAO on the writing hand (motion sensor)
BLE_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"     # XIAO -> laptop


def find_port():
    from serial.tools import list_ports
    ports = list(list_ports.comports())
    # never the XIAO: plugged in for power it still talks over Bluetooth, and it must not be mistaken for the Pico
    ports = [p for p in ports if p.vid != 0x2886 and not any(w in f"{p.description} {p.manufacturer or ''}".lower() for w in ("xiao", "seeed"))]
    for p in ports:
        text = f"{p.description} {p.manufacturer or ''}".lower()
        if p.vid == 0x2E8A or "pico" in text or "micropython" in text:
            return p.device
    for p in ports:
        if "usbmodem" in p.device or "ttyACM" in p.device:
            return p.device
    usb = [p for p in ports if p.vid is not None]      # Windows: any USB serial device (COM3, COM7, …)
    return usb[0].device if len(usb) == 1 else None


def jitter(samples):
    """Mean distance of each gyro reading from the window's average (deg/s).
    Still hand ~1-3, writing ~15-60, waving 250+."""
    n = len(samples)
    if n < 10:
        return 0.0
    m = [sum(s[k] for s in samples) / n for k in range(3)]
    return sum(math.dist(s, m) for s in samples) / n


def busy(samples, level):
    """Share of the window in which the hand is actually moving (each reading further than `level` from the
    window's middle value). Writing is continuous small movement: most of the window. A single jerk is a sliver of
    it. (The middle value, not the average: one big jerk drags the average away from every other reading.)"""
    n = len(samples)
    if n < 10:
        return 0.0
    m = [sorted(s[k] for s in samples)[n // 2] for k in range(3)]
    return sum(math.dist(s, m) > level for s in samples) / n


class Hand:
    def __init__(self, port=None, enabled=True, bluetooth=True):
        self.port, self.enabled, self.bluetooth = port, enabled, bluetooth
        self.connected = False           # the board that moves the servos
        self.link = None                 # "usb" while the Pico is plugged in
        self.sensor = False              # the wireless hand sensor (XIAO) is connected
        self.firmware = False            # the StudySlapper program on the Pico has answered
        self.score = 0.0
        self.threshold = C.WRITE_THRESHOLD
        self.levels = {}
        self.sim_writing = None          # dashboard override: True / False / None
        self._last_active = 0.0
        self._last_sample = 0.0         # last motion-sensor line (the Pico only sends them if an MPU6050 is wired)
        self._write = None               # sends bytes to the Pico
        self._cal = None                 # (kind, end_time, scores)
        self._wlock = threading.Lock()
        self._win, self._n = deque(maxlen=C.IMU_WINDOW), 0
        self._pings, self._next_ping = 0, 0.0
        self._ble_note = self._usb_note = 0.0
        if CALIB.exists():
            try:
                d = json.loads(CALIB.read_text())
                self.levels = d.get("hand_levels", {})
                self.threshold = d.get("write_threshold", self.threshold)
            except Exception:
                pass
        if enabled:
            threading.Thread(target=self._run, daemon=True).start()
            if bluetooth:
                threading.Thread(target=self._run_sensor, daemon=True).start()

    @property
    def writing(self):
        if self.sim_writing is not None:
            return self.sim_writing
        return time.time() - self._last_active < C.WRITE_HOLD

    def _send(self, letter, n, what):
        n = max(1, min(int(n), 5))
        write = self._write
        if write:
            try:
                write(f"{letter}{n}\n".encode())
                return True
            except Exception as e:
                print(f"[hand] could not send to the Pico ({e})")
                return False
        print(f"[hand] (no Pico) would {what} x{n}")
        return False

    def slap(self, n=1):
        return self._send("S", n, "slap")

    def treat(self, n=1):
        # the second servo: the sweet dispenser's gate (Pico firmware only)
        return self._send("T", n, "drop a treat")

    def calibrate(self, kind, seconds=5.0):
        """kind = 'still' or 'writing'. Do that for `seconds`; threshold lands between the two."""
        self._cal = (kind, time.time() + seconds, [])

    def _finish_cal(self):
        kind, _, scores = self._cal
        self._cal = None
        if not scores:
            return
        scores.sort()
        self.levels[kind] = scores[len(scores) // 2]
        if "still" in self.levels and "writing" in self.levels and self.levels["writing"] > self.levels["still"]:
            self.threshold = math.sqrt(max(self.levels["still"], 0.5) * self.levels["writing"])
        d = json.loads(CALIB.read_text()) if CALIB.exists() else {}
        d.update(hand_levels=self.levels, write_threshold=self.threshold)
        CALIB.write_text(json.dumps(d, indent=1))
        print(f"[hand] {kind} level {self.levels[kind]:.1f} → threshold {self.threshold:.1f}")

    # ---------- what the Pico and the hand sensor say ----------
    def _handle(self, line):
        if line.startswith("PICO"):
            if not self.firmware:
                print(f"[hand] Pico program is running ({line})")
            self.firmware = True
            return
        if not self.firmware and ("Error" in line or "Traceback" in line):
            print(f"[pico] {line}")
        if line.startswith("G"):                         # the hand sensor's short form: G gx,gy,gz in tenths of deg/s
            parts, scale = line[1:].split(","), 0.1
            if len(parts) != 3:
                return
        else:                                            # a sensor on a cable: ax,ay,az,gx,gy,gz
            parts, scale = line.split(",")[3:], 1.0
            if len(parts) != 3 or line.count(",") != 5:
                return
        try:
            gyro = [float(x) * scale for x in parts]
        except ValueError:
            return
        self._win.append(gyro)
        self._last_sample = time.time()
        self._n += 1
        if self._n % 5:
            return
        self.score = jitter(self._win)
        now = time.time()
        if self.threshold < self.score < C.WRITE_MAX and busy(self._win, self.threshold * 0.4) >= C.WRITE_BUSY:
            self._last_active = now
        if self._cal:
            self._cal[2].append(self.score)
            if now > self._cal[1]:
                self._finish_cal()

    def _up(self, write, link, where):
        self._write, self.connected, self.link, self.firmware = write, True, link, False
        self._win.clear()
        self._pings, self._next_ping = 0, time.time() + 0.3
        print(f"[hand] Pico on {where}")

    def _down(self):
        self._write, self.connected, self.link, self.firmware = None, False, None, False

    def _ask(self, kick=None, help_text=""):
        """Until the Pico's program answers, keep asking 'are you there?'. Returns False once it has."""
        if self.firmware or time.time() < self._next_ping:
            return
        self._pings, self._next_ping = self._pings + 1, time.time() + 1
        if self._pings == 3 and kick:
            kick()
            self._next_ping = time.time() + 2.5
        else:
            self._write(b"?\n")
        if self._pings == 8:
            print("[hand] the Pico is connected but the StudySlapper program on it is not answering, so the\n"
                  "       servos will not move." + help_text)

    # ---------- the Pico, on its USB cable ----------
    def _run(self):
        while True:
            port = self.port or find_port()
            try:
                if port:
                    self._run_usb(port)
                elif time.time() - self._usb_note > 30:
                    self._usb_note = time.time()
                    print("[hand] no Pico found on USB (is its cable plugged in?); the servos will not move until it is")
            except Exception as e:
                print(f"[hand] lost Pico ({e}); retrying")
            finally:
                self._down()
            time.sleep(1)

    def _run_usb(self, port):
        import serial
        ser = serial.Serial(port, 115200, timeout=1, write_timeout=0.3)

        def write(data):
            # never let a slow or stuck Pico hold up the hub: give up after a moment instead of waiting on it
            if not self._wlock.acquire(timeout=0.2):
                raise RuntimeError("Pico busy")
            try:
                ser.write(data)
            finally:
                self._wlock.release()

        def kick():
            # silent: it is stopped at its prompt (Thonny leaves it there) or stuck.
            # Ctrl-C stops whatever it is doing, Ctrl-D restarts main.py.
            print("[hand] Pico program is not answering; restarting it")
            write(b"\x03\x03\x04")

        try:
            self._up(write, "usb", port)
            while True:
                self._handle(ser.readline().decode(errors="ignore").strip())
                self._ask(kick, " Stop this program, then run:\n"
                          f"         python -m mpremote connect {port} cp firmware/studyslapper_pico/main.py :main.py\n"
                          f"         python -m mpremote connect {port} reset\n"
                          "       and start it again.")
        finally:
            self._down()
            ser.close()

    # ---------- the hand sensor, over Bluetooth ----------
    def _run_sensor(self):
        """Keeps looking for the wireless hand sensor, whatever the servo board is doing."""
        while True:
            try:
                asyncio.run(self._run_bluetooth(BLE_SENSOR))
            except Exception as e:
                print(f"[hand] lost the hand sensor ({e}); retrying")
            finally:
                self.sensor = False
            time.sleep(2)

    async def _run_bluetooth(self, name):
        try:
            from bleak import BleakClient, BleakScanner
        except ImportError:
            if not self._ble_note:
                self._ble_note = time.time()
                print("[hand] Bluetooth needs one more install:  pip install bleak   (then start this again)")
            await asyncio.sleep(3)
            return
        device = await BleakScanner.find_device_by_name(name, timeout=6.0)
        if device is None:
            return
        loop, gone, buf = asyncio.get_running_loop(), asyncio.Event(), bytearray()

        def on_data(_, data):                            # text arrives in pieces: act on whole lines
            buf.extend(data)
            while b"\n" in buf:
                line, _, rest = bytes(buf).partition(b"\n")
                buf[:] = rest
                self._handle(line.decode(errors="ignore").strip())

        async with BleakClient(device, disconnected_callback=lambda _: loop.call_soon_threadsafe(gone.set)) as client:
            await client.start_notify(BLE_TX, on_data)
            self.sensor = True
            print(f'[hand] hand sensor connected over Bluetooth ("{name}")')
            try:
                while not gone.is_set() and client.is_connected:
                    await asyncio.sleep(0.25)
            finally:
                self.sensor = False
        print(f'[hand] Bluetooth link to "{name}" dropped; looking for it again')

    def status(self):
        return {"connected": self.connected, "link": self.link, "firmware": self.firmware, "sensor": self.sensor, "imu": time.time() - self._last_sample < 1.0,
                "score": round(self.score, 1), "threshold": round(self.threshold, 1),
                "writing": self.writing, "sim": self.sim_writing, "levels": self.levels,
                "calibrating": self._cal[0] if self._cal else None}
