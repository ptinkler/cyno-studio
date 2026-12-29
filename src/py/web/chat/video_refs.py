"""The pictures the chat model names for a video: frames, or named references when a character is among them.

A model with a `ref_mode` takes either: frames to open and close on, or references its prompt mentions as [@image1].
"""

import re
from collections.abc import Sequence

from web import characters
from web.chat.catalogue import ModelInfo
from web.chat.helpers import conversation_dir
from web.types import JsonValue
from web.uploads.files import adopt_deduped


def reference_limit(info: ModelInfo | None) -> int:
    """How many pictures the video model takes as named references (0: none)."""
    ref_mode = (info or {}).get("ref_mode")
    if not ref_mode or "image" not in (ref_mode.get("types") or ["image"]):
        return 0
    return (ref_mode.get("limits") or {}).get("image") or ref_mode.get("max") or 1


def takes_grids(info: ModelInfo | None) -> bool:
    """Whether a character's grid can go: not to a model that only opens on or animates its pictures."""
    if info is None:
        return False
    return reference_limit(info) > 0 or (bool(info.get("reference_images")) and not info.get("frame_images"))


def max_pictures(info: ModelInfo | None, *, with_character: bool) -> int | None:
    """How many pictures a call can name (None: unknown)."""
    if info is None:
        return None  # not in the model list (yet): the provider says if it can't
    if with_character and (most := reference_limit(info)):
        return most
    if info.get("reference_images") or info.get("family") == "motion":
        return info.get("max_refs")
    frames = info.get("frame_images") or []
    return 2 if "last_frame" in frames else 1 if "first_frame" in frames else 0


def at_most(what: str, most: int | None) -> str:
    """`what`, with the limit when there is one."""
    return f"{what} At most {most}." if most else what


def pictures_help(info: ModelInfo | None) -> str:
    """What the video model does with pictures ('' when it takes none)."""
    if info is None:
        return "The first picture is the video's opening frame."
    if info.get("reference_images") or info.get("family") == "motion":
        return at_most("Pictures the video model uses as references, in order.", info.get("max_refs"))
    frames = info.get("frame_images") or []
    if "last_frame" in frames:
        what = "The first picture is the video's opening frame, a second its closing frame."
    elif "first_frame" in frames:
        what = "The picture the video opens on (one)."
    else:
        what = ""
    most = reference_limit(info)
    if not most:
        return what
    return at_most(
        f"{what} With a character's picture among them, all are references instead, not frames.".lstrip(), most
    )


def named(conv_id: str, prompt: str, refs: Sequence[str], names: Sequence[str | None]) -> tuple[str, list[JsonValue]]:
    """The prompt and the named references for `refs`; `names` says which character each shows (None: no character).

    Each character's name gets their picture's mention, as a prompt written in Video mode has.
    """
    items: list[JsonValue] = []
    for n, (ref, name) in enumerate(zip(refs, names, strict=True), 1):
        path = characters.ref_path(ref)
        file = adopt_deduped(conversation_dir(conv_id), "up_", path, path.suffix) if path else ref
        items.append({"file": file, "name": f"image{n}", "type": "image"})
        mention = f"[@image{n}]"
        if name and mention not in prompt:
            said = re.search(rf"(?<!\w){re.escape(name)}(?!\w)", prompt)
            prompt = (
                f"{prompt[: said.end()]} {mention}{prompt[said.end() :]}" if said else f"{prompt}\n{name}: {mention}"
            )
    return prompt, items
