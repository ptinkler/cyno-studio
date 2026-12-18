"""Venice's ovi video models (rows printed by scripts/venice_video_rows.py on 2026-12-18)."""

from web.providers.venice.video_spec import Variant, VideoModel

MODELS = (
    VideoModel(
        "Ovi",
        "standard",
        image=Variant("ovi-image-to-video", ("5s",), (), (), audio=True),
        privacy="private",
        uncensored=True,
        created=1758825748,
    ),
)
