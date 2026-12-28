"""Generating an image, video or audio clip for a turn and recording it on its media card."""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from web.chat import polling, questions
from web.chat.audio import audio_params, submit_audio_generation
from web.chat.catalogue import fit_video_params, model_info
from web.chat.errors import (
    ModelNotSelectedError,
    StorageFullError,
)
from web.chat.generation import (
    ImageAsk,
    ImageResult,
    dedupe,
    exchange_fields,
    failure_fields,
    image_context,
    is_conversational,
    run_image_generation,
    submit_video_generation,
    take_log,
)
from web.chat.helpers import new_media, saved_media
from web.chat.models import VideoTurnOptions
from web.chat.turn_history import HistoryTurn
from web.core.metadata import MediaFields, MediaItem
from web.providers import openrouter
from web.storage import quota
from web.types import JsonValue

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ImageSpec:
    """An image to generate: the prompt, its shape and the reference images."""

    prompt: str
    aspect_ratio: str | None
    ref_files: list[str]
    dropped: list[str] = field(default_factory=list)  # references left out: more than the model takes
    resolution: str | None = None  # None: the model's default (the chat model never picks one)
    camera: dict[str, JsonValue] | None = None  # Pollo camera angle's move
    picks: dict[str, JsonValue] = field(default_factory=dict)  # the composer's seed, quality and mode, where set


@dataclass(frozen=True)
class VideoSpec:
    """A video to generate: the prompt, its length and shape, and the pictures and references it uses."""

    prompt: str
    duration: int | None
    aspect_ratio: str | None
    first_frame: str | None
    last_frame: str | None = None
    attached: list[str] = field(default_factory=list)
    ref_items: Sequence[Mapping[str, JsonValue]] | None = None
    # The composer's video settings (Video mode); None: the model's defaults (a video the chat model makes)
    options: VideoTurnOptions | None = None


class GenerationTurn(HistoryTurn):
    """Generating an image, video or audio clip for a turn and recording it on its media card."""

    def _image_params(self, spec: ImageSpec) -> dict[str, JsonValue]:
        """The settings stored on an image card so a failed image can be retried as-is."""
        params: dict[str, JsonValue] = {
            "aspect_ratio": spec.aspect_ratio,
            "resolution": spec.resolution,
            "refs": spec.ref_files,
        }
        if spec.dropped:
            params["refs_dropped"] = spec.dropped  # more than the image model takes
        if spec.camera:
            params["camera"] = spec.camera
        params.update(spec.picks)
        return params

    def _conversation_for_image(
        self, prompt: str, ref_files: list[str], params: dict[str, JsonValue]
    ) -> list[dict[str, JsonValue]]:
        """The conversation sent to a conversational image model, like the Gemini app.

        Also records on `params` that it was used, so a retry does the same.
        """
        direct = self.s.mode == "image"
        params.update(context=True, direct=direct)
        ask = ImageAsk(questions.as_text(self.content, self.questions), None if direct else prompt, ref_files)
        return image_context(self.conv_id, self.history, ask, self.instructions, image_model=self.s.image_model)

    def _store_images(self, item: MediaItem, params: dict[str, JsonValue], prompt: str, result: ImageResult) -> None:
        """Put the first image on its card; any further images become cards of their own."""
        names, cost, credit_cost, sent = result
        sent, exchange = take_log(sent)
        done: MediaFields = {
            "status": "done",
            "file": names[0],
            "cost": cost,
            "credits": credit_cost,
            "params": {**params, **sent},
            **exchange,
        }
        self._update_media(item, **done)
        for name in names[1:]:
            self._add_media(saved_media("image", "generated", name, prompt=prompt, model=self.s.image_model))

    def _generate_image(self, spec: ImageSpec) -> None:
        if not self.s.image_model:
            raise ModelNotSelectedError("image")
        _ensure_room()
        prompt = spec.prompt
        params = self._image_params(spec)
        context = (
            self._conversation_for_image(prompt, spec.ref_files, params)
            if is_conversational(self.s.image_model)
            else None
        )
        item = new_media("image", "generated", prompt=prompt, model=self.s.image_model, params=params)
        self._add_media(item)
        try:
            result = run_image_generation(self.conv_id, self.s.image_model, prompt, params, context)
        except openrouter.OpenRouterError as e:
            self._update_media(item, **failure_fields(e))
            raise
        cost = result[1]
        if cost:
            self.cost += float(cost)
            self._save_spend()
        self._store_images(item, params, prompt, result)

    def _generate_video(self, spec: VideoSpec) -> None:
        if not self.s.video_model:
            raise ModelNotSelectedError("video")
        _ensure_room()
        prompt, ref_items = spec.prompt, spec.ref_items
        opts = spec.options or VideoTurnOptions()
        duration, aspect_ratio, resolution = fit_video_params(
            self.s.video_model, spec.duration, spec.aspect_ratio, opts.resolution
        )
        # Reference-to-video supersedes the singular first frame: the attachments
        # all ride in the named refs list instead.
        first_frame = None if ref_items else spec.first_frame
        params: dict[str, JsonValue] = {
            "duration": duration,
            # Remembered so reusing a generation's settings puts Length back on
            # Auto rather than pinning whatever Auto resolved to (never sent).
            "duration_auto": bool(opts.duration_auto),
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "first_frame": first_frame,
            "generate_audio": opts.generate_audio,
        }
        if ref_items:
            params["ref_items"] = ref_items
        if opts.mode:
            params["mode"] = opts.mode
        if opts.seed is not None:
            params["seed"] = opts.seed
        inputs = self._video_inputs(first_frame, spec.last_frame, spec.attached)
        params.update(inputs)
        item = new_media("video", "generated", prompt=prompt, model=self.s.video_model, params=params)
        self._add_media(item)
        try:
            job = submit_video_generation(self.conv_id, self.s.video_model, prompt, params)
        except openrouter.OpenRouterError as e:
            self._update_media(item, **failure_fields(e))
            raise
        # Pollo reports what it was actually sent, defaults included
        submitted: MediaFields = {
            "job_id": job["id"],
            "params": {**params, **job.get("params", {})},
            **exchange_fields(job.get("log")),
        }
        self._update_media(item, **submitted)
        polling.start_video_poller(self.conv_id, self.message_id, str(item["id"]), job["id"])

    def _video_inputs(
        self, first_frame: str | None, last_frame: str | None, attached: list[str]
    ) -> dict[str, JsonValue]:
        """The extra inputs the video model's family takes (Venice).

        These are reference images (the pictures given, the frame first), a last frame, or the chat's latest video.
        """
        info = model_info("video", self.s.video_model) or {}
        out: dict[str, JsonValue] = {}
        if info.get("reference_images") or info.get("family") == "motion":
            refs = dedupe([*([first_frame] if first_frame else []), *attached])
            most = info.get("max_refs")
            out["refs"] = list[JsonValue](refs[:most] if most else refs)
        if last_frame and "last_frame" in (info.get("frame_images") or []):
            out["last_frame"] = last_frame
        if info.get("video_input"):
            out["source_video"] = self._latest_video()
        if info.get("audio_input"):
            out["source_audio"] = self._latest_audio()
        return out

    def _generate_audio(self, prompt: str) -> None:
        if not self.s.audio_model:
            raise ModelNotSelectedError("audio")
        _ensure_room()
        params = audio_params(self.s.audio_options)
        info = model_info("audio", self.s.audio_model) or {}
        if info.get("audio_input"):
            params["source_audio"] = self._latest_audio()  # the clip to clone the voice from
        if info.get("clip_input"):
            params["source_audio"] = self._latest_clip()  # the clip to transcribe (audio or video)
        kind = "transcript" if info.get("clip_input") else "audio"
        item = new_media(kind, "generated", prompt=prompt, model=self.s.audio_model, params=params)
        self._add_media(item)
        try:
            job = submit_audio_generation(self.conv_id, self.s.audio_model, prompt, params)
        except openrouter.OpenRouterError as e:
            self._update_media(item, **failure_fields(e))
            raise
        submitted: MediaFields = {
            "job_id": job["id"],
            "params": {**params, **job.get("params", {})},
            **exchange_fields(job.get("log")),
        }
        self._update_media(item, **submitted)
        polling.start_video_poller(self.conv_id, self.message_id, str(item["id"]), job["id"])


def _ensure_room() -> None:
    """Make nothing new once the user's files fill their disk limit (the result would have nowhere to go)."""
    if message := quota.full_message():
        raise StorageFullError(message)
