"""Pure gesture state machines; no camera or desktop dependencies."""
from dataclasses import dataclass
from math import hypot


@dataclass
class PoseGate:
    hold: float = 0.5
    release: float = 0.35
    candidate: str | None = None
    since: float = 0.0
    latched: str | None = None
    away_since: float | None = None

    def update(self, pose, now):
        """Fire once when a pose is stable; require sustained release."""
        if self.latched is not None:
            if pose == self.latched:
                self.away_since = None
                return None
            if self.away_since is None:
                self.away_since = now
            if now - self.away_since < self.release:
                return None
            self.latched = None
            self.away_since = None
            self.candidate = None
        if pose != self.candidate:
            self.candidate, self.since = pose, now
        if pose is not None and now - self.since >= self.hold:
            self.latched = pose
            return pose
        return None

    def reset(self):
        self.candidate = self.latched = self.away_since = None


@dataclass
class SwipeGate:
    threshold: float = 0.18
    duration: float = 0.9
    origin: tuple | None = None
    start: float = 0
    fired: bool = False
    away_since: float | None = None

    def update(self, point, now):
        if point is None:
            if self.away_since is None:
                self.away_since = now
            if now - self.away_since >= 0.35:
                self.origin = None
                self.fired = False
            return None
        self.away_since = None
        if self.fired:
            return None
        if self.origin is None or now - self.start > self.duration:
            self.origin, self.start = point, now
            return None
        dx, dy = point[0] - self.origin[0], point[1] - self.origin[1]
        if max(abs(dx), abs(dy)) < self.threshold:
            return None
        # A diagonal needs a clearly dominant axis.
        if abs(dx) > 1.3 * abs(dy):
            direction = "r" if dx > 0 else "l"
        elif abs(dy) > 1.3 * abs(dx):
            direction = "d" if dy > 0 else "u"
        else:
            return None
        self.fired = True
        return direction


@dataclass
class PinchGate:
    close_ratio: float = 0.25
    open_ratio: float = 0.42
    hold: float = 0.12
    pressed: bool = False
    close_since: float | None = None

    def update(self, ratio, now, armed):
        """Return 'down' or 'up'; use hysteresis and an intentional arm."""
        if ratio is None or not armed:
            self.close_since = None
            if self.pressed:
                self.pressed = False
                return "up"
            return None
        if self.pressed:
            if ratio >= self.open_ratio:
                self.pressed = False
                self.close_since = None
                return "up"
            return None
        if ratio > self.close_ratio:
            self.close_since = None
        elif self.close_since is None:
            self.close_since = now
        elif now - self.close_since >= self.hold:
            self.pressed = True
            return "down"
        return None


def distance(a, b, aspect):
    return hypot((a.x - b.x) * aspect, a.y - b.y)


def pinch_ratio(hand, aspect):
    # Wrist-to-middle-knuckle length makes the threshold scale-independent.
    scale = distance(hand[0], hand[9], aspect)
    if scale < 1e-5:
        return None
    return distance(hand[4], hand[8], aspect) / scale


@dataclass
class ScrollGate:
    step: float = 0.055
    anchor: float | None = None

    def update(self, y):
        if y is None:
            self.anchor = None
            return 0
        if self.anchor is None:
            self.anchor = y
            return 0
        delta = y - self.anchor
        ticks = int(delta / self.step)
        if ticks:
            self.anchor += ticks * self.step
        # Upward finger motion scrolls upward (positive Linux wheel value).
        return max(-3, min(3, -ticks))
