# HyprMotion

An independently implemented, local computer-vision controller for Linux / Hyprland
(Lua dispatchers; tested by the user with Hyprland 0.57 for the earlier prototype).
The consolidated version has automated state-machine tests but has not been run
against the user's real webcam or compositor yet.

## What is in this package?

- `main.py`: camera capture, MediaPipe inference, skeleton and live status overlay,
  controls wiring and command line options.
- `controls.py`: pose debounce, swipe, pinch hysteresis and scrolling state machines.
- `desktop.py`: Hyprland cursor/focus/workspace operations, WirePlumber volume control,
  optional virtual mouse button/wheel interfaces.
- `tests/test_controls.py`: unit tests for state machines.
- `requirements.txt`: baseline third-party Python dependencies.
- `models/`: local empty directory for the Google MediaPipe model (not redistributed).

This is **not** a fork or clone of GestureOS.in or the other similarly named
repository. It continues the earlier independently built camera/controller/mouse
prototype. No Hyprland, Quickshell, startup or system configuration is edited by the app.

## Install in a separate directory

Extract the zip into your Projects directory, leaving the existing GestureOS project
untouched. From the extracted HyprMotion folder:

```sh
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements.txt
```

Reuse the model downloaded in the earlier project (adjust the path if you moved it):

```sh
cp ~/Desktop/Projects/GestureOS/models/gesture_recognizer.task models/
```

Alternatively, download the published version 1 model directly:

```sh
curl -fL https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task -o models/gesture_recognizer.task
```

The code expects the modern MediaPipe Tasks API, not the older `mp.solutions` API.
The dependencies are intentionally not pinned to versions we have not verified
on the target laptop. After a successful run, record your working environment
with `uv pip freeze > requirements-lock.txt`.

### Start with preview mode, then enable live actions

```sh
python main.py --preview-only
python main.py
```

The commands above are alternatives: quit the first process before starting the next.
Preview mode logs actions without touching the desktop. The normal default
camera is `/dev/video2` (the Zebronics in this session).

If device enumeration changes after reboot, use `v4l2-ctl --list-devices`, or find
the stable camera path in `/dev/v4l/by-id/`, then supply `--camera PATH`.

Use **Q** with the preview window focused to exit, or **Ctrl+C** from the launching terminal.
P pauses/resumes all actions. Holding a fist also toggles pause/resume.
The script releases any held virtual button on normal exit, interruption or camera loss.

## Gesture mapping

| Gesture | Mode | Action |
| --- | --- | --- |
| Victory (V sign) | Default | Next workspace |
| ILoveYou (thumb, index, pinky) | Default | Previous workspace |
| Thumbs up | All | Volume +5%, capped at 100% |
| Thumbs down | All | Volume -5% |
| Pointing up | All | Move cursor with index fingertip |
| Open palm | Default | Cycle window focus, same workspace |
| Closed fist | All | Pause/resume all actions |
| Open palm swipe | `--swipes` | Focus adjacent window (left/right/up/down), replaces palm cycling |
| Pinch thumb and index after pointing | Optional input backend | Left click (release immediately) or hold and move to drag |
| Victory + vertical movement | Scroll mode with evdev | Wheel scroll, temporarily replaces next workspace |

Static poses must remain above the confidence threshold for 0.5 seconds and
must be released for a sustained interval before the same action can fire again.
When paused, only the fist or P can resume. A brief drop in confidence does not
immediately re-arm a fired pose.

Pinching is intentionally armed for a short period after pointing. You cannot
click by merely making an arbitrary pinch while another gesture is active.
Pinch distance is normalized by hand size and uses separate open/close thresholds.
For drag: point at target, pinch and hold, move while pinched, then release.
The actual pinch calibration may need adjustment with your camera and hand posture.
Try the optional input backend in a safe, non-sensitive window first.

## Optional click and drag

The base app works without virtual input permissions. Hyprland moves the pointer
directly, but synthetic mouse-button events need a separate input backend.

### Option A: ydotool (click + drag)

On Arch Linux the packaged ydotool has a user service and a uinput udev rule:

```sh
sudo pacman -S --needed ydotool
systemctl --user start ydotool.service
```

If pacman reports dependency or shared-library problems, stop and resolve them
rather than doing a partial upgrade. If the service cannot access /dev/uinput,
check its journal (`journalctl --user -u ydotool.service -n 30`) and log out/in
if needed to pick up the packaged device permissions. Do not chmod /dev/uinput
to world-writable or run the camera program as root.

Start with preview then live:

```sh
python main.py --input ydotool --preview-only
python main.py --input ydotool
```

The app checks the daemon with the no-event `ydotool click 0x00` command before
starting. This backend uses left-button down/up events and does not provide wheel
scrolling in this implementation. Stop the user daemon after use if you do not
need it: `systemctl --user stop ydotool.service`. It was started, not enabled
for startup. A daemon/socket with permission to emit input is powerful; never
make its socket publicly writable.

### Option B: evdev (click + drag + true wheel scrolling)

If your user already has appropriate /dev/uinput permissions (for example from
a trusted distribution-provided uinput rule), you can use Python's evdev UInput
instead of ydotool. Do not open /dev/uinput permissions to other users.

```sh
uv pip install evdev
python main.py --input evdev --preview-only
python main.py --input evdev
```

This creates a virtual mouse only; it does not inject keyboard events. Press
**S** in the preview window to switch between V-sign workspace switching and
V-sign vertical wheel scrolling. Or start already in the scroll mode:

```sh
python main.py --input evdev --scroll-mode
```

This requires actual device access. If initialization fails, use default mode
(no injected clicks) and diagnose permissions separately. The optional input
backend has not been live-tested in this package.

## Directional window focus

```sh
python main.py --swipes
```

Hold an open palm facing the camera, then swipe in the direction you want to
focus. This replaces the static palm-cycle action, avoiding the two competing.
The model tracks wrist displacement across frames; a direction must dominate
over the other axis. Sensitivity and calibration are preliminary.

## Tuning and headless mode

```sh
python main.py --smoothing 0.7 --cursor-hz 14
python main.py --confidence 0.65 --hold 0.65
python main.py --monitor eDP-1
python main.py --headless
```

The first command makes cursor movement more responsive at the expense of jitter.
The earlier prototype used 0.35 smoothing at 10 updates/sec; the new defaults
are 0.55 and 12. Your camera was measured at around 14.5 FPS, so the camera and
inference time remain a limiting factor. `hyprctl` calls are synchronous and
are throttled; this is a prototype, not a low-latency input daemon.

For headless mode, use Ctrl+C and the fist pause toggle. There is no automatic
startup installation. The monitor bounds are captured at startup; restart if you
reconfigure monitors. The webcam runs locally and frames are not saved/uploaded.

## Tests

```sh
python -m unittest discover -s tests -v
```

These tests cover hold/release, brief confidence dropouts, pinch press/release
and hand loss, swipe gating, and wheel direction. They do not verify live
MediaPipe behavior, uinput permissions, or the compositor in this environment.

## What's not included yet

Quickshell-native indicator, personalized gesture training, contextual application
profiles, an installer and automatic startup. The app currently provides an OpenCV
preview/HUD and manual headless mode instead. These can be added without changing
the underlying gesture state machines.

## Technical references

- MediaPipe Gesture Recognizer: https://developers.google.com/edge/mediapipe/solutions/vision/gesture_recognizer
- Hyprland Lua dispatchers: https://wiki.hypr.land/0.57.0/configuring/core/dispatchers/
- ydotool Arch manual: https://man.archlinux.org/man/ydotool.1
- Arch ydotool package: https://archlinux.org/packages/extra/x86_64/ydotool/
