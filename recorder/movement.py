"""
movement.py — Frame-based motion scoring using exponential moving average.

Privacy guarantee: No frames are stored or transmitted. Only a single
scalar float (the mean absolute difference) leaves this module.
"""

import cv2
import numpy as np

FRAME_WIDTH = 160
FRAME_HEIGHT = 120
EMA_ALPHA = 0.1  # weight given to the newest frame in the running average


def compute_movement_score(frame: np.ndarray, avg: np.ndarray | None) -> tuple[float, np.ndarray]:
    """
    Compute a movement score from a raw BGR webcam frame.

    Pipeline:
        1. Resize to (FRAME_WIDTH x FRAME_HEIGHT)
        2. Convert to grayscale float32
        3. Update exponential moving average
        4. Score = mean absolute difference between frame and avg

    Returns:
        (score, updated_avg) — score is a non-negative float; avg is the
        updated running average to pass in on the next call.

    Privacy note: the input frame is never persisted or forwarded;
    only the scalar score is returned.
    """
    small = cv2.resize(frame, (FRAME_WIDTH, FRAME_HEIGHT))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32)

    if avg is None:
        # Warm-start: first frame defines the baseline, score is 0
        return 0.0, gray.copy()

    # Update EMA: avg = (1 - alpha) * avg + alpha * frame
    updated_avg = (1.0 - EMA_ALPHA) * avg + EMA_ALPHA * gray

    score = float(np.mean(np.abs(gray - avg)))
    return score, updated_avg
