"""Every Venice video model the app offers: rows in tables/video/<maker>.toml, one file per maker.

A model Venice adds stays hidden until its row is added there (scripts/venice_video_rows.py prints it).
"""

from pathlib import Path

from web.providers.tables import load_list
from web.providers.venice.video_spec import VideoModel

_DIR = Path(__file__).parent / "tables" / "video"
VIDEO_MODELS: tuple[VideoModel, ...] = tuple(m for f in sorted(_DIR.glob("*.toml")) for m in load_list(f, VideoModel))
