"""Venice's runway video models (rows printed by scripts/venice_video_rows.py on 2026-12-18)."""

from web.providers.venice.video_spec import Variant, VideoModel

MODELS = (
    VideoModel(
        "Runway Gen-4.5",
        "standard",
        image=Variant(
            "runway-gen4-5",
            ("2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s"),
            (),
            ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9"),
        ),
        privacy="anonymized",
        created=1775952000,
    ),
    VideoModel(
        "Runway Gen-4.5",
        "standard",
        text=Variant(
            "runway-gen4-5-text", ("2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s"), (), ("16:9", "9:16")
        ),
        privacy="anonymized",
        created=1775952000,
    ),
    VideoModel(
        "Runway Gen-4 Turbo",
        "standard",
        image=Variant(
            "runway-gen4-turbo",
            ("2s", "3s", "4s", "5s", "6s", "7s", "8s", "9s", "10s"),
            (),
            ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9"),
        ),
        privacy="anonymized",
        created=1769040000,
    ),
)
