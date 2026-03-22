"""
recorder.py — Background process: captures webcam frames, computes movement
scores, and writes them to SQLite.

Usage:
    uv run recorder                 # auto-detect camera
    uv run recorder --camera 1      # use a specific camera index
    python recorder/recorder.py     # also works from the project root

Privacy guarantee: No frames are stored or transmitted at any point.
Only scalar movement scores are persisted via database.insert_score().
"""

import argparse
import os
import sys
import time

import cv2

try:
    # Installed as a package (uv run recorder)
    from recorder.movement import compute_movement_score
    from recorder.database import insert_score
except ImportError:
    # Direct execution: python recorder/recorder.py
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from movement import compute_movement_score  # type: ignore[no-redef]
    from database import insert_score            # type: ignore[no-redef]

SAMPLE_INTERVAL = 1.0   # seconds between samples
LOG_EVERY = 10          # print a status line every N samples
MAX_PROBE = 10          # highest camera index to probe during auto-detection


def _find_camera() -> int | None:
    """
    Probe camera indices 0‥MAX_PROBE and return the first one that opens.
    Suppresses OpenCV's own warnings during probing by temporarily redirecting
    stderr is not possible cleanly, so we just try silently via isOpened().
    """
    # Suppress the noisy V4L2 / FFMPEG warnings while probing
    os.environ.setdefault("OPENCV_LOG_LEVEL", "SILENT")

    for idx in range(MAX_PROBE):
        cap = cv2.VideoCapture(idx)
        opened = cap.isOpened()
        cap.release()
        if opened:
            return idx
    return None


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="recorder",
        description="MotionWatch — webcam movement recorder",
    )
    p.add_argument(
        "--camera",
        type=int,
        default=None,
        metavar="N",
        help="Camera index to use (default: auto-detect)",
    )
    return p.parse_args()


def run() -> None:
    args = _parse_args()

    if args.camera is not None:
        camera_index = args.camera
        print(f"Using camera index {camera_index} (from --camera flag).")
    else:
        print("Auto-detecting camera…", end=" ", flush=True)
        camera_index = _find_camera()
        if camera_index is None:
            print("none found.\n")
            print("[ERROR] No accessible camera detected.")
            print()
            print("Troubleshooting tips:")
            print("  • On WSL2: USB cameras require usbipd passthrough.")
            print("    See: https://learn.microsoft.com/en-us/windows/wsl/connect-usb")
            print("  • Try a specific index:  uv run recorder --camera 0")
            print("  • List devices:          ls /dev/video*")
            sys.exit(1)
        print(f"found camera {camera_index}.")

    cap = cv2.VideoCapture(camera_index, cv2.CAP_V4L2)
    if not cap.isOpened():
        print(f"[ERROR] Camera index {camera_index} could not be opened.")
        sys.exit(1)

    # Force MJPEG format — required for reliable streaming over USB/IP (WSL2).
    # The default YUV format often causes select() timeouts in this setup.
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    print("MotionWatch recorder started.  Press Ctrl+C to stop.")
    print(f"  Camera          : index {camera_index}")
    print(f"  Sample interval : {SAMPLE_INTERVAL}s")
    print(f"  Database        : data/movement.db")
    print()

    avg = None
    n = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("[WARN] Frame capture failed — retrying…")
                time.sleep(0.5)
                continue

            score, avg = compute_movement_score(frame, avg)

            # Skip the very first sample (EMA warm-up, score is always 0)
            if n > 0:
                insert_score(score)

            n += 1
            if n % LOG_EVERY == 0:
                ts = time.strftime("%H:%M:%S")
                print(f"[{ts}] sample={n:>6}  score={score:7.3f}")

            time.sleep(SAMPLE_INTERVAL)

    except KeyboardInterrupt:
        print(f"\nStopped after {n} samples.")
    finally:
        cap.release()


if __name__ == "__main__":
    run()
