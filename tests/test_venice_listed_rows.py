"""scripts/venice_listed_rows.py: the rows it prints for Venice's text, image and edit models."""

from typing import TYPE_CHECKING

from scripts import venice_listed_rows as listed_rows
from web.providers.venice import listed_models
from web.providers.venice.listed_models import ListedModel

if TYPE_CHECKING:
    from web.types import JsonValue


def test_a_row_keeps_the_record_without_prices_or_false_flags() -> None:
    """Test that a printed row loads back as the record minus prices, unknown keys and false flags."""
    record: dict[str, JsonValue] = {
        "id": "m-1",
        "created": 1790000000,
        "model_spec": {
            "name": "M 1",
            "availableContextTokens": 128000,
            "uncensored": True,
            "privacy": "private",
            "pricing": {"input": {"usd": 1}},
            "capabilities": {"supportsVision": True, "supportsFunctionCalling": False, "optimizedForCode": True},
            "constraints": {"aspectRatios": ["1:1"], "promptCharacterLimit": 1500},
        },
    }
    offline: dict[str, JsonValue] = {"id": "off", "model_spec": {"offline": True}}
    assert listed_rows.rows_of([record, offline]) == (
        ListedModel(
            "m-1",
            "M 1",
            created=1790000000,
            context_length=128000,
            uncensored=True,
            privacy="private",
            capabilities={"supportsVision": True},
            constraints={"aspectRatios": ["1:1"]},
        ),
    )


def test_the_app_tables_have_rows() -> None:
    """Test that every table loads, with no id twice."""
    for rows in (listed_models.TEXT_MODELS, listed_models.IMAGE_MODELS, listed_models.INPAINT_MODELS):
        ids = [r.id for r in rows]
        assert ids
        assert len(ids) == len(set(ids))
