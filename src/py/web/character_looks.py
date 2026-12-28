"""A character's looks: each a name and its own pictures, sent to an image model as one grid.

A new look can be uploaded, or made by an image model from a description, with the character's chosen look as the
reference. "look:<character id>/<look id>" names a look's grid where a picture's reference goes.
"""

import base64
import binascii
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from web import character_sheet, characters, providers
from web.auth.users import require_user
from web.characters import CharacterInfo
from web.chat.catalogue import model_info
from web.chat.constants import IMAGE_EXTS
from web.core.metadata import Character, get_db
from web.core.metadata.characters import new_look
from web.core.metadata.models import Look
from web.media import scrub
from web.providers import ImageRequest, openrouter
from web.storage import quota
from web.uploads.files import image_media_type, is_blank_image

router = APIRouter(prefix="/api/characters", dependencies=[Depends(require_user)])

LOOK_PREFIX = "look:"
MAX_LOOKS = 30
_PORTRAIT = "3:4"
_CLOTHING = "The last image shows clothing or items to use."
_PROMPT = (
    "The first image shows one character{several}. Make one new picture of exactly the same character: the same "
    "face, hair, skin, build, age, marks and art style, except where the change below says otherwise. "
    "Change: {change}. {clothing} Show them once, head to toe, on a plain light background. One single picture, "
    "not a grid or collage."
)


class LookIn(BaseModel):
    """A look added by hand; its pictures follow."""

    name: str = Field(min_length=1, max_length=100)


class LookUpdate(BaseModel):
    """Optional look fields to update."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    images: list[str] | None = None  # reorder (first = main) or drop images


class MakeLook(BaseModel):
    """A look for an image model to make from the character's chosen one."""

    model: str
    name: str = Field(min_length=1, max_length=100)
    change: str = Field(min_length=1, max_length=2000)  # what is different: outfit, hair, style
    clothing: str | None = Field(default=None, max_length=12_000_000)  # a picture of the clothing, as a data URL


class MadeLook(BaseModel):
    """The character with its new look, and what making it cost (whichever the provider reports)."""

    character: CharacterInfo
    cost: float | None  # USD
    credits: float | None  # Pollo's


def _sheet(char: Character, look: Look) -> Path | None:
    return character_sheet.sheet(characters.char_dir(char.id), look["id"], look["images"])


def sheet_for(ref: str) -> Path:
    """The grid a "look:<character id>/<look id>" reference names (404 unless it is the user's own)."""
    character_id, _, look_id = ref.removeprefix(LOOK_PREFIX).partition("/")
    if not character_id.isdigit():
        raise HTTPException(404, "Look not found")
    char = characters.require_character(int(character_id))
    path = _sheet(char, characters.find_look(char, look_id))
    if path is None:
        raise HTTPException(404, "This look has no pictures")
    return path


def _ensure_place(char: Character) -> None:
    if len(char.looks) >= MAX_LOOKS:
        raise HTTPException(400, f"A character can have up to {MAX_LOOKS} looks")


@router.post("/{character_id}/looks")
def api_add_look(character_id: int, data: LookIn) -> CharacterInfo:
    """Add an empty look, last in the list."""
    char = characters.require_character(character_id)
    _ensure_place(char)
    return CharacterInfo.of(characters.save_looks(char, [*char.looks, new_look(data.name.strip())]))


@router.patch("/{character_id}/looks/{look_id}")
def api_update_look(character_id: int, look_id: str, data: LookUpdate) -> CharacterInfo:
    """Rename a look, or reorder or drop its pictures."""
    char = characters.require_character(character_id)
    old = characters.find_look(char, look_id)
    images = old["images"] if data.images is None else characters.reordered(old, data.images)
    changed = Look(id=look_id, name=data.name.strip() if data.name else old["name"], images=images)
    return CharacterInfo.of(characters.save_looks(char, [changed if k["id"] == look_id else k for k in char.looks]))


@router.delete("/{character_id}/looks/{look_id}")
def api_delete_look(character_id: int, look_id: str) -> CharacterInfo:
    """Delete a look and its pictures; a character keeps at least one."""
    char = characters.require_character(character_id)
    characters.find_look(char, look_id)
    if len(char.looks) == 1:
        raise HTTPException(400, "A character needs at least one look")
    character_sheet.forget(characters.char_dir(character_id), look_id)
    return CharacterInfo.of(characters.save_looks(char, [k for k in char.looks if k["id"] != look_id]))


@router.get("/{character_id}/looks/{look_id}/sheet")
def api_look_sheet(character_id: int, look_id: str) -> FileResponse:
    """Serve a look's pictures as the one grid an image model gets."""
    path = sheet_for(f"{LOOK_PREFIX}{character_id}/{look_id}")
    return FileResponse(path, media_type=image_media_type(path), headers={"Cache-Control": "private, no-cache"})


def _clothing_file(folder: Path, data_url: str) -> Path:
    """The clothing picture as a file beside the character's own, for as long as the request takes."""
    head, _, body = data_url.partition(",")
    ext = IMAGE_EXTS.get(head.removeprefix("data:").removesuffix(";base64"))
    if ext is None:
        raise HTTPException(400, "The clothing picture must be a PNG, JPEG or WebP")
    try:
        content = scrub.clean_bytes(base64.b64decode(body, validate=True), ext)
    except (binascii.Error, scrub.BadMediaError) as e:
        raise HTTPException(400, "The clothing picture can't be read") from e
    path = folder / f"clothing_{uuid.uuid4().hex[:12]}{ext}"
    path.write_bytes(content)
    return path


def _generate(data: MakeLook, char: Character, refs: list[Path]) -> tuple[bytes, str, float | None, float | None]:
    """One picture of the new look: its bytes and file extension, and its cost in USD and in credits."""
    ratios = (model_info("image", data.model) or {}).get("aspect_ratios") or []
    prompt = _PROMPT.format(
        several=", in several pictures" if len(char.images) > 1 else "",
        change=data.change.strip().rstrip("."),
        clothing=_CLOTHING if data.clothing else "",
    )
    ratio = _PORTRAIT if _PORTRAIT in ratios else None
    try:
        images, cost, credit_cost, _ = providers.generate_image(
            ImageRequest(data.model, prompt, aspect_ratio=ratio, ref_paths=refs)
        )
    except openrouter.OpenRouterError as e:
        raise HTTPException(502, str(e)) from e
    kept = [(content, media_type) for content, media_type in images if not is_blank_image(content)]
    if not kept:
        raise HTTPException(502, "The model sent back no picture: its content filter may have blocked it")
    content, media_type = kept[0]
    return scrub.clean_bytes(content), IMAGE_EXTS.get(media_type, ".png"), cost, credit_cost


def _ensure_takes(model: str, count: int) -> None:
    """400 unless the image model takes this many reference pictures."""
    info = model_info("image", model) or {}
    if info.get("tool") or "image" not in (info.get("input_modalities") or []):
        raise HTTPException(400, "Pick an image model that takes reference pictures")
    most = info.get("max_refs")
    if most is not None and count > most:
        raise HTTPException(400, "This image model takes one picture: pick another, or leave out the clothing picture")


@router.post("/{character_id}/looks/make")
def api_make_look(character_id: int, data: MakeLook) -> MadeLook:
    """Make a new look with an image model, from the character's chosen look and a description of what changes.

    The look is saved and chosen here, so a picture that was paid for is kept even if the page has gone.
    """
    char = characters.require_character(character_id)
    _ensure_place(char)
    base = _sheet(char, char.look)
    if base is None:
        raise HTTPException(400, "Add a picture of them first")
    _ensure_takes(data.model, 2 if data.clothing else 1)
    if message := quota.full_message():
        raise HTTPException(quota.STORAGE_FULL, message)
    folder = characters.char_dir(character_id)
    clothing = _clothing_file(folder, data.clothing) if data.clothing else None
    try:
        content, ext, cost, credit_cost = _generate(data, char, [base, clothing] if clothing else [base])
    finally:
        if clothing:
            clothing.unlink(missing_ok=True)
    name = f"img_{uuid.uuid4().hex[:12]}{ext}"
    (folder / name).write_bytes(content)
    look = new_look(data.name.strip(), [name])
    now = characters.require_character(character_id)  # it may have changed while the model worked
    characters.save_looks(now, [*now.looks, look])
    chosen = get_db().update_character(character_id, look_id=look["id"])
    return MadeLook(character=CharacterInfo.of(chosen or now), cost=cost, credits=credit_cost)
