"""Folder contents read once per media-list build: one directory read instead of a lookup per file.

The data may live on network storage (NFS), where every stat is a round trip; a library of a few thousand files took
seconds to list one file at a time.
"""

import os
from datetime import datetime
from pathlib import Path


class Folders:
    """The files in each folder asked about, each folder read once."""

    def __init__(self) -> None:
        self._seen: dict[Path, dict[str, os.DirEntry[str]]] = {}

    def files(self, folder: Path) -> dict[str, os.DirEntry[str]]:
        """The regular files in `folder` by name (none when it can't be read)."""
        if folder not in self._seen:
            try:
                with os.scandir(folder) as found:
                    self._seen[folder] = {e.name: e for e in found if e.is_file()}
            except OSError:
                self._seen[folder] = {}
        return self._seen[folder]

    def file(self, path: Path) -> os.DirEntry[str] | None:
        """The file at `path`, if it is one."""
        return self.files(path.parent).get(path.name)


def stat_of(entry: os.DirEntry[str]) -> os.stat_result | None:
    """A listed file's stat (None when it went since the folder was read)."""
    try:
        return entry.stat()
    except OSError:
        return None


def entry_mtime_iso(entry: os.DirEntry[str]) -> str | None:
    """A listed file's modification time as an ISO string."""
    st = stat_of(entry)
    return datetime.fromtimestamp(st.st_mtime).astimezone().isoformat() if st else None
