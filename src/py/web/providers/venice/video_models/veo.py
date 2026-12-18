"""Venice's veo video models (rows printed by scripts/venice_video_rows.py on 2026-12-18)."""

from web.providers.venice.video_spec import Variant, VideoModel

MODELS = (
    VideoModel(
        "Veo 3.1 Fast",
        "standard",
        text=Variant(
            "veo3.1-fast-text-to-video",
            ("4s", "6s", "8s"),
            ("720p", "1080p", "4k"),
            ("16:9", "9:16"),
            audio=True,
            audio_configurable=True,
        ),
        image=Variant(
            "veo3.1-fast-image-to-video",
            ("4s", "6s", "8s"),
            ("720p", "1080p", "4k"),
            (),
            audio=True,
            audio_configurable=True,
        ),
        privacy="anonymized",
        created=1729030447,
    ),
    VideoModel(
        "Veo 3.1 Full Quality",
        "standard",
        text=Variant(
            "veo3.1-full-text-to-video",
            ("4s", "6s", "8s"),
            ("720p", "1080p", "4k"),
            ("16:9", "9:16"),
            audio=True,
            audio_configurable=True,
        ),
        image=Variant(
            "veo3.1-full-image-to-video",
            ("4s", "6s", "8s"),
            ("720p", "1080p", "4k"),
            (),
            audio=True,
            audio_configurable=True,
        ),
        privacy="anonymized",
        created=1729030447,
    ),
)
