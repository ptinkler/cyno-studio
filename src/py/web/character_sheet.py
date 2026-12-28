"""A look's pictures joined into one grid, so a character goes to an image model as a single reference picture."""

import hashlib
import threading
from pathlib import Path

from PIL import Image, ImageOps

_CELL = 1024  # the longer side of one picture in the grid
_EMPTY = (24, 24, 24)  # around pictures of another shape, and the corner an odd number leaves
_PAIR = 2  # up to this many pictures share one row
_SQUARE = 4  # up to this many make a 2 x 2 grid; more are three to a row
_PREFIX = "sheet_"
_drawing = threading.Lock()  # a look's preview and its attachment ask for the same grid at the same moment


def _grid(count: int) -> tuple[int, int]:
    """The grid's columns and rows."""
    if count <= _PAIR:
        return count, 1
    columns = 2 if count <= _SQUARE else 3
    return columns, -(-count // columns)


def places(count: int) -> list[str]:
    """Where each picture sits in a grid of `count`, in words ("top left")."""
    columns, rows = _grid(count)
    across = ["left", "right"] if columns == _PAIR else ["left", "middle", "right"]
    if rows == 1:
        return across[:count]
    return [f"{down} {side}" for down in ("top", "bottom") for side in across][:count]


def _draw(paths: list[Path], out: Path) -> None:
    with Image.open(paths[0]) as main:
        width, height = ImageOps.exif_transpose(main).size
    scale = _CELL / max(width, height)  # every cell has the main picture's shape
    cell = max(1, round(width * scale)), max(1, round(height * scale))
    columns, rows = _grid(len(paths))
    sheet = Image.new("RGB", (cell[0] * columns, cell[1] * rows), _EMPTY)
    for n, path in enumerate(paths):
        with Image.open(path) as picture:
            whole = ImageOps.pad(
                ImageOps.exif_transpose(picture).convert("RGB"), cell, Image.Resampling.LANCZOS, color=_EMPTY
            )
        sheet.paste(whole, (cell[0] * (n % columns), cell[1] * (n // columns)))
    sheet.save(out, "JPEG", quality=92)


def sheet(folder: Path, look_id: str, images: list[str]) -> Path | None:
    """The grid of a look's pictures, made once and kept until they change (None: it has none).

    A look with one picture is that picture.
    """
    paths = [path for name in images if (path := folder / name).is_file()]
    if len(paths) <= 1:
        return paths[0] if paths else None
    key = hashlib.sha256("/".join(path.name for path in paths).encode()).hexdigest()[:12]
    out = folder / f"{_PREFIX}{look_id}_{key}.jpg"
    with _drawing:
        if not out.is_file():
            forget(folder, look_id)
            part = out.with_suffix(".part")
            _draw(paths, part)
            part.replace(out)
    return out


def forget(folder: Path, look_id: str) -> None:
    """Delete a look's kept grid."""
    for old in folder.glob(f"{_PREFIX}{look_id}_*"):
        old.unlink(missing_ok=True)
