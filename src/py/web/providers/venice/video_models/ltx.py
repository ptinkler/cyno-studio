"""Venice's ltx video models (rows printed by scripts/venice_video_rows.py on 2026-12-18)."""

from web.providers.venice.video_spec import Variant, VideoModel

MODELS = (
    VideoModel(
        "LTX Video 2.3 Fast",
        "standard",
        text=Variant(
            "ltx-2-v2-3-fast-text-to-video",
            ("6s", "8s", "10s", "12s", "14s", "16s", "18s", "20s"),
            ("1080p", "1440p", "2160p"),
            ("16:9", "9:16"),
            audio=True,
            audio_configurable=True,
        ),
        image=Variant(
            "ltx-2-v2-3-fast-image-to-video",
            ("6s", "8s", "10s", "12s", "14s", "16s", "18s", "20s"),
            ("1080p", "1440p", "2160p"),
            ("16:9", "9:16"),
            audio=True,
            audio_configurable=True,
        ),
        privacy="anonymized",
        created=1772668800,
    ),
    VideoModel(
        "LTX Video 2.3 Full Quality",
        "standard",
        text=Variant(
            "ltx-2-v2-3-full-text-to-video",
            ("6s", "8s", "10s"),
            ("1080p", "1440p", "2160p"),
            ("16:9", "9:16"),
            audio=True,
            audio_configurable=True,
        ),
        image=Variant(
            "ltx-2-v2-3-full-image-to-video",
            ("6s", "8s", "10s"),
            ("1080p", "1440p", "2160p"),
            ("16:9", "9:16"),
            audio=True,
            audio_configurable=True,
        ),
        privacy="anonymized",
        created=1772668800,
    ),
    VideoModel(
        "LTX Video 2.5 Fast",
        "standard",
        text=Variant(
            "ltx-2-5-fast-text-to-video",
            ("6s", "8s", "10s", "12s", "14s", "16s", "18s", "20s"),
            ("720p", "1080p", "1440p", "2160p"),
            ("16:9", "9:16"),
            audio=True,
            audio_configurable=True,
        ),
        image=Variant(
            "ltx-2-5-fast-image-to-video",
            ("6s", "8s", "10s", "12s", "14s", "16s", "18s", "20s"),
            ("720p", "1080p", "1440p", "2160p"),
            ("auto", "16:9", "9:16"),
            audio=True,
            audio_configurable=True,
        ),
        privacy="anonymized",
        created=1786406400,
    ),
    VideoModel(
        "LTX Video 2.5 Pro",
        "standard",
        text=Variant(
            "ltx-2-5-pro-text-to-video",
            ("6s", "8s", "10s"),
            ("720p", "1080p"),
            ("16:9", "9:16"),
            audio=True,
            audio_configurable=True,
        ),
        image=Variant(
            "ltx-2-5-pro-image-to-video",
            ("6s", "8s", "10s"),
            ("720p", "1080p"),
            ("auto", "16:9", "9:16"),
            audio=True,
            audio_configurable=True,
        ),
        privacy="anonymized",
        created=1786406400,
    ),
)
