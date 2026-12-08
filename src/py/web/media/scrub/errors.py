"""Errors from reading a media file's structure."""


class BadMediaError(ValueError):
    """The file isn't laid out the way its format says."""

    def __init__(self, fmt: str) -> None:
        """Name the format whose structure couldn't be followed."""
        super().__init__(f"{fmt} structure could not be followed")
