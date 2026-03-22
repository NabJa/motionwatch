"""Tests for recorder/capture.py — camera open strategy selection."""

from unittest.mock import MagicMock, patch
import numpy as np
import pytest


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _mock_cap(opened: bool = True, read_ok: bool = True):
    """Return a mock cv2.VideoCapture-like object."""
    cap = MagicMock()
    cap.isOpened.return_value = opened
    frame = np.zeros((120, 160, 3), dtype=np.uint8) if read_ok else None
    cap.read.return_value = (read_ok, frame)
    return cap


# ---------------------------------------------------------------------------
# open_camera — MSMF path
# ---------------------------------------------------------------------------

@patch("recorder.capture.cv2.VideoCapture")
def test_open_camera_uses_msmf_when_it_works(mock_vc):
    """When MSMF opens and reads a frame, yield an _MSMFCapture with backend='msmf'."""
    import cv2
    mock_vc.return_value = _mock_cap(opened=True, read_ok=True)

    from recorder.capture import open_camera
    with open_camera(0) as cap:
        assert cap.backend == "msmf"
        mock_vc.assert_called_once_with(0, cv2.CAP_MSMF)


@patch("recorder.capture.cv2.VideoCapture")
def test_open_camera_releases_msmf_on_exit(mock_vc):
    """MSMF VideoCapture is released when the context manager exits."""
    inner_cap = _mock_cap(opened=True, read_ok=True)
    mock_vc.return_value = inner_cap

    from recorder.capture import open_camera
    with open_camera(0):
        pass

    inner_cap.release.assert_called_once()


@patch("recorder.capture._WinRTCapture")
@patch("recorder.capture.cv2.VideoCapture")
def test_open_camera_falls_back_to_winrt_when_msmf_not_opened(mock_vc, mock_winrt):
    """When MSMF cannot open the device, fall back to WinRT."""
    mock_vc.return_value = _mock_cap(opened=False)
    winrt_cap = MagicMock()
    winrt_cap.backend = "winrt"
    mock_winrt.return_value = winrt_cap

    from recorder.capture import open_camera
    with open_camera(0) as cap:
        assert cap.backend == "winrt"


@patch("recorder.capture._WinRTCapture")
@patch("recorder.capture.cv2.VideoCapture")
def test_open_camera_falls_back_to_winrt_when_msmf_read_fails(mock_vc, mock_winrt):
    """When MSMF opens but the test read fails, fall back to WinRT."""
    mock_vc.return_value = _mock_cap(opened=True, read_ok=False)
    winrt_cap = MagicMock()
    winrt_cap.backend = "winrt"
    mock_winrt.return_value = winrt_cap

    from recorder.capture import open_camera
    with open_camera(0) as cap:
        assert cap.backend == "winrt"


@patch("recorder.capture._WinRTCapture")
@patch("recorder.capture.cv2.VideoCapture")
def test_open_camera_releases_msmf_when_read_fails(mock_vc, mock_winrt):
    """When MSMF opens but the test read fails, the underlying cap is released before WinRT fallback."""
    inner_cap = _mock_cap(opened=True, read_ok=False)
    mock_vc.return_value = inner_cap
    winrt_cap = MagicMock()
    winrt_cap.backend = "winrt"
    mock_winrt.return_value = winrt_cap

    from recorder.capture import open_camera
    with open_camera(0) as cap:
        pass

    inner_cap.release.assert_called_once()


@patch("recorder.capture._WinRTCapture", side_effect=RuntimeError("winrt init failed"))
@patch("recorder.capture.cv2.VideoCapture")
def test_open_camera_raises_when_both_fail(mock_vc, mock_winrt):
    """When both MSMF and WinRT fail, raise RuntimeError with a helpful message."""
    mock_vc.return_value = _mock_cap(opened=False)

    from recorder.capture import open_camera
    with pytest.raises(RuntimeError, match="Could not open camera"):
        with open_camera(0):
            pass


# ---------------------------------------------------------------------------
# _WinRTCapture — frame conversion (platform-independent unit)
# ---------------------------------------------------------------------------

def test_winrt_bgra_to_bgr_conversion():
    """
    The BGRA→BGR conversion used inside _WinRTCapture.read() produces a
    correctly shaped BGR array from a synthetic BGRA bytearray.
    """
    import cv2
    H, W = 4, 4
    # Synthetic BGRA8 data: blue=10, green=20, red=30, alpha=255
    bgra_bytes = bytearray([10, 20, 30, 255] * H * W)
    arr = np.frombuffer(bgra_bytes, dtype=np.uint8).reshape(H, W, 4)
    bgr = cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
    assert bgr.shape == (H, W, 3)
    assert bgr[0, 0, 0] == 10   # blue
    assert bgr[0, 0, 1] == 20   # green
    assert bgr[0, 0, 2] == 30   # red
