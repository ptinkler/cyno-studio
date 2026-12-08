"""The one-time pass that cleans all media stored before cleaning existed.

It runs in the background at startup until it has finished once (a marker file in the data folder
records that), and every startup finishes any in-place write a crash cut short.
"""

import logging
import os
import threading
from collections.abc import Iterator
from pathlib import Path

from web.core import config
from web.media import scrub

log = logging.getLogger(__name__)

VERSION = 2  # raise it to sweep again once more is cleaned (1: pictures; 2: video and audio too)


# The folders under the data directory that hold media (never the whole data directory: in development that
# is the repo itself)
MEDIA_FOLDERS = ("chat", "library", "characters", "assets", "imports")


def _marker() -> Path:
    return config.DB_PATH.parent / f".metadata-swept-v{VERSION}"


def _roots() -> list[Path]:
    roots = [config.ROOT_DIR / name for name in MEDIA_FOLDERS] + [config.cache_dir()]
    return [r for r in roots if r.is_dir()]


def _files(root: Path) -> Iterator[Path]:
    for folder, _dirs, names in os.walk(root):
        for name in names:
            yield Path(folder) / name


def finish_interrupted(roots: list[Path]) -> int:
    """Complete in-place writes a crash cut short, from the copy each left beside its file."""
    done = 0
    for root in roots:
        for spare in _files(root):
            name = spare.name
            if name.startswith(".") and name.endswith(scrub.PENDING + scrub.PARTIAL):
                spare.unlink()  # cut short before it was complete: the file itself was never touched
                continue
            if not (name.startswith(".") and name.endswith(scrub.PENDING)):
                continue
            target = spare.with_name(name[1 : -len(scrub.PENDING)])
            if target.is_file():
                scrub.overwrite_from(target, spare)
                done += 1
            else:
                spare.unlink()
    return done


def sweep() -> int:
    """Clean all stored media; how many files had metadata."""
    roots = _roots()
    finish_interrupted(roots)
    marker = _marker()
    if marker.exists():
        return 0
    cleaned = sum(scrub.clean_file(p) for root in roots for p in _files(root))
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text("done\n")
    log.info("metadata: swept stored media, %d cleaned", cleaned)
    return cleaned


def _sweep_logged() -> None:
    try:
        sweep()
    except OSError:
        log.exception("metadata: the sweep stopped; it runs again at the next start")


def start_sweep() -> threading.Thread:
    """Run `sweep` in the background."""
    t = threading.Thread(target=_sweep_logged, name="metadata-sweep", daemon=True)
    t.start()
    return t
