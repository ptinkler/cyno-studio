"""Reading videos with OpenCV: a first frame, and a length."""

import functools
from pathlib import Path
from typing import cast

import cv2
from cv2.typing import MatLike


@functools.lru_cache(maxsize=4096)
def video_seconds(path: str, _mtime_ns: int) -> float | None:
    """A video's length in seconds, from its header (cached per file version)."""
    cap = cv2.VideoCapture(path)
    try:
        fps, frames = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
        return round(frames / fps, 1) if fps > 0 and frames > 0 else None
    finally:
        cap.release()


def _as_shown(frame: MatLike, pixel_shape: float) -> MatLike:
    """A frame as players show it: a video can store pixels that aren't square, and be widened when played."""
    if pixel_shape <= 0 or pixel_shape == 1:
        return frame
    height, width = cast("tuple[int, int]", frame.shape[:2])
    return cv2.resize(frame, (max(1, round(width * pixel_shape)), height))


def first_frame_jpeg(video_path: Path) -> bytes | None:
    """Return a video's first frame as JPEG bytes, or None if unreadable.

    Uncached — the caller caches the thumbnail it makes from this.
    """
    try:
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return None
        ret, frame = cap.read()
        across, down = cap.get(cv2.CAP_PROP_SAR_NUM), cap.get(cv2.CAP_PROP_SAR_DEN)  # 0 when the file doesn't say
        cap.release()
        if not ret:
            return None
        _, jpeg = cv2.imencode(".jpg", _as_shown(frame, across / down if down else 1), [cv2.IMWRITE_JPEG_QUALITY, 85])
        return jpeg.tobytes()
    except (cv2.error, OSError, ValueError):  # unreadable videos have no frame
        return None
