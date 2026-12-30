"""HyprMotion: local webcam gesture controller for Hyprland Lua."""
import argparse
from pathlib import Path
import sys
import time

import cv2
import mediapipe as mp

from controls import PoseGate, SwipeGate, PinchGate, ScrollGate, pinch_ratio, distance
from desktop import Desktop, MouseInput


MODEL = Path(__file__).resolve().parent / "models" / "gesture_recognizer.task"
CONNECTIONS = [(0,1),(1,2),(2,3),(3,4),(0,5),(5,6),(6,7),(7,8),
               (5,9),(9,10),(10,11),(11,12),(9,13),(13,14),(14,15),
               (15,16),(13,17),(17,18),(18,19),(19,20),(0,17)]
POSES = {"Victory", "ILoveYou", "Open_Palm", "Thumb_Up", "Thumb_Down", "Closed_Fist"}


def parse_args():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--camera", default="/dev/video2", help="V4L2 camera path or index")
    p.add_argument("--model", type=Path, default=MODEL)
    p.add_argument("--monitor", help="Hyprland monitor name, default focused")
    p.add_argument("--confidence", type=float, default=0.70)
    p.add_argument("--hold", type=float, default=0.50)
    p.add_argument("--smoothing", type=float, default=0.55)
    p.add_argument("--cursor-hz", type=float, default=12)
    p.add_argument("--input", choices=["none", "ydotool", "evdev"], default="none",
                   help="Optional click/drag backend; evdev also supports wheel scrolling")
    p.add_argument("--swipes", action="store_true", help="Replace palm cycle with directional swipes")
    p.add_argument("--scroll-mode", action="store_true", help="Replace Victory workspace action with V gesture wheel scrolling (evdev)")
    p.add_argument("--preview-only", action="store_true", help="Never send desktop or input actions")
    p.add_argument("--headless", action="store_true", help="No preview window; Ctrl+C to stop")
    args = p.parse_args()
    if not 0 < args.confidence <= 1 or not 0 < args.smoothing <= 1 or args.cursor_hz <= 0 or args.hold < 0:
        p.error("Invalid confidence, smoothing, hold or cursor-hz")
    if args.scroll_mode and args.input != "evdev":
        p.error("--scroll-mode requires --input evdev")
    return args


def draw(frame, hand):
    h, w = frame.shape[:2]
    points = [(int(p.x*w), int(p.y*h)) for p in hand]
    for a, b in CONNECTIONS:
        cv2.line(frame, points[a], points[b], (70, 220, 100), 2)
    for point in points:
        cv2.circle(frame, point, 4, (255, 80, 255), -1)


def label(frame, text, y, color=(230, 240, 230)):
    cv2.putText(frame, text, (12, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0,0,0), 4)
    cv2.putText(frame, text, (12, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 1, cv2.LINE_AA)


def main():
    args = parse_args()
    if not args.model.is_file():
        raise RuntimeError(f"Model not found: {args.model}. See README.")
    desktop = Desktop(args.preview_only, args.monitor, args.smoothing, hz=args.cursor_hz)
    mouse = MouseInput(args.input, args.preview_only)
    recognizer = None
    cap = None
    try:
        options = mp.tasks.vision.GestureRecognizerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(args.model)),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_hands=1,
        )
        recognizer = mp.tasks.vision.GestureRecognizer.create_from_options(options)
        source = int(args.camera) if args.camera.isdigit() else args.camera
        cap = cv2.VideoCapture(source, cv2.CAP_V4L2)
        if not cap.isOpened():
            raise RuntimeError(f"Could not open {args.camera}")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        cap.set(cv2.CAP_PROP_FPS, 30)
        gate = PoseGate(hold=args.hold)
        swipe = SwipeGate()
        pinch = PinchGate()
        scroll = ScrollGate()
        paused = False
        scroll_mode = args.scroll_mode
        arm_until = 0.0
        previous_timestamp = -1
        status = "Ready"
        start = time.monotonic()
        print("Ready. Fist: pause/resume; Q or Ctrl+C: quit. P: pause; S: scroll mode.")
        while True:
            ok, frame = cap.read()
            if not ok:
                print("Camera stopped or disconnected.")
                break
            now = time.monotonic()
            frame = cv2.flip(frame, 1)
            h, w = frame.shape[:2]
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            stamp = max(previous_timestamp + 1, int((now-start)*1000))
            previous_timestamp = stamp
            result = recognizer.recognize_for_video(image, stamp)
            hand = result.hand_landmarks[0] if result.hand_landmarks else None
            g = result.gestures[0][0] if result.gestures and result.gestures[0] else None
            name = g.category_name if g is not None else "No hand"
            score = g.score if g is not None else 0.0
            pose = name if hand and score >= args.confidence else None

            # A fist is always available to pause/re-enable pointer and commands.
            pointing = pose == "Pointing_Up" and not paused
            if pointing and not pinch.pressed:
                arm_until = now + 0.95
            ratio = pinch_ratio(hand, w/h) if hand else None
            # Only an extended index can initiate a pinch; a fist never clicks.
            extended = bool(hand and distance(hand[0], hand[8], w/h)
                            > 0.75 * distance(hand[0], hand[9], w/h))
            armed = bool(mouse.available and hand and not paused and pose != "Closed_Fist"
                         and (pinch.pressed or (now < arm_until and extended)))
            event = pinch.update(ratio, now, armed)
            if event == "down":
                mouse.button(True)
                status = "Pinch held"
            elif event == "up":
                mouse.button(False)
                arm_until = 0
                status = "Released"
            if hand and (pointing or pinch.pressed) and not paused:
                desktop.move(hand[8].x, hand[8].y, now)
            else:
                desktop.reset_pointer()
                if not hand:
                    arm_until = 0

            # Optional directional swipes replace Open_Palm's static action.
            swipe_point = (hand[0].x, hand[0].y) if (
                args.swipes and hand and pose == "Open_Palm" and not paused and not pinch.pressed
            ) else None
            direction = swipe.update(swipe_point, now)
            if direction and desktop.focus(direction):
                status = f"Focus {direction}"
            # V gesture is either next workspace or wheel scrolling, never both.
            scroll_y = (hand[8].y + hand[12].y) / 2 if (
                scroll_mode and hand and pose == "Victory" and not paused and not pinch.pressed
            ) else None
            ticks = scroll.update(scroll_y)
            if ticks:
                mouse.scroll(ticks)
                status = "Scrolling"
            candidate = pose if pose in POSES else None
            if candidate != "Closed_Fist" and (
                paused or pinch.pressed or (args.swipes and candidate == "Open_Palm")
                or (scroll_mode and candidate == "Victory")
            ):
                candidate = None
            fired = gate.update(candidate, now)
            if fired == "Closed_Fist":
                paused = not paused
                mouse.button(False)
                pinch.update(None, now, False)
                arm_until = 0
                status = "Paused" if paused else "Resumed"
                print(status)
            elif fired and not paused:
                if desktop.action(fired):
                    status = fired

            if not args.headless:
                if hand:
                    draw(frame, hand)
                margin = desktop.margin
                cv2.rectangle(frame, (int(w*margin), int(h*margin)),
                              (int(w*(1-margin)), int(h*(1-margin))), (100,100,100), 1)
                label(frame, f"{name}  {score:.0%}", 25)
                mode = "PAUSED" if paused else ("PREVIEW" if args.preview_only else "ACTIVE")
                label(frame, f"{mode} | {status}", 48, (0,210,255))
                label(frame, f"Input: {args.input} | V: {'Scroll' if scroll_mode else 'Workspace'}", h-30)
                label(frame, "Q Quit | P Pause | S Scroll mode", h-10)
                cv2.imshow("HyprMotion", frame)
                key = cv2.waitKey(1) & 0xff
                if key == ord("q"):
                    break
                if key == ord("p"):
                    paused = not paused
                    mouse.button(False)
                    pinch.update(None, now, False)
                    gate.reset()
                    arm_until = 0
                    status = "Paused" if paused else "Resumed"
                if key == ord("s") and args.input == "evdev":
                    scroll_mode = not scroll_mode
                    gate.reset()
                    scroll.update(None)
        return 0
    finally:
        mouse.close()
        if cap is not None:
            cap.release()
        if recognizer is not None:
            recognizer.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as exc:
        print(f"HyprMotion: {exc}", file=sys.stderr)
        sys.exit(1)
