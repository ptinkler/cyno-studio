"""Venice's gemini video models (rows printed by scripts/venice_video_rows.py on 2026-12-18)."""

from web.providers.venice.video_spec import RefLimits, SourceInputs, Variant, VideoModel

MODELS = (
    VideoModel(
        "Gemini Omni Flash 1.1",
        "standard",
        text=Variant(
            "gemini-omni-flash-1-1-text-to-video",
            ("4s", "6s", "8s", "10s"),
            ("360p", "720p", "1080p", "4k"),
            ("16:9", "9:16"),
        ),
        image=Variant(
            "gemini-omni-flash-1-1-image-to-video",
            ("4s", "6s", "8s", "10s"),
            ("360p", "720p", "1080p", "4k"),
            ("16:9", "9:16"),
        ),
        privacy="anonymized",
        created=1787788800,
    ),
    VideoModel(
        "Gemini Omni Flash 1.1 R2V",
        "reference",
        image=Variant(
            "gemini-omni-flash-1-1-reference-to-video",
            ("4s", "6s", "8s", "10s"),
            ("360p", "720p", "1080p", "4k"),
            ("16:9", "9:16"),
        ),
        privacy="anonymized",
        created=1787788800,
        refs=RefLimits(image=10),
    ),
    VideoModel(
        "Gemini Omni Flash 1.1 Edit",
        "video",
        image=Variant("gemini-omni-flash-1-1-video-to-video", ("Auto",), ("360p", "720p", "1080p", "4k"), ()),
        privacy="anonymized",
        created=1787788800,
        source=SourceInputs(),
    ),
    VideoModel(
        "Gemini Omni Flash",
        "standard",
        text=Variant("gemini-omni-flash-text-to-video", ("4s", "6s", "8s", "10s"), (), ("16:9", "9:16")),
        image=Variant("gemini-omni-flash-image-to-video", ("4s", "6s", "8s", "10s"), (), ("16:9", "9:16")),
        privacy="anonymized",
        created=1782777600,
    ),
    VideoModel(
        "Gemini Omni Flash R2V",
        "reference",
        image=Variant("gemini-omni-flash-reference-to-video", ("4s", "6s", "8s", "10s"), (), ("16:9", "9:16")),
        privacy="anonymized",
        created=1782777600,
        refs=RefLimits(image=3),
    ),
)
