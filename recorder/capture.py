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
    """
    WinRT MediaCapture wrapper with SharedReadOnly mode.

    Uses a dedicated background thread with a persistent STA asyncio event loop.
    Microsoft requires MediaCapture.initialize_async to run on an STA thread.
    The caller (main recorder thread, MTA) dispatches async setup calls via
    run_coroutine_threadsafe(...).result() — safe because the caller is MTA.
    Per-frame reads use try_acquire_latest_frame() which is synchronous.
    """

    backend: str = "winrt"

    def __init__(self, index: int) -> None:
        # Import lazily — only reached on Windows when MSMF fails
        import winrt.windows.media.capture as wmc
        import winrt.windows.media.capture.frames as wmcf
        import winrt.windows.graphics.imaging as wgi

        self._wmc = wmc
        self._wmcf = wmcf
        self._wgi = wgi

        # Start a dedicated STA event loop thread for all WinRT async calls
        self._loop = asyncio.new_event_loop()
        self._loop_ready = threading.Event()
        self._thread = threading.Thread(
            target=self._run_loop, daemon=True, name="winrt-camera"
        )
        self._thread.start()
        self._loop_ready.wait(timeout=5.0)  # wait for loop to be running

        # Initialise MediaCapture on the STA thread
        self._reader, self._mc = self._dispatch(self._init_async(index))

    def _run_loop(self) -> None:
        """Thread target: initialise STA apartment and run the event loop."""
        import winrt
        try:
            winrt.init_apartment(winrt.ApartmentType.STA)
        except AttributeError:
            try:
                winrt.init_apartment()
            except OSError:
                pass  # Apartment already initialised — harmless
        self._loop_ready.set()
        self._loop.run_forever()

    def _dispatch(self, coro):
        """Run a coroutine on the STA loop from the calling MTA thread."""
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result()

    async def _init_async(self, index: int):
        """Async setup: enumerate source groups, init MediaCapture, start reader."""
        wmc = self._wmc
        wmcf = self._wmcf
        wgi = self._wgi

        # 1. Enumerate frame source groups and select by index
        groups = await wmcf.MediaFrameSourceGroup.find_all_async()
        if index >= len(groups):
            raise RuntimeError(
                f"No MediaFrameSourceGroup at index {index} "
                f"(found {len(groups)} group(s))"
            )
        group = groups[index]

        # 2. Initialise MediaCapture in SharedReadOnly mode via source group
        settings = wmc.MediaCaptureInitializationSettings()
        settings.sharing_mode = wmc.MediaCaptureSharingMode.SHARED_READ_ONLY
        settings.source_group = group

        mc = wmc.MediaCapture()
        await mc.initialize_async(settings)

        # 3. Find the first COLOR frame source
        color_source = None
        for source in mc.frame_sources.values():
            if source.info.source_kind == wmcf.MediaFrameSourceKind.COLOR:
                color_source = source
                break
        if color_source is None:
            raise RuntimeError("No COLOR frame source found in source group")

        # 4. Create and start a MediaFrameReader producing BGRA8 software bitmaps
        reader = await mc.create_frame_reader_async(
            color_source, wgi.BitmapPixelFormat.BGRA8
        )
        await reader.start_async()
        return reader, mc

    def read(self) -> tuple[bool, np.ndarray | None]:
        """
        Acquire the latest available frame synchronously.

        Returns (True, bgr_frame) on success, (False, None) if no frame yet.
        """
        frame_ref = self._reader.try_acquire_latest_frame()
        if frame_ref is None:
            return False, None
        try:
            vmf = frame_ref.video_media_frame
            if vmf is None:
                return False, None
            try:
                bmp = vmf.software_bitmap
                try:
                    h, w = bmp.pixel_height, bmp.pixel_width
                    buf = bytearray(w * h * 4)
                    bmp.copy_to_buffer(buf)
                finally:
                    bmp.close()
            finally:
                vmf.close()
            arr = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4)
            frame = cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
            return True, frame
        finally:
            frame_ref.close()

    def release(self) -> None:
        """Stop the frame reader and shut down the background event loop."""
        try:
            self._dispatch(self._reader.stop_async())
        except Exception:
            pass
        try:
            self._mc.close()
        except Exception:
            pass
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=3.0)
