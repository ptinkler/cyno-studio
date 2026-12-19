"""Venice's grok video models (rows printed by scripts/venice_video_rows.py on 2026-12-18)."""

from web.providers.venice.video_spec import AT_NAMES, RefLimits, SourceInputs, Variant, VideoModel

MODELS = (
    VideoModel(
        "Grok Imagine",
        "standard",
        text=Variant(
            "grok-imagine-text-to-video-private",
            ("1s", "2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("480p", "720p"),
            ("16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16"),
            audio=True,
        ),
        image=Variant(
            "grok-imagine-image-to-video-private",
            ("1s", "2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("480p", "720p"),
            (),
            audio=True,
        ),
        privacy="private",
        created=1776038400,
    ),
    VideoModel(
        "Grok Imagine R2V",
        "reference",
        image=Variant(
            "grok-imagine-reference-to-video-private",
            ("1s", "2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s"),
            ("480p", "720p"),
            ("16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16"),
        ),
        privacy="private",
        created=1776211200,
        refs=RefLimits(image=7, names=AT_NAMES),
    ),
    VideoModel(
        "Grok Imagine",
        "video",
        image=Variant("grok-imagine-video-to-video-private", ("5s", "10s", "15s"), ("480p", "720p"), (), audio=True),
        privacy="private",
        created=1776211200,
        source=SourceInputs(),
    ),
    VideoModel(
        "Grok Imagine 1.5",
        "standard",
        text=Variant(
            "grok-imagine-1-5-text-to-video-private",
            ("1s", "2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("480p", "720p", "1080p"),
            ("16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16"),
            audio=True,
        ),
        image=Variant(
            "grok-imagine-1-5-image-to-video-private",
            ("1s", "2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("480p", "720p", "1080p"),
            (),
            audio=True,
        ),
        privacy="private",
        created=1780185600,
    ),
    VideoModel(
        "Grok Imagine 1.5 R2V",
        "reference",
        image=Variant(
            "grok-imagine-1-5-reference-to-video-private",
            ("1s", "2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("480p", "720p"),
            ("16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16"),
            audio=True,
        ),
        privacy="private",
        created=1785283200,
        refs=RefLimits(image=7, names=AT_NAMES),
    ),
    VideoModel(
        "Grok Imagine 1.5 Lite",
        "standard",
        text=Variant(
            "grok-imagine-1-5-lite-text-to-video",
            ("1s", "2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("480p", "720p", "1080p"),
            ("16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16"),
            audio=True,
        ),
        image=Variant(
            "grok-imagine-1-5-lite-image-to-video",
            ("1s", "2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s", "11s", "12s", "13s", "14s", "15s"),
            ("480p", "720p", "1080p"),
            (),
            audio=True,
        ),
        privacy="private",
        created=1790726400,
    ),
)
