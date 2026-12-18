"""Venice's vidu video models (rows printed by scripts/venice_video_rows.py on 2026-12-18)."""

from web.providers.venice.video_spec import Variant, VideoModel

MODELS = (
    VideoModel(
        "Vidu Q3",
        "standard",
        text=Variant(
            "vidu-q3-text-to-video",
            ("3s", "5s", "8s", "10s", "12s", "14s", "16s"),
            ("360p", "540p", "720p", "1080p"),
            ("16:9", "9:16", "4:3", "3:4", "1:1"),
            audio=True,
            audio_configurable=True,
        ),
        image=Variant(
            "vidu-q3-image-to-video",
            ("3s", "5s", "8s", "10s", "12s", "14s", "16s"),
            ("360p", "540p", "720p", "1080p"),
            (),
            audio=True,
            audio_configurable=True,
        ),
        privacy="anonymized",
        created=1769817600,
    ),
)
