"""What Venice would charge for the composer's settings now: a fresh quote or live listing price, never kept."""

import logging
from typing import TYPE_CHECKING

from web.providers.specs import CostQuery
from web.providers.venice import models
from web.providers.venice.errors import VeniceError
from web.providers.venice.jobs import video_quote
from web.providers.venice.video import snap, video_aspect_ratio, video_duration, video_resolution

if TYPE_CHECKING:
    from web.types import JsonValue

log = logging.getLogger(__name__)

# Their price depends on the clip itself (Venice reads it), which the composer hasn't uploaded yet
SOURCE_FAMILIES = ("video", "upscale", "motion")


def quote_video(model_id: str, query: CostQuery) -> float | None:
    """A video's USD price for these settings, or None when Venice can't price it from here."""
    has_image = query.n_images > 0
    try:
        info = models.find(models.get_catalogue().video, "video", model_id)
        if info.family in SOURCE_FAMILIES:
            return None
        target = info.image if info.family != "standard" or has_image else info.text
        if target is None:
            log.warning("No Venice price for %s: it has no %s variant", model_id, "image" if has_image else "text")
            return None
        c = target.constraints
        body: dict[str, JsonValue] = {"model": target.model}
        body["duration"] = video_duration(c, query.duration)[1]
        video_resolution(body, info.family, c, query.resolution)
        ratio = video_aspect_ratio(query.aspect_ratio, c, image_used=has_image)
        if ratio:
            body["aspect_ratio"] = ratio
        if c.audio_configurable and query.generate_audio is not None:
            body["audio"] = query.generate_audio
        return video_quote(body, None)
    except VeniceError as e:
        log.warning("No Venice price for %s: %s", model_id, e)
        return None


def quote_image(model_id: str, query: CostQuery) -> float | None:
    """An image's USD price now (its edit twin's when reference images go with it), or None if unpriced."""
    try:
        info = models.find(models.get_catalogue().image, "image", model_id)
        target = info.edit if query.n_images and info.edit else info.generate
        if target is None:
            return None
        return models.fresh_image_price(target, snap(query.resolution, info.resolutions))
    except VeniceError as e:
        log.warning("No Venice price for %s: %s", model_id, e)
        return None
