"""Why a source file couldn't be hosted: each message is shown to the user as it is."""


class UploadError(ValueError):
    """A source file could not be hosted publicly."""


class HostedFileUnreachableError(UploadError):
    """The hosted link could not be fetched."""

    def __init__(self, cause: Exception) -> None:
        """Name the kind of network failure."""
        super().__init__(f"the link it gave can't be reached ({type(cause).__name__}: {cause})")


class HostedFileStatusError(UploadError):
    """The hosted link answered with an error status."""

    def __init__(self, status: int) -> None:
        """Give the HTTP status."""
        super().__init__(f"the link it gave answers HTTP {status}")


class NoFileOnPageError(UploadError):
    """The hosted link is a web page, and no link on it serves the file."""

    def __init__(self) -> None:
        """Build the fixed message."""
        super().__init__("the link it gave is a web page, and no link on that page serves the file")


class UploadFailedError(UploadError):
    """The request to the host failed at the network level."""

    def __init__(self, cause: Exception) -> None:
        """Say what went wrong."""
        super().__init__(f"the upload didn't go through ({type(cause).__name__}: {cause})")


class UploadHttpError(UploadError):
    """The host answered the upload with an HTTP error."""

    def __init__(self, status: int, body: str) -> None:
        """Give the status and the start of the reply (unless it's a web page: that says nothing readable)."""
        detail = "" if body.lstrip().startswith("<") else body[:200].strip()
        super().__init__(f"the upload was refused with HTTP {status}" + (f": {detail}" if detail else ""))


class NoLinkInReplyError(UploadError):
    """The host's reply to the upload holds no link."""

    def __init__(self, body: str) -> None:
        """Show the start of the reply."""
        super().__init__(f"its reply holds no link: {body[:200].strip() or '(empty)'}")


class HostError(UploadError):
    """An upload failure, prefixed with the host it happened at."""

    def __init__(self, label: str, cause: Exception) -> None:
        """Name the host and the reason."""
        super().__init__(f"{label}: {cause}")
