"""Venice video requests: which inputs each model family takes, and the length / size / shape it is sent."""

import base64
import mimetypes
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from web.media import scrub
from web.media.clip_length import clip_ms
from web.providers.venice.catalogue import res_rank, second_options
from web.providers.venice.errors import (
    FirstAndLastFrameRequiredError,
    ImageToAnimateRequiredError,
    MotionImageRequiredError,
    PhotosRequiredError,
    ReferenceImagesRequiredError,
    SourceVideoRequiredError,
    TextToVideoOnlyError,
)
from web.providers.venice.types import (
    VideoConstraints,
    VideoEntry,
    VideoTarget,
)
from web.providers.venice.video_spec import RefLimits, SourceInputs
from web.types import JsonValue


def data_url(path: Path) -> str:
    """A local picture, video or sound as a base64 data URL, sent as is (Venice takes the full file)."""
    media_type = mimetypes.guess_type(path.name)[0] or "image/png"
    scrub.clean_file(path)
    return f"data:{media_type};base64,{base64.b64encode(path.read_bytes()).decode()}"


# Multi-angle models need a camera path; chat uses a slow quarter orbit
DEFAULT_CAMERA_TRAJECTORY: list[dict[str, int]] = [
    {"time": 0, "azimuth": 0, "elevation": 0, "distance": 1},
    {"time": 1, "azimuth": 90, "elevation": 10, "distance": 1},
]


def snap(value: str | None, allowed: list[str]) -> str | None:
    """Value if allowed (or nothing is known), else None."""
    return value if value and (not allowed or value in allowed) else None


AUTO_RATIOS = ("auto", "adaptive")  # a model's own "follow the input" value
DEFAULT_RATIO = "16:9"


def video_aspect_ratio(aspect_ratio: str | None, c: VideoConstraints, *, image_used: bool) -> str | None:
    """The aspect ratio to send: the pick if the model allows it, else its auto value, else 16:9 (or its first).

    Venice makes the ratio a required field on most models, so a model that lists ratios always gets one. None
    when the model lists none, or the image sets the shape and there is no list.
    """
    if image_used and not c.aspect_ratios:
        return None
    pick = snap(aspect_ratio, c.aspect_ratios)
    if pick or not c.aspect_ratios:
        return pick
    auto = next((r for r in AUTO_RATIOS if r in c.aspect_ratios), None)
    return auto or (DEFAULT_RATIO if DEFAULT_RATIO in c.aspect_ratios else c.aspect_ratios[0])


def video_model(info: VideoEntry, first_frame: Path | None) -> VideoTarget:
    """Select the Venice model and constraints for a video family.

    Standard families pair text-to-video with image-to-video; others use one
    model.
    """
    target = info.image if info.family != "standard" or first_frame else info.text
    if target is None:
        raise TextToVideoOnlyError if first_frame else ImageToAnimateRequiredError
    return target


@dataclass(frozen=True, slots=True)
class VideoFrames:
    """The media the chat has on hand for a video request."""

    first: Path | None
    last: Path | None
    refs: list[Path]
    source_video: Path | None


# Each family's inputs: (body fields, settings to report, whether an image sets the shape)
VideoInputs = tuple[dict[str, JsonValue], dict[str, JsonValue], bool]


def _reference_inputs(f: VideoFrames, limits: RefLimits) -> VideoInputs:
    refs = (f.refs or ([f.first] if f.first else []))[: limits.image]
    if not refs:
        raise ReferenceImagesRequiredError
    return {"reference_image_urls": [data_url(p) for p in refs]}, {"refs_used": len(refs)}, False


REF_FIELDS = {"image": "reference_image_urls", "video": "reference_video_urls", "audio": "reference_audio_urls"}
_MENTION = re.compile(r"\[@([a-z]+\d+)\]")


def named_reference_inputs(
    items: Sequence[Mapping[str, object]], limits: RefLimits, prompt: str
) -> tuple[VideoInputs, str]:
    """Named references (the prompt's ``[@image1]``) for a model whose naming Venice documents.

    Each type goes in its own field, up to the model's limit, and each mention becomes the model's own name for
    it (``<Image 1>`` or ``@Image1``). A mention of nothing sent is left as written.
    """
    sent: dict[str, list[Path]] = {}
    names: dict[str, str] = {}
    for item in items:
        kind, path, name = item.get("type"), item.get("path"), item.get("name")
        if not isinstance(kind, str) or kind not in REF_FIELDS or not isinstance(path, Path) or not path.is_file():
            continue
        paths = sent.setdefault(kind, [])
        if len(paths) >= getattr(limits, kind):
            continue
        paths.append(path)
        if isinstance(name, str) and limits.names:
            names[name] = limits.names.format(kind=kind.capitalize(), n=len(paths))
    if not sent:
        raise ReferenceImagesRequiredError
    body: dict[str, JsonValue] = {REF_FIELDS[kind]: [data_url(p) for p in paths] for kind, paths in sent.items()}
    prompt = _MENTION.sub(lambda m: names.get(m.group(1), m.group(0)), prompt)
    return (body, {"refs_used": sum(len(p) for p in sent.values())}, False), prompt


def reference_video_seconds(items: Sequence[Mapping[str, object]]) -> int | None:
    """How long the reference videos last together, in whole seconds (Venice prices R2V by it); None without any."""
    paths = [p for i in items if i.get("type") == "video" and isinstance(p := i.get("path"), Path) and p.is_file()]
    total_ms = sum(clip_ms(p) or 0 for p in paths)
    return max(1, round(total_ms / 1000)) if total_ms else None


def _frames_inputs(f: VideoFrames) -> VideoInputs:
    if not (f.first and f.last):
        raise FirstAndLastFrameRequiredError
    return {"image_url": data_url(f.first), "end_image_url": data_url(f.last)}, {}, True


def _source_video_inputs(f: VideoFrames) -> VideoInputs:
    if not f.source_video or not f.source_video.is_file():
        raise SourceVideoRequiredError
    return {"video_url": data_url(f.source_video)}, {"source_video": f.source_video.name}, False


def _video_inputs(f: VideoFrames, spec: SourceInputs) -> VideoInputs:
    """A source video, plus the photos beside it for models that take them."""
    if not f.source_video or not f.source_video.is_file():
        raise SourceVideoRequiredError
    url = data_url(f.source_video)
    body: dict[str, JsonValue] = {spec.video_field: [url] if spec.video_field.endswith("_urls") else url}
    sent: dict[str, JsonValue] = {"source_video": f.source_video.name}
    photos = (f.refs or ([f.first] if f.first else []))[: spec.photos]
    if spec.photos_required and not photos:
        raise PhotosRequiredError
    if photos:
        body["reference_image_urls"] = [data_url(p) for p in photos]
        sent["refs_used"] = len(photos)
    return body, sent, False


def _motion_inputs(f: VideoFrames) -> VideoInputs:
    body, sent, _ = _source_video_inputs(f)
    image = f.first or (f.refs[0] if f.refs else None)
    if not image:
        raise MotionImageRequiredError
    return {**body, "image_url": data_url(image)}, sent, True


def standard_inputs(f: VideoFrames) -> VideoInputs:
    """Standard image→video and multi-angle: the first frame, if any."""
    return ({"image_url": data_url(f.first)}, {}, True) if f.first else ({}, {}, False)


VIDEO_INPUTS: dict[str, Callable[[VideoFrames], VideoInputs]] = {
    "frames": _frames_inputs,
    "upscale": _source_video_inputs,
    "motion": _motion_inputs,
}


def video_inputs(info: VideoEntry, f: VideoFrames) -> VideoInputs:
    """The body fields for the model's family (reference and source-video models also read their row's inputs)."""
    if info.family == "reference":
        return _reference_inputs(f, info.refs or RefLimits())
    if info.family == "video":
        return _video_inputs(f, info.source or SourceInputs())
    return VIDEO_INPUTS.get(info.family, standard_inputs)(f)


def video_duration(c: VideoConstraints, duration: int | None) -> tuple[int | None, str]:
    """Return the selected duration and its API representation.

    The requested value snaps to the nearest allowed length; unset values
    default to five seconds when supported.
    """
    allowed = c.durations
    seconds = second_options(allowed)
    if not seconds:
        return None, allowed[0] if allowed else "auto"  # e.g. "Auto": follows the source video
    if not duration or duration not in seconds:
        target = duration or 5
        duration = min(seconds, key=lambda d: (abs(d - target), d))
    return duration, f"{duration}s"


def source_duration(source: Path | None) -> tuple[int | None, str]:
    """A source-video model's duration: the clip's length in whole seconds, which Venice wants ("Auto" is refused).

    Left as "Auto" when the length can't be read.
    """
    ms = clip_ms(source) if source and source.is_file() else None
    if not ms:
        return None, "Auto"
    seconds = max(1, round(ms / 1000))
    return seconds, f"{seconds}s"


def video_resolution(
    body: dict[str, JsonValue], family: str, c: VideoConstraints, resolution: str | None
) -> str | None:
    """Put the resolution (the lowest one the model offers if none fits; an upscale's factor) on the body; report it."""
    if family == "upscale":
        factor = {"2x": 2, "4x": 4}.get(str(resolution).lower()) or 2
        body["upscale_factor"] = factor
        return f"{factor}x"
    resolution = snap(resolution, c.resolutions) or min(c.resolutions, key=res_rank, default=None)
    if resolution:
        body["resolution"] = resolution
    return resolution
