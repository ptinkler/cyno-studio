"""The attached characters' pictures: what the chat model sees of them, and what its choices send.

A character is shown as one picture, the grid of its chosen look. The chat model can name that grid (`c12`) or a
single picture in it (`c12-1`); several pictures of one character are never sent separately.
"""

from collections.abc import Sequence
from pathlib import Path

from web import character_sheet, characters
from web.chat.constants import CHAT_PREVIEW_SIZE
from web.chat.generation import picture_tag
from web.chat.helpers import conversation_dir
from web.core.metadata.models import Character
from web.media import thumbs
from web.types import JsonValue
from web.uploads.files import adopt_deduped, file_to_data_url


def _grid_id(char: Character) -> str:
    return f"c{char.id}"


def _pictures(char: Character) -> list[tuple[str, str]]:
    """The chosen look's pictures that exist: (the id the chat model knows it by, its reference)."""
    return [
        (f"{_grid_id(char)}-{n}", characters.image_ref(char.id, f))
        for n, f in enumerate(char.images, 1)
        if (characters.char_dir(char.id) / f).is_file()
    ]


def _grid(char: Character) -> Path | None:
    return character_sheet.sheet(characters.char_dir(char.id), char.look["id"], char.images)


def _label(char: Character, ids: Sequence[str]) -> str:
    if len(ids) == 1:
        return f"{picture_tag(ids[0])} {char.name}"
    places = ", ".join(f"{i} {place}" for i, place in zip(ids, character_sheet.places(len(ids)), strict=True))
    own = _grid_id(char)
    return (
        f"{picture_tag(own)} {char.name}, a grid of {len(ids)} pictures: {places}. "
        f"Reference {own} (the whole grid) unless one picture alone suits the shot better; then use that one's id."
    )


def cast_parts(attached: list[Character], *, vision: bool, max_images: int | None = None) -> list[dict[str, JsonValue]]:
    """What the chat model is told about the attached characters: who they are, and one tagged picture of each.

    The first `max_images` go as pixels; any more are named by their tag alone.
    """
    if not attached:
        return []
    parts: list[dict[str, JsonValue]] = [
        {"type": "text", "text": "Characters in this chat:\n" + characters.cast_list(attached)}
    ]
    shown = 0
    for char in attached:
        ids = [pid for pid, _ in _pictures(char)]
        if not ids:
            continue
        parts.append({"type": "text", "text": _label(char, ids)})
        if vision and (max_images is None or shown < max_images) and (path := _grid(char)):
            shown += 1
            picture = thumbs.make_thumb(path, CHAT_PREVIEW_SIZE) or path
            parts.append({"type": "image_url", "image_url": {"url": file_to_data_url(picture)}})
    return parts


def choose(ids: Sequence[str], attached: list[Character], *, grids: bool) -> list[str]:
    """The pictures to send for the ids the chat model named: at most one per character where the model takes grids.

    Without `grids` (a video opens on the picture) a grid becomes the character's main picture.
    """
    swap: dict[str, str] = {}
    for char in attached:
        own, singles = _grid_id(char), [pid for pid, _ in _pictures(char)]
        if singles and (len(singles) == 1 or not grids):
            swap[own] = singles[0]
        elif len({own, *singles}.intersection(ids)) > 1:
            swap.update(dict.fromkeys(singles, own))
    return list(dict.fromkeys(swap.get(i, i) for i in ids))


def picture_refs(attached: list[Character]) -> dict[str, str]:
    """Every single picture of the characters, by its id."""
    return {pid: ref for char in attached for pid, ref in _pictures(char)}


def grid_owners(attached: list[Character]) -> dict[str, Character]:
    """The characters that have a grid (more than one picture), by its id."""
    return {_grid_id(char): char for char in attached if len(_pictures(char)) > 1}


def adopt_grid(conv_id: str, char: Character) -> str:
    """Put a character's grid in the chat, so a card keeps what it was made with when the look changes."""
    path = _grid(char)
    if path is None:
        msg = f"Character {char.id} has no pictures"
        raise FileNotFoundError(msg)
    return adopt_deduped(conversation_dir(conv_id), "up_", path, path.suffix)
