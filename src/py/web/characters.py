"""Reusable characters for chats and image generation.

Characters have a name, description and reference images.
few reference images.

Attached to a chat (ChatConversation.character_ids), a character's description
is added to the prompt and its images go to the model as reference images, so
it looks the same from one image to the next.

A character made inside a chat is *ad hoc* (Character.conversation_id set):
it only shows in that chat and is deleted with it, until it's promoted to a
saved character (conversation_id None), which can be attached anywhere.

Images live under <data>/characters/<id>/. Elsewhere they're referred to as
"char:<id>/<file>" (e.g. in a chat image's stored reference list).
"""

import re
import shutil
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Self

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from web.auth.users import require_user
from web.core import config
from web.core.metadata import Character, MetadataDB, get_db
from web.media.paths import chat_file
from web.safepath import inside
from web.types import JsonValue
from web.uploads.files import image_media_type, link_or_copy, read_image_upload, safe_filename

_MIN_WORDS_FOR_SHORT_NAME = 2  # a first name only stands in for a name with more than one word

router = APIRouter(prefix="/api/characters", dependencies=[Depends(require_user)])

MAX_IMAGES = 6  # stored per character
REF_PREFIX = "char:"


def char_dir(character_id: int) -> Path:
    """Return the directory holding a character's reference images."""
    # Read config at call time so tests can redirect ROOT_DIR
    return inside(config.ROOT_DIR / "characters", str(int(character_id)))


def char_file(character_id: int, name: str) -> Path:
    """A file in a character's folder (400 for a name with directories in it)."""
    return inside(char_dir(character_id), safe_filename(name))


def image_ref(character_id: int, file: str) -> str:
    """Build the stored reference identifier for a character image."""
    return f"{REF_PREFIX}{character_id}/{file}"


def ref_path(ref: str) -> Path | None:
    """The file behind a "char:<id>/<file>" reference (None if it isn't one)."""
    if not ref.startswith(REF_PREFIX):
        return None
    cid, _, file = ref[len(REF_PREFIX) :].partition("/")
    if not cid.isdigit() or not file or Path(file).name != file or file.startswith("."):
        return None
    return char_file(int(cid), file)


def load(ids: list[int] | None, db: MetadataDB | None = None) -> list[Character]:
    """The characters with these ids, in that order (missing ones skipped)."""
    db = db or get_db()
    chars = [db.get_character(i) for i in dict.fromkeys(ids or [])]
    return [c for c in chars if c]


def require(ids: list[int] | None, db: MetadataDB | None = None) -> list[Character]:
    """Like load(), but 400 if any id doesn't exist."""
    chars = load(ids, db)
    if len(chars) != len(set(ids or [])):
        raise HTTPException(400, "Character not found")
    return chars


def available(conv_id: str | None, db: MetadataDB | None = None) -> list[Character]:
    """The characters a chat can use: every saved one plus its own ad-hoc ones."""
    db = db or get_db()
    return [c for c in db.list_characters() if c.conversation_id is None or c.conversation_id == conv_id]


def _has_name(text: str, name: str) -> bool:
    name = name.strip()
    return bool(name) and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE) is not None


def _part_of(char: Character, other: Character) -> bool:
    """Whether char's name is a shorter whole-word part of other's ("Chloe" in "Chloe Muscle")."""
    return other.id != char.id and len(other.name.strip()) > len(char.name.strip()) and _has_name(other.name, char.name)


def _short_name(char: Character, chars: list[Character]) -> str | None:
    """Return a multi-word name's first word when it uniquely identifies the character.

    For example, return "Chloe" for "Chloe Muscle" if no other character shares that first name.
    """
    words = char.name.split()
    if len(words) < _MIN_WORDS_FOR_SHORT_NAME:
        return None
    first = words[0].lower()
    if any(c.id != char.id and (c.name.strip().lower() == first or c.name.split()[0].lower() == first) for c in chars):
        return None
    return words[0]


def mentioned(chars: list[Character], text: str, prefer: Sequence[Character] = ()) -> list[Character]:
    """Find characters named in text as a whole word, ignoring case.

    Match full names or unambiguous short names, preferring longer or explicit names.
    """
    found = [c for c in chars if _has_name(text, c.name)]
    # Two with one name (a library one attached beside the chat's own): the chat's own
    own_names = {c.name.strip().lower() for c in found if c.conversation_id is not None}
    found = [c for c in found if c.conversation_id is not None or c.name.strip().lower() not in own_names]
    covering = found + list(prefer)
    found = [c for c in found if not any(_part_of(c, o) for o in covering)]
    short = [
        c for c in chars if c not in found and c not in prefer and (n := _short_name(c, chars)) and _has_name(text, n)
    ]
    return found + short


def named(chars: list[Character], names: list[str] | None) -> list[Character]:
    """Resolve model-provided names to known characters.

    Names may match a full character name or an unambiguous short name.
    Names aren't unique: if the user attached a library character with the
    same name as one of this chat's own, the name means the chat's own.
    """
    out: list[Character] = []
    for raw in names or []:
        n = str(raw).strip().lower()
        same = sorted((c for c in chars if c.name.strip().lower() == n), key=lambda c: c.conversation_id is None)
        hit = (same[0] if same else None) or next(
            (c for c in chars if (s := _short_name(c, chars)) and s.lower() == n), None
        )
        if hit and hit not in out:
            out.append(hit)
    return out


def _updated(db: MetadataDB, character_id: int, **fields: JsonValue) -> Character:
    """Update a character that must exist, raising 404 if it has gone."""
    char = db.update_character(character_id, **fields)
    if char is None:
        raise HTTPException(404, "Character not found")
    return char


def create_from_files(
    name: str,
    description: str,
    files: list[Path],
    conversation_id: str | None,
    db: MetadataDB | None = None,
) -> Character:
    """A new character with copies of these image files (ad hoc in `conversation_id` if set)."""
    db = db or get_db()
    char = db.create_character(name, description, conversation_id)
    return _updated(db, char.id, images=_copy_files(char.id, files))


def _copy_files(character_id: int, files: list[Path]) -> list[str]:
    """Copy image files into the character's folder under fresh names; the names, in order."""
    d = char_dir(character_id)
    d.mkdir(parents=True, exist_ok=True)
    names: list[str] = []
    for f in files[:MAX_IMAGES]:
        name_on_disk = f"img_{uuid.uuid4().hex[:12]}{f.suffix.lower()}"
        shutil.copyfile(f, d / name_on_disk)
        names.append(name_on_disk)
    return names


def replace_images(char: Character, files: list[Path], db: MetadataDB) -> Character:
    """Give the character copies of these files as its reference images, dropping the old ones."""
    names = _copy_files(char.id, files)
    for old in char.images:
        char_file(char.id, old).unlink(missing_ok=True)
    return _updated(db, char.id, images=names)


def copy_to_conversation(char: Character, conversation_id: str, db: MetadataDB | None = None) -> Character:
    """Copy a character into another chat as an ad-hoc character.

    The copied images keep their existing file names.
    """
    db = db or get_db()
    copy = db.create_character(char.name, char.description, conversation_id)
    d = char_dir(copy.id)
    d.mkdir(parents=True, exist_ok=True)
    files = [f for f in char.images if (char_dir(char.id) / f).is_file()]
    for f in files:
        shutil.copyfile(char_dir(char.id) / f, d / f)
    return _updated(db, copy.id, images=files)


def describe(chars: list[Character]) -> str:
    """The characters as a prompt block ('' for none)."""
    if not chars:
        return ""
    lines = [f"- {c.name}: {c.description.strip()}" if c.description.strip() else f"- {c.name}" for c in chars]
    return (
        "Characters (keep each one's appearance consistent with this description and the reference images):\n"
        + "\n".join(lines)
    )


def with_characters(prompt: str, chars: list[Character]) -> str:
    """The prompt with the characters' descriptions appended."""
    block = describe(chars)
    return f"{prompt}\n\n{block}" if block else prompt


def reference_refs(
    chars: list[Character],
    limit: int | None = None,
    per_character: int | None = None,
    skip: set[str] | frozenset[str] | tuple[str, ...] = (),
) -> list[str]:
    """Return character image references up to the requested limits.

    Images are interleaved by character so each gets one before any gets two.
    """
    refs: list[str] = []
    files = {
        c.id: [f for f in c.images if (char_dir(c.id) / f).is_file() and image_ref(c.id, f) not in skip] for c in chars
    }
    rounds = MAX_IMAGES if per_character is None else min(per_character, MAX_IMAGES)
    for i in range(rounds):
        for c in chars:
            if i < len(files[c.id]):
                refs.append(image_ref(c.id, files[c.id][i]))
                if limit is not None and len(refs) >= limit:
                    return refs
    return refs


def delete_for_conversation(conv_id: str, db: MetadataDB | None = None) -> None:
    """Delete a chat's ad-hoc characters and their files (the chat is being deleted)."""
    db = db or get_db()
    for c in db.list_characters():
        if c.conversation_id == conv_id:
            delete(c.id, db)


def delete(character_id: int, db: MetadataDB) -> None:
    """Delete a character, its files, and its place in any chat."""
    db.delete_character(character_id)
    shutil.rmtree(char_dir(character_id), ignore_errors=True)
    for conv in db.list_conversations(limit=None):
        if character_id in conv.character_ids:
            db.update_conversation(conv.id, character_ids=[i for i in conv.character_ids if i != character_id])


class CharacterInfo(BaseModel):
    """A reusable character with reference images."""

    id: int
    name: str
    description: str
    images: list[str]  # file names, main one first
    conversation_id: str | None  # set for an ad hoc character that belongs to that chat
    adhoc: bool
    created_at: str | None
    updated_at: str | None

    @classmethod
    def of(cls, char: Character) -> Self:
        """The public view of a stored character."""
        return cls.model_validate(char.to_dict())


class ListedCharacter(CharacterInfo):
    """A character in the list, with the title of the chat an ad hoc one belongs to."""

    conversation_title: str | None


class CharacterList(BaseModel):
    """The characters the caller may see."""

    characters: list[ListedCharacter]


class DeletedCharacter(BaseModel):
    """The id of the character a delete removed."""

    deleted: int


class CharacterIn(BaseModel):
    """Character details accepted when creating a character."""

    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=4000)
    conversation_id: str | None = None  # set = ad hoc in that chat (and attached to it)


class CharacterUpdate(BaseModel):
    """Optional character fields to update."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=4000)
    images: list[str] | None = None  # reorder (first = main) or drop images


class CopyFromChat(BaseModel):
    """Reference to an image stored in a chat."""

    conversation_id: str
    file: str


def _require_char(character_id: int) -> Character:
    char = get_db().get_character(character_id)
    if not char:
        raise HTTPException(404, "Character not found")
    return char


@router.get("")
def api_list_characters(conversation_id: str | None = None, *, include_adhoc: bool = False) -> CharacterList:
    """List saved characters and relevant ad-hoc characters.

    Set ``include_adhoc`` to include all chats' ad-hoc characters for management.
    """
    db = get_db()
    titles: dict[str, str] = {}
    if include_adhoc:
        titles = db.conversation_titles()
    return CharacterList(
        characters=[
            ListedCharacter.model_validate({**c.to_dict(), "conversation_title": titles.get(c.conversation_id or "")})
            for c in db.list_characters()
            if c.conversation_id is None or include_adhoc or c.conversation_id == conversation_id
        ]
    )


@router.post("")
def api_create_character(data: CharacterIn) -> CharacterInfo:
    """Create a saved character or attach an ad-hoc one to a chat."""
    db = get_db()
    conv = None
    if data.conversation_id:
        conv = db.get_conversation(data.conversation_id)
        if not conv:
            raise HTTPException(400, "Conversation not found")
    char = db.create_character(data.name.strip(), data.description.strip(), data.conversation_id)
    if conv:
        db.update_conversation(conv.id, character_ids=[*conv.character_ids, char.id])
    return CharacterInfo.of(char)


@router.get("/{character_id}")
def api_get_character(character_id: int) -> CharacterInfo:
    """Return one character by ID."""
    return CharacterInfo.of(_require_char(character_id))


@router.patch("/{character_id}")
def api_update_character(character_id: int, data: CharacterUpdate) -> CharacterInfo:
    """Update a character's name, description or reference images."""
    char = _require_char(character_id)
    fields: dict[str, JsonValue] = {}
    if data.name is not None:
        fields["name"] = data.name.strip()
    if data.description is not None:
        fields["description"] = data.description.strip()
    if data.images is not None:
        keep = [f for f in dict.fromkeys(data.images) if f in char.images]
        if set(keep) != set(data.images):
            raise HTTPException(400, "Unknown image")
        for f in set(char.images) - set(keep):
            char_file(character_id, f).unlink(missing_ok=True)
        fields["images"] = keep
    return CharacterInfo.of(_updated(get_db(), character_id, **fields))


@router.delete("/{character_id}")
def api_delete_character(character_id: int) -> DeletedCharacter:
    """Delete a character and its stored images.

    Existing chats and generations continue working without sending the character.
    """
    _require_char(character_id)
    delete(character_id, get_db())
    return DeletedCharacter(deleted=character_id)


@router.post("/{character_id}/promote")
def api_promote_character(character_id: int) -> CharacterInfo:
    """Turn an ad-hoc chat character into a saved one, attachable anywhere."""
    _require_char(character_id)
    return CharacterInfo.of(_updated(get_db(), character_id, conversation_id=None))


def _add_image(char: Character, content: bytes, ext: str, source: Path | None = None) -> CharacterInfo:
    """Add a picture to a character, unless it already has this very picture; `source` is linked, not copied."""
    if any((path := char_dir(char.id) / f).is_file() and path.read_bytes() == content for f in char.images):
        return CharacterInfo.of(char)
    if len(char.images) >= MAX_IMAGES:
        raise HTTPException(400, f"A character can have up to {MAX_IMAGES} images")
    name = f"img_{uuid.uuid4().hex[:12]}{ext}"
    d = char_dir(char.id)
    d.mkdir(parents=True, exist_ok=True)
    if source:
        link_or_copy(source, d / name)
    else:
        (d / name).write_bytes(content)
    return CharacterInfo.of(_updated(get_db(), char.id, images=[*char.images, name]))


def add_image_from_file(char: Character, source: Path) -> CharacterInfo:
    """Add an image file to the character, linked to the original rather than copied (used by the media library too)."""
    if not source.is_file() or not image_media_type(source):
        raise HTTPException(404, "Image not found")
    return _add_image(char, source.read_bytes(), source.suffix.lower(), source)


@router.post("/{character_id}/images")
async def api_upload_character_image(character_id: int, file: Annotated[UploadFile, File(...)]) -> CharacterInfo:
    """Upload a reference image to a character."""
    char = _require_char(character_id)
    content, ext = await read_image_upload(file)
    return _add_image(char, content, ext)


@router.post("/{character_id}/images/from-chat")
def api_character_image_from_chat(character_id: int, data: CopyFromChat) -> CharacterInfo:
    """Copy an image from a chat (uploaded or generated) into the character."""
    char = _require_char(character_id)
    return add_image_from_file(char, chat_file(data.conversation_id, data.file))


@router.get("/{character_id}/images/{filename}")
def api_character_image(character_id: int, filename: str) -> FileResponse:
    """Serve a character reference image."""
    path = char_file(character_id, filename)  # rejects traversal (400)
    if not get_db().get_character(character_id):  # tenant-scoped: another user's id → not found
        raise HTTPException(404, "Not found")
    if not path.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(
        path, media_type=image_media_type(path), headers={"Cache-Control": "private, max-age=31536000, immutable"}
    )
