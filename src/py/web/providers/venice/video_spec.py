"""The shape of a Venice video model's row (rows live in tables/video/*.toml).

Venice's /models doesn't say which inputs a model takes or how many, so every
model is written down here, from Venice's docs and its free request validator
(scripts/venice_video_rows.py prints a new model's row). A model Venice adds
stays hidden until its row is added.
"""

from dataclasses import dataclass

from pydantic import with_config


@with_config(extra="forbid")  # a row with an unknown key fails to load
@dataclass(frozen=True, slots=True)
class Variant:
    """One Venice model id and the settings it accepts."""

    id: str
    durations: tuple[str, ...]
    resolutions: tuple[str, ...]
    aspect_ratios: tuple[str, ...]
    audio: bool = False
    audio_configurable: bool = False


# How a prompt names its references, from Venice's docs: ``kind`` is Image / Video / Audio, ``n`` counts from 1
BRACKET_NAMES = "<{kind} {n}>"  # Seedance: <Image 1>
AT_NAMES = "@{kind}{n}"  # Wan 3.0, Grok Imagine: @Image1


@with_config(extra="forbid")  # a row with an unknown key fails to load
@dataclass(frozen=True, slots=True)
class RefLimits:
    """How many reference images, videos and sounds a reference model takes (0: not at all).

    ``names`` is how its prompt names them (one of the formats above); without it the model gets no
    @ picker, because Venice doesn't document how it reads them.
    """

    image: int = 0
    video: int = 0
    audio: int = 0
    names: str | None = None


@with_config(extra="forbid")  # a row with an unknown key fails to load
@dataclass(frozen=True, slots=True)
class SourceInputs:
    """How a source-video model is fed: where the clip goes and whether photos go beside it."""

    video_field: str = "video_url"  # a ``…_urls`` field takes a list
    photos: int = 0  # how many ``reference_image_urls`` beside the clip
    photos_required: bool = False


@with_config(extra="forbid")  # a row with an unknown key fails to load
@dataclass(frozen=True, slots=True)
class VideoModel:
    """One picker entry: a family and its model ids (a standard one pairs text→video with image→video)."""

    name: str
    family: str
    text: Variant | None = None
    image: Variant | None = None
    privacy: str = "anonymized"
    uncensored: bool = False
    created: int = 0
    refs: RefLimits | None = None
    source: SourceInputs | None = None

    @property
    def id(self) -> str:
        """The entry's id: its text→video model's, else its only model's."""
        first = self.text or self.image
        if first is None:
            msg = f"{self.name} has no model id"
            raise ValueError(msg)
        return first.id
