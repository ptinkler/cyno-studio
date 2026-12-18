"""Venice's longcat video models (rows printed by scripts/venice_video_rows.py on 2026-12-18)."""

from web.providers.venice.video_spec import Variant, VideoModel

MODELS = (
    VideoModel(
        "Longcat Distilled",
        "standard",
        text=Variant(
            "longcat-distilled-text-to-video", ("5s", "10s", "15s", "20s", "30s"), ("720p",), ("16:9", "9:16", "1:1")
        ),
        image=Variant("longcat-distilled-image-to-video", ("5s", "10s", "15s", "20s", "30s"), ("720p",), ()),
        privacy="private",
        uncensored=True,
        created=1764806400,
    ),
    VideoModel(
        "Longcat Full Quality",
        "standard",
        text=Variant("longcat-text-to-video", ("5s", "10s", "15s", "20s", "30s"), ("720p",), ("16:9", "9:16", "1:1")),
        image=Variant("longcat-image-to-video", ("5s", "10s", "15s", "20s", "30s"), ("720p",), ()),
        privacy="private",
        uncensored=True,
        created=1764806400,
    ),
)
