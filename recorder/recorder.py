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
    from recorder.capture import open_camera
except ImportError:
    # Direct execution: python recorder/recorder.py
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from movement import compute_movement_score  # type: ignore[no-redef]
    from database import insert_score            # type: ignore[no-redef]
    from capture import open_camera              # type: ignore[no-redef]

SAMPLE_INTERVAL = 1.0   # seconds between samples
LOG_EVERY = 10          # print a status line every N samples
MAX_PROBE = 10          # highest camera index to probe during auto-detection


def _find_camera() -> int | None:
    """
    Probe camera indices 0‥MAX_PROBE using the MSMF backend.
    Returns the first index that opens and delivers a valid frame.
    """
    os.environ.setdefault("OPENCV_LOG_LEVEL", "SILENT")

    for idx in range(MAX_PROBE):
        cap = cv2.VideoCapture(idx, cv2.CAP_MSMF)
        if cap.isOpened():
            ret, _ = cap.read()
            cap.release()
            if ret:
                return idx
        else:
            cap.release()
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
            print("  • Try a specific index:  uv run recorder --camera 0")
            print("  • List devices:          Get-PnpDevice -Class Camera  (PowerShell)")
            sys.exit(1)
        print(f"found camera {camera_index}.")

    n = 0
    try:
        with open_camera(camera_index) as cap:
            print("MotionWatch recorder started.  Press Ctrl+C to stop.")
            print(f"  Camera          : index {camera_index}")
            print(f"  Backend         : {cap.backend}")
            print(f"  Sample interval : {SAMPLE_INTERVAL}s")
            print(f"  Database        : data/movement.db")
            print()

            avg = None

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

    except RuntimeError as exc:
        print(exc)
        sys.exit(1)
    except KeyboardInterrupt:
        print(f"\nStopped after {n} samples.")


if __name__ == "__main__":
    run()
