"""The decision rules. Pure logic, no hardware: feed it what the sensors see, it says when to slap
and when you have earned a sweet."""
import config as C

LIMIT = {"closed": C.CLOSED_LIMIT, "down": C.DOWN_LIMIT, "away": C.AWAY_LIMIT}
EVENT = {"closed": "asleep", "down": "stop_writing", "away": "look_away"}
ORDER = ["closed", "down", "away"]


class Logic:
    def __init__(self):
        self.since = {k: None for k in ORDER}
        self.cool_until = 0.0
        self.mood = "ok"
        # treats: `streak` seconds of focus so far, `need` seconds for the next sweet
        self.streak, self.need, self.treats = 0.0, C.TREAT_AFTER, 0
        self._last = self._off_since = None
        self._proud_until = 0.0
        self.treat_wait_until = 0.0      # no counting towards the next sweet until then

    def update(self, now, i):
        """i = {face, away, down, closed, writing} booleans.
        Returns (event_name, slap_count) when something should happen, else None.
        The event "treat" means: drop a sweet."""
        writing = i["writing"]
        dt = 0.0 if self._last is None else min(now - self._last, 0.5)
        self._last = now
        closed = i["face"] and i["closed"] and not i["down"]
        down = i["face"] and i["down"]
        away = i["away"] and not down and not closed
        active = {"closed": closed and not writing,   # writing overrides everything
                  "down": down and not writing,
                  "away": away and not writing}
        for k in ORDER:
            if active[k]:
                if self.since[k] is None:
                    self.since[k] = now
            else:
                self.since[k] = None

        # lock-in streak. Focused = writing, or a real face with eyes on the lecture.
        focused = writing or (i["face"] and i.get("live", True) and not (i["away"] or i["down"] or i["closed"]))
        if not focused:
            if self._off_since is None:
                self._off_since = now
            if now - self._off_since > C.TREAT_GRACE:        # a blink or a glance is free; drifting off costs
                self.streak = max(0.0, self.streak - dt * C.TREAT_DRAIN)
        else:
            self._off_since = None
            if now >= self.cool_until and now >= self.treat_wait_until:   # no credit while mum is telling you off, or just after a sweet
                self.streak += dt

        if now < self.cool_until:
            return None
        for k in ORDER:
            if self.since[k] is not None and now - self.since[k] >= LIMIT[k]:
                self.cool_until = now + C.COOLDOWN
                self.since = {x: None for x in ORDER}
                self.mood = EVENT[k]
                self.streak, self._proud_until = 0.0, 0.0    # a slap wipes the streak
                return EVENT[k], C.SLAPS[EVENT[k]]
        if C.TREAT_AFTER and self.streak >= self.need:
            self.streak, self.treats = 0.0, self.treats + 1
            self.need = min(self.need * C.TREAT_GROWTH, C.TREAT_MAX)
            self.mood, self._proud_until = "treat", now + C.TREAT_SHOW
            self.treat_wait_until = now + C.TREAT_COOLDOWN
            return "treat", 0
        if now < self._proud_until:
            return None
        mood = "writing" if writing else "ok"
        if mood != self.mood:
            self.mood = mood
            return mood, 0
        return None

    def progress(self, now):
        """0..1 for each timer, for the dashboard bars."""
        p = {k: 0.0 if self.since[k] is None else min(1.0, (now - self.since[k]) / LIMIT[k]) for k in ORDER}
        p["treat"] = min(1.0, self.streak / self.need) if C.TREAT_AFTER else 0.0
        return p
