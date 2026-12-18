"""Venice's depth_anything video models (rows printed by scripts/venice_video_rows.py on 2026-12-18)."""

from web.providers.venice.video_spec import SourceInputs, Variant, VideoModel

MODELS = (
    VideoModel(
        "Depth Anything Video",
        "video",
        image=Variant("depth-anything-video", ("Auto",), (), ()),
        privacy="anonymized",
        created=1795392000,
        source=SourceInputs(),
    ),
)
