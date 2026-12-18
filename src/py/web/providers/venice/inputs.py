"""What each source-video model takes that Venice's /models doesn't say (found by scripts/probe_venice_inputs.py)."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class VideoModelInputs:
    """How one source-video model is fed: where the video goes and whether it takes photos beside it."""

    video_field: str = "video_url"  # a ``…_urls`` field takes a list
    photos: bool = False  # ``reference_image_urls`` beside the video
    photos_required: bool = False


DEFAULT_INPUTS = VideoModelInputs()
_EDIT = VideoModelInputs(video_field="reference_video_urls", photos=True)
_PHOTOS = VideoModelInputs(photos=True)

# Probed 2026-12-14: a field Venice answers "does not support …" to is left out
MODEL_INPUTS: dict[str, VideoModelInputs] = {
    "minimax-h3-max-recast": VideoModelInputs(photos=True, photos_required=True),
    "seedance-2-5-edit-video-basic": _EDIT,
    "seedance-2-5-flash-edit-video-basic": _EDIT,
    "seedance-2-6-edit-video-basic": _EDIT,  # probed 2026-12-18
    "happywan-video-to-video": _PHOTOS,
    "happywan-extend-video": _PHOTOS,
    "happywan-prime-video-to-video": _PHOTOS,
    "happywan-prime-extend-video": _PHOTOS,
    "happyhorse-1-0-video-to-video": _PHOTOS,
    "kling-v4-video-to-video": _PHOTOS,
    "kling-v4-flash-video-to-video": _PHOTOS,
}


def inputs_of(model: str) -> VideoModelInputs:
    """The model's inputs; a plain source video when it isn't listed."""
    return MODEL_INPUTS.get(model, DEFAULT_INPUTS)
