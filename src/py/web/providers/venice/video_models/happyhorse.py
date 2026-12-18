"""Venice's happyhorse video models (rows printed by scripts/venice_video_rows.py on 2026-12-18)."""

from web.providers.venice.video_spec import RefLimits, SourceInputs, Variant, VideoModel

MODELS = (
    VideoModel(
        "HappyHorse 1.1",
        "standard",
        text=Variant(
            "happyhorse-1-1-text-to-video",
            ("3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("1080p", "720p"),
            ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9", "9:21", "5:4", "4:5"),
            audio=True,
        ),
        image=Variant(
            "happyhorse-1-1-image-to-video",
            ("3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("1080p", "720p"),
            (),
            audio=True,
        ),
        privacy="anonymized",
        created=1782086400,
    ),
    VideoModel(
        "HappyHorse 1.1 Reference",
        "reference",
        image=Variant(
            "happyhorse-1-1-reference-to-video",
            ("3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("1080p", "720p"),
            ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9", "9:21", "5:4", "4:5"),
            audio=True,
        ),
        privacy="anonymized",
        created=1782086400,
        refs=RefLimits(image=9),
    ),
    VideoModel(
        "HappyHorse 1.0",
        "standard",
        text=Variant(
            "happyhorse-1-0-text-to-video",
            ("3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("1080p", "720p"),
            ("16:9", "9:16", "1:1"),
            audio=True,
        ),
        image=Variant(
            "happyhorse-1-0-image-to-video",
            ("3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("1080p", "720p"),
            (),
            audio=True,
        ),
        privacy="anonymized",
        created=1776988800,
    ),
    VideoModel(
        "HappyHorse 1.0 Reference",
        "reference",
        image=Variant(
            "happyhorse-1-0-reference-to-video",
            ("3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("1080p", "720p"),
            ("16:9", "9:16", "1:1", "4:3", "3:4"),
            audio=True,
        ),
        privacy="anonymized",
        created=1777248000,
        refs=RefLimits(image=5),
    ),
    VideoModel(
        "HappyHorse 1.0 Edit",
        "video",
        image=Variant("happyhorse-1-0-video-to-video", ("Auto",), ("1080p", "720p"), (), audio=True),
        privacy="anonymized",
        created=1777248000,
        source=SourceInputs(photos=5),
    ),
)
