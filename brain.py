"""StudySlapper hub. One program on the laptop that everything talks to.

    webcam ─► eyes.py ─┐                       ┌─► phone on helmet (mum face + voice)   ws://…/ws
                       ├─► logic.py (rules) ───┤
    Pico ───► hand.py ─┘                       └─► Pico ─► servo slap                   USB serial

Run:   python brain.py             (add --no-cam / --no-pico to test a part on its own)
Phone: http://<laptop-ip>:8080     Dashboard: http://localhost:8080/dash
"""
import argparse
import asyncio
import json
import socket
import time
from collections import deque
from pathlib import Path

from aiohttp import web, WSMsgType

from eyes import Eyes
from hand import Hand
from logic import Logic
import config as C
import sound

STATIC = Path(__file__).parent / "static"
phones, dashes = set(), set()
phone_sound = {}                # per phone: what it last said about its own sound ({audio, blocked})
S = {"armed": True, "last_event": None, "last_time": 0.0, "said": None, "slaps": 0, "motor_until": 0.0,
     "treats": 0, "treat_until": 0.0, "log": []}

# which voice line(s) each event can use; the hub picks, so the dashboard knows exactly what mum said
SAY = {"look_away": ["stupid", "focus"], "stop_writing": ["notes"], "asleep": ["wakeup"], "lock_in": ["lockin"]}
TEXT = {"stupid": "What you doing, stupid?", "focus": "Focus lah!", "notes": "You taking notes or wha?",
        "wakeup": "Wake up lah!", "lockin": "Lock in, you dumbass!"}
_turn = {}
eyes = hand = None
logic = Logic()


async def send_all(group, payload):
    data = json.dumps(payload)
    await asyncio.gather(*(w.send_str(data) for w in list(group)), return_exceptions=True)


def treat(n, why="treat"):
    """Drop sweets from the dispenser (the second servo)."""
    hand.treat(n)
    S["treats"], S["treat_until"] = n, time.time() + n * 6.9 + 1.0      # the dispenser takes 6.9 s per treat (TREAT_TURN_MS + TREAT_BACK_MS on the Pico); +1 s so you can see it
    S["log"] = ([{"t": time.strftime("%H:%M:%S"), "event": why, "said": None, "slaps": 0, "treats": n}] + S["log"])[:8]


def swing(n):
    """Tell the servo to slap, optionally a moment after the sound has started (SLAP_SERVO_DELAY)."""
    if C.SLAP_SERVO_DELAY > 0:
        asyncio.get_running_loop().call_later(C.SLAP_SERVO_DELAY, hand.slap, n)
    else:
        hand.slap(n)


async def fire(name, slaps=0):
    """The one place an event leaves the hub: phone shows the mood/line, servo slaps, dispenser drops a sweet."""
    now = time.time()
    treats = C.TREATS if name == "treat" and not slaps else 0
    line = name if name in TEXT else None
    if name in SAY:
        _turn[name] = (_turn.get(name, -1) + 1) % len(SAY[name])
        line = SAY[name][_turn[name]]
    S["last_event"], S["last_time"] = name, now
    trace_row(name)
    if treats:
        treat(treats)
    if line or slaps:
        S["said"], S["slaps"] = (TEXT[line] if line else None), slaps
        S["motor_until"] = now + slaps * 0.77 + 1.0 if slaps else 0.0   # real swing is 0.77 s per slap (2 x SWING_MS on the Pico); +1 s so you can see it
        S["log"] = ([{"t": time.strftime("%H:%M:%S"), "event": name, "said": S["said"], "slaps": slaps}] + S["log"])[:8]
    print(f"[brain] {name}" + (f'  MUM: "{TEXT[line]}"' if line else "") + (f"  MOTOR: slap x{slaps}" if slaps else "") + (f"  DISPENSER: treat x{treats}" if treats else ""))
    quiet = C.LAPTOP_AUDIO and sound.ready      # the laptop says it; the phone only shows her face
    if quiet:
        sound.play(line, slaps)                 # sound first: it takes the laptop a moment to start playing
    if slaps:
        swing(slaps)
    # otherwise the phone plays the line and one slap sound per swing. sim = no Pico plugged in
    await send_all(phones, {"event": line or name, "slaps": slaps, "sim": not hand.connected, "quiet": quiet})


def status():
    now = time.time()
    return {"armed": S["armed"], "inputs": {**eyes.inputs(), "writing": hand.writing}, "mood": logic.mood,
            "timers": logic.progress(now), "cooldown": max(0.0, round(logic.cool_until - now, 1)),
            "last_event": S["last_event"], "said": S["said"], "slaps": S["slaps"],
            "said_ago": round(now - S["last_time"], 1), "motor_on": now < S["motor_until"], "treats": S["treats"], "treat_on": now < S["treat_until"],
            "treat": {"given": logic.treats, "streak": round(logic.streak, 1), "need": round(logic.need, 1), "wait": max(0.0, round(logic.treat_wait_until - now, 1)), "cooldown": C.TREAT_COOLDOWN}, "log": S["log"], "phones": len(phones),
            "phone_sound": ["BLOCKED" if p.get("blocked") else str(p.get("audio")) for p in phone_sound.values()],
            "phone_wake": [str(p.get("wake", "none")) for p in phone_sound.values()], "eyes": eyes.status(), "hand": hand.status()}


TRACE = Path(__file__).parent / "debug_trace.csv"
trace = deque(maxlen=3000)      # the last 10 minutes of what the sensors saw, 5 rows a second


def trace_row(note=""):
    e, i = eyes.status(), eyes.inputs()
    d = e["d"] or {}
    trace.append(",".join([time.strftime("%H:%M:%S"), "".join(k[0].upper() if i[k] else "." for k in ("away", "down", "closed")),
                           "1" if e["face"] else "0", "1" if hand.writing else "0", logic.mood, note] +
                          [str(d.get(k, "")) for k in TRACE_KEYS] + [str(e["f"].get(k, "")) for k in ("blink", "look_down")]))


TRACE_KEYS = ("yaw", "pitch", "side", "up", "gaze", "blink", "look_down", "ear")


def trace_save():
    try:
        TRACE.write_text("time,flags(away/down/closed),face,writing,mood,event," + ",".join("d_" + k for k in TRACE_KEYS)
                         + ",raw_blink,raw_look_down\n" + "\n".join(trace) + "\n")
    except OSError:
        pass


async def loop_task(app):
    n = 0
    while True:
        await asyncio.sleep(0.1)
        n += 1
        if n % 2 == 0:
            trace_row()
        if n % 50 == 0:
            trace_save()
        if S["armed"]:
            out = logic.update(time.time(), {**eyes.inputs(), "writing": hand.writing})
            if out:
                await fire(*out)
        if dashes and n % 2 == 0:
            await send_all(dashes, status())


async def ws_handler(group, request):
    ws = web.WebSocketResponse(heartbeat=10)
    await ws.prepare(request)
    group.add(ws)
    try:
        async for msg in ws:
            if msg.type == WSMsgType.ERROR:
                break
            if msg.type == WSMsgType.TEXT and group is phones:
                try:
                    phone_sound[ws] = json.loads(msg.data)
                except ValueError:
                    pass
    finally:
        group.discard(ws)
        phone_sound.pop(ws, None)
    return ws


async def ws_phone(r): return await ws_handler(phones, r)
async def ws_dash(r): return await ws_handler(dashes, r)
async def index(_): return web.FileResponse(STATIC / "index.html")
async def dash(_): return web.FileResponse(STATIC / "dash.html")


async def event(request):                       # manual trigger: /event/look_away?slap=1
    await fire(request.match_info["name"], int(request.query.get("slap", 0)))
    return web.json_response({"ok": True})


async def api(request):
    what, q = request.match_info["what"], request.query
    if what == "status":                        # just report (the demo overlay polls this)
        pass
    elif what == "arm":
        S["armed"] = q.get("on", "1") == "1"
        logic.__init__()
    elif what == "slap":
        n = int(q.get("n", 1))
        S["slaps"], S["motor_until"] = n, time.time() + n * 0.77 + 1.0
        quiet = C.LAPTOP_AUDIO and sound.ready
        if quiet:
            sound.play(None, n)
        swing(n)
        await send_all(phones, {"slaps": n, "sim": not hand.connected, "quiet": quiet})
    elif what == "treat":
        treat(int(q.get("n", 1)), "test treat")
    elif what == "cal_eyes":                    # ?seconds=1&retries=0 for a fixed-length calibration (the overlay's START)
        eyes.calibrate(float(q.get("seconds", 1.5)), retries=int(q.get("retries", 2)))
    elif what == "cal_down":                    # look at your keyboard: learns how far down that reads
        eyes.learn_down(float(q.get("wait", 0.8)), float(q.get("seconds", 1.5)))
    elif what == "teach_eyes":                  # ?kind=closed / ?kind=down / ?forget=1
        if "forget" in q:
            eyes.forget()
        elif q.get("kind") in ("closed", "down"):
            eyes.teach(q["kind"])
    elif what == "cal_hand":
        hand.calibrate(q.get("kind", "still"))
    elif what == "sim_writing":                 # fake only the hand, keep the real webcam: ?on=1 / ?on=0 / ?off=1
        hand.sim_writing = None if "off" in q else q.get("on") == "1"
    elif what == "sim":                         # dashboard fake inputs, e.g. ?away=1&writing=0 ; ?off=1 clears
        if "off" in q:
            eyes.sim, hand.sim_writing = None, None
        else:
            eyes.sim = {k: q.get(k) == "1" for k in ("away", "down", "closed")}
            hand.sim_writing = q.get("writing") == "1"
    else:
        return web.json_response({"ok": False}, status=404)
    return web.json_response({"ok": True, **status()})


async def cam(request):                         # live annotated webcam for the dashboard
    resp = web.StreamResponse(headers={"Content-Type": "multipart/x-mixed-replace; boundary=frame"})
    await resp.prepare(request)
    try:
        while True:
            if eyes.jpeg:
                await resp.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + eyes.jpeg + b"\r\n")
            await asyncio.sleep(0.1)
    except (ConnectionResetError, asyncio.CancelledError):
        pass
    return resp


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


PUBLIC = ("/ws", "/m/", "/audio/", "/faces/")


@web.middleware
async def tunnel_guard(request, handler):
    """Anything arriving through a public tunnel (cloudflared) may only see mum's page, never the webcam or controls."""
    if "Cf-Connecting-Ip" in request.headers or "X-Forwarded-For" in request.headers:
        if request.path != "/" and not request.path.startswith(PUBLIC):
            return web.Response(status=403, text="local only")
    return await handler(request)


@web.middleware
async def fresh(request, handler):
    """Browsers must check for a newer copy every time, so a changed voice line or page is never served from a phone's cache."""
    resp = await handler(request)
    if request.method == "GET" and "Cache-Control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-cache"
    return resp


async def start_loop(app):
    app["loop_task"] = asyncio.create_task(loop_task(app))


def main():
    global eyes, hand
    ap = argparse.ArgumentParser()
    ap.add_argument("--cam", type=int, default=0)
    ap.add_argument("--port", help="Pico serial port (auto-detected if omitted)")
    ap.add_argument("--no-cam", action="store_true")
    ap.add_argument("--no-pico", "--no-xiao", dest="no_pico", action="store_true")
    ap.add_argument("--no-bluetooth", action="store_true", help="don't look for the wireless hand sensor (XIAO)")
    ap.add_argument("--http", type=int, default=8080)
    ap.add_argument("--paused", action="store_true", help="start with slapping paused (resume from the dashboard or the overlay)")
    ap.add_argument("--overlay", action="store_true", help="start paused and open the floating START / STOP button for the demo")
    a = ap.parse_args()
    S["armed"] = not (a.paused or a.overlay)
    if C.LAPTOP_AUDIO and sound.load():
        print("Sound:     from this laptop's speakers (LAPTOP_AUDIO in config.py); the phone stays silent")
    eyes = Eyes(a.cam, enabled=not a.no_cam)
    hand = Hand(a.port, enabled=not a.no_pico, bluetooth=not a.no_bluetooth)

    app = web.Application(middlewares=[tunnel_guard, fresh])
    app.on_startup.append(start_loop)
    app.router.add_get("/", index)
    app.router.add_get("/dash", dash)
    app.router.add_get("/ws", ws_phone)
    app.router.add_get("/ws/dash", ws_dash)
    app.router.add_get("/cam", cam)
    app.router.add_get("/event/{name}", event)
    app.router.add_get("/api/{what}", api)
    app.router.add_static("/", STATIC)
    print(f"Phone:     http://{local_ip()}:{a.http}\nDashboard: http://localhost:{a.http}/dash")
    if a.overlay:
        import subprocess, sys
        subprocess.Popen([sys.executable, str(Path(__file__).parent / "overlay.py"), str(a.http)])
        print("Overlay:   START / STOP button is in the top right corner of the screen (paused until you press START)")
    web.run_app(app, host="0.0.0.0", port=a.http, print=None, shutdown_timeout=1.0)   # Ctrl+C stops it at once, even with pages open


if __name__ == "__main__":
    main()
