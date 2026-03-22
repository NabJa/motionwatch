"""
capture.py — Camera-open strategies for Windows native.

Tries MSMF (shared via Camera Frame Server) first.
Falls back to WinRT MediaCapture with SharedReadOnly if MSMF fails.

Privacy guarantee: no frames are stored or transmitted.
"""

from __future__ import annotations

import asyncio
import threading
from contextlib import contextmanager
from typing import Generator

import cv2
import numpy as np


class _MSMFCapture:
    """Thin wrapper around cv2.VideoCapture that adds a .backend attribute."""

    backend: str = "msmf"

    def __init__(self, cap: cv2.VideoCapture) -> None:
        self._cap = cap

    def read(self) -> tuple[bool, np.ndarray | None]:
        return self._cap.read()

    def release(self) -> None:
        self._cap.release()


@contextmanager
def open_camera(index: int) -> Generator[_MSMFCapture | "_WinRTCapture", None, None]:
    """
    Open the camera at `index` in a mode compatible with other apps.

    Tries MSMF first (Windows Camera Frame Server shared access).
    Falls back to WinRT MediaCapture SharedReadOnly if MSMF fails.

    Usage:
        with open_camera(0) as cap:
            ret, frame = cap.read()
            print(cap.backend)  # "msmf" or "winrt"
    """
    cap = cv2.VideoCapture(index, cv2.CAP_MSMF)
    if cap.isOpened():
        ret, _ = cap.read()
        if ret:
            msmf = _MSMFCapture(cap)
            try:
                yield msmf
            finally:
                msmf.release()
            return
    cap.release()

    # MSMF failed — try WinRT fallback
    try:
        winrt_cap = _WinRTCapture(index)
    except Exception as exc:
        raise RuntimeError(
            f"[ERROR] Could not open camera index {index} in shared mode.\n"
            "  • Ensure no app has the camera locked exclusively via an older DirectShow driver.\n"
            "  • Try a specific index:  uv run recorder --camera 0\n"
            "  • List devices:          Get-PnpDevice -Class Camera  (PowerShell)"
        ) from exc

    try:
        yield winrt_cap
    finally:
        winrt_cap.release()


class _WinRTCapture:
    """Placeholder — implemented in Task 4."""

    backend: str = "winrt"

    def __init__(self, index: int) -> None:
        raise NotImplementedError("_WinRTCapture not yet implemented")

    def read(self) -> tuple[bool, np.ndarray | None]: ...

    def release(self) -> None: ...
