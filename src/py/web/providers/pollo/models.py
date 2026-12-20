"""Labels, types, and options supported by Pollo models (rows in tables/info*.toml).

Lengths, ratios, and resolutions live in the endpoint tables (tables/video*.toml, image*.toml, audio.toml),
the single source for those values.
"""

from pathlib import Path
from typing import TypedDict

from pydantic import with_config

from web.providers.tables import load_rows


@with_config(extra="forbid")  # a table row with an unknown key fails to load
class RefLimits(TypedDict, total=False):
    """Per-type caps on reference files in the Reference-To-Video branch."""

    audio: int
    file: int
    image: int
    link: int
    video: int


@with_config(extra="forbid")  # a table row with an unknown key fails to load
class RefMode(TypedDict, total=False):
    """A model's Reference-To-Video branch."""

    types: list[str]
    max: int
    limits: RefLimits
    lengths: list[int]
    resolutions: list[str]
    hide_options: list[str]
    max_length_with_video: int
    exclusive: list[str]
    no_audio_with_video: bool
    images_as_refs: bool  # no image-to-video branch: attached images all go in as refs


@with_config(extra="forbid")  # a table row with an unknown key fails to load
class ModelInfo(TypedDict, total=False):
    """Presentation and capability data for one Pollo model."""

    label: str
    type: str
    options: list[str]
    ref_mode: RefMode
    hidden: str
    video_input: bool
    audio_input: bool
    modes: list[str]
    styles: bool  # the mode is a style code from Pollo's style list
    clip_input: bool  # works on the chat's latest audio or video clip (speech to text)
    deprecated: bool
    note: str
    tool: str


_TABLE = Path(__file__).parent / "tables" / "info.toml"
CORE_MODEL_INFO = load_rows(_TABLE, ModelInfo)
SPEC_ONLY_MODEL_INFO = load_rows(_TABLE.with_name("info_spec_only.toml"), ModelInfo)

MODEL_INFO: dict[str, ModelInfo] = {**CORE_MODEL_INFO, **SPEC_ONLY_MODEL_INFO}
