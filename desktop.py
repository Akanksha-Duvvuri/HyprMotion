"""Hyprland and optional Linux uinput backends."""
import json
import shutil
import subprocess
from time import monotonic


class Desktop:
    def __init__(self, preview=False, monitor_name=None, smoothing=0.55,
                 margin=0.15, hz=12):
        self.preview = preview
        self.smoothing = smoothing
        self.margin = margin
        self.interval = 1 / hz
        self.last_update = 0.0
        self.position = None
        self.warned = set()
        self.pointer_ok = True
        if preview:
            self.bounds = (0, 0, 1920, 1080)
        else:
            raw = subprocess.check_output(
                ["hyprctl", "-j", "monitors"], text=True, timeout=4
            )
            monitors = json.loads(raw)
            choices = [m for m in monitors if not m.get("disabled", False)]
            if monitor_name:
                monitor = next((m for m in choices if m["name"] == monitor_name), None)
            else:
                monitor = next((m for m in choices if m.get("focused")), None)
                monitor = monitor or (choices[0] if choices else None)
            if monitor is None:
                raise RuntimeError("No matching active Hyprland monitor")
            w, h = monitor["width"], monitor["height"]
            if monitor.get("transform", 0) in (1, 3, 5, 7):
                w, h = h, w
            scale = monitor.get("scale", 1)
            self.bounds = (monitor["x"], monitor["y"], round(w/scale), round(h/scale))
            print(f"Monitor: {monitor['name']} / logical bounds {self.bounds}")

    def run(self, command, quiet=False):
        if self.preview:
            if not quiet:
                print("[preview]", " ".join(command))
            return True
        try:
            result = subprocess.run(command, text=True, capture_output=True, timeout=2)
            if result.returncode:
                raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "command failed")
            if command[:2] == ["hyprctl", "dispatch"] and result.stdout.strip() != "ok":
                raise RuntimeError(result.stdout.strip() or "unexpected dispatcher response")
            return True
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            key = tuple(command[:2])
            if key not in self.warned:
                self.warned.add(key)
                print(f"Desktop action failed: {key}: {exc}")
            return False

    def action(self, pose):
        commands = {
            "Victory": ["hyprctl", "dispatch", 'hl.dsp.focus({ workspace = "+1" })'],
            "ILoveYou": ["hyprctl", "dispatch", 'hl.dsp.focus({ workspace = "-1" })'],
            "Open_Palm": ["hyprctl", "dispatch", "hl.dsp.window.cycle_next()"],
            "Thumb_Up": ["wpctl", "set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"],
            "Thumb_Down": ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"],
        }
        if pose in commands:
            return self.run(commands[pose])
        return False

    def focus(self, direction):
        if direction in {"l", "r", "u", "d"}:
            return self.run(["hyprctl", "dispatch",
                             f'hl.dsp.focus({{ direction = "{direction}" }})'])
        return False

    def move(self, x, y, now=None):
        if not self.pointer_ok:
            return
        now = monotonic() if now is None else now
        if now - self.last_update < self.interval:
            return
        self.last_update = now
        ox, oy, w, h = self.bounds
        def scale(value):
            return max(0., min(1., (value-self.margin)/(1-2*self.margin)))
        tx, ty = ox + scale(x)*(w-1), oy + scale(y)*(h-1)
        if self.position is None:
            self.position = tx, ty
        else:
            px, py = self.position
            self.position = (px + self.smoothing*(tx-px), py + self.smoothing*(ty-py))
        sx, sy = map(round, self.position)
        if not self.run(["hyprctl", "dispatch",
                         f"hl.dsp.cursor.move({{ x = {sx}, y = {sy} }})"], quiet=True):
            self.pointer_ok = False
            print("Cursor output disabled after dispatcher error.")

    def reset_pointer(self):
        self.position = None


class MouseInput:
    """Optional, explicit opt-in button/wheel backend. Never uses sudo."""
    def __init__(self, backend, preview=False):
        self.backend = backend
        self.preview = preview
        self.ui = self.ecodes = None
        self.held = False
        self.available = backend != "none"
        if preview or not self.available:
            return
        if backend == "ydotool":
            if not shutil.which("ydotool"):
                raise RuntimeError("ydotool is not installed")
            # No input event: verify that the daemon is reachable.
            subprocess.run(["ydotool", "click", "0x00"], check=True, timeout=3)
        elif backend == "evdev":
            try:
                from evdev import UInput, ecodes as e
                self.ecodes = e
                self.ui = UInput({
                    e.EV_KEY: [e.BTN_LEFT],
                    e.EV_REL: [e.REL_X, e.REL_Y, e.REL_WHEEL],
                }, name="HyprMotion Virtual Mouse")
            except (ImportError, OSError) as exc:
                raise RuntimeError("evdev or /dev/uinput access unavailable. "
                                   "See README; don't run the camera app as root.") from exc

    def button(self, down):
        if not self.available or self.held == down:
            return
        if self.preview:
            print("[preview] left button", "down" if down else "up")
        elif self.backend == "ydotool":
            subprocess.run(["ydotool", "click", "0x40" if down else "0x80"],
                           check=True, timeout=2)
        else:
            self.ui.write(self.ecodes.EV_KEY, self.ecodes.BTN_LEFT, int(down))
            self.ui.syn()
        self.held = down

    def scroll(self, ticks):
        if self.backend != "evdev" or not ticks:
            return
        if self.preview:
            print("[preview] wheel", ticks)
        else:
            self.ui.write(self.ecodes.EV_REL, self.ecodes.REL_WHEEL, ticks)
            self.ui.syn()

    def close(self):
        try:
            self.button(False)
        except (OSError, subprocess.SubprocessError) as exc:
            print("Could not release virtual button:", exc)
        finally:
            if self.ui is not None:
                self.ui.close()
