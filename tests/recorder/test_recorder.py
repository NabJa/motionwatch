"""Tests for the updated _find_camera function in recorder.py."""

from unittest.mock import MagicMock, call, patch
import numpy as np
import pytest


def _mock_cap(opened: bool, read_ok: bool):
    cap = MagicMock()
    cap.isOpened.return_value = opened
    frame = np.zeros((120, 160, 3), dtype=np.uint8) if read_ok else None
    cap.read.return_value = (read_ok, frame)
    return cap


@patch("recorder.recorder.cv2.VideoCapture")
def test_find_camera_returns_first_index_that_reads(mock_vc):
    """_find_camera returns the first index where MSMF opens and reads successfully."""
    import cv2

    # Index 0 fails to open; index 1 opens and reads OK
    mock_vc.side_effect = [
        _mock_cap(opened=False, read_ok=False),
        _mock_cap(opened=True, read_ok=True),
    ]

    from recorder.recorder import _find_camera
    result = _find_camera()

    assert result == 1
    assert mock_vc.call_args_list[0] == call(0, cv2.CAP_MSMF)
    assert mock_vc.call_args_list[1] == call(1, cv2.CAP_MSMF)


@patch("recorder.recorder.cv2.VideoCapture")
def test_find_camera_skips_index_that_opens_but_fails_to_read(mock_vc):
    """_find_camera skips cameras that open but return no frame."""
    # Index 0 opens but read fails; index 1 works
    mock_vc.side_effect = [
        _mock_cap(opened=True, read_ok=False),
        _mock_cap(opened=True, read_ok=True),
    ]

    from recorder.recorder import _find_camera
    result = _find_camera()

    assert result == 1


@patch("recorder.recorder.cv2.VideoCapture")
def test_find_camera_returns_none_when_no_camera_found(mock_vc):
    """_find_camera returns None when no camera produces a valid frame."""
    mock_vc.return_value = _mock_cap(opened=False, read_ok=False)

    from recorder.recorder import _find_camera
    result = _find_camera()

    assert result is None
