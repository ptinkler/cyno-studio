"""Venice's text, image and edit models as written down (rows in tables/{text,image,inpaint}.toml).

Venice's /models still supplies the prices, read live; everything else about a model is its row, so a model
Venice adds stays hidden until its row is added (scripts/venice_listed_rows.py prints it).
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict, cast

from pydantic import with_config

from web.providers.tables import load_list
from web.providers.venice.types import Model
from web.types import JsonValue


@with_config(extra="forbid")
class Capabilities(TypedDict, total=False):
    """The capability flags the catalogue reads, named as Venice names them."""

    supportsVision: bool
    supportsFunctionCalling: bool
    supportsE2EE: bool
    supportsTeeAttestation: bool


@with_config(extra="forbid")
class Constraints(TypedDict, total=False):
    """The image settings the catalogue reads, named as Venice names them."""

    defaultResolution: str
    aspectRatios: list[str]
    resolutions: list[str]
    maxInputImages: int


@with_config(extra="forbid")  # a row with an unknown key fails to load
@dataclass(frozen=True, slots=True)
class ListedModel:
    """One Venice text, image or edit model: its /models record without the prices."""

    id: str
    name: str
    created: int = 0
    context_length: int | None = None
    uncensored: bool = False
    privacy: str | None = None
    # How many images a text model takes in one request, where Venice's maxImages doesn't say (found by sending 41)
    max_images: int | None = None
    capabilities: Capabilities = field(default_factory=Capabilities)
    constraints: Constraints = field(default_factory=Constraints)

    def model(self, pricing: dict[str, JsonValue]) -> Model:
        """The catalogue's view of this row, priced from Venice's live listing."""
        return Model(
            id=self.id,
            name=self.name,
            created=self.created,
            context_length=self.context_length,
            uncensored=self.uncensored,
            privacy=self.privacy,
            capabilities=cast("dict[str, JsonValue]", dict(self.capabilities)),
            pricing=pricing,
            constraints=cast("dict[str, JsonValue]", dict(self.constraints)),
            max_images=self.max_images,
        )


_DIR = Path(__file__).parent / "tables"
TEXT_MODELS: tuple[ListedModel, ...] = tuple(load_list(_DIR / "text.toml", ListedModel))
IMAGE_MODELS: tuple[ListedModel, ...] = tuple(load_list(_DIR / "image.toml", ListedModel))
INPAINT_MODELS: tuple[ListedModel, ...] = tuple(load_list(_DIR / "inpaint.toml", ListedModel))
