"""PNG without metadata: only the chunks that draw the picture are kept."""

from web.media.scrub.errors import BadMediaError

SIGNATURE = b"\x89PNG\r\n\x1a\n"

# Pixels, palette, transparency, colour and animation; text, EXIF, times and anything unknown go
_KEEP = frozenset({
    b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS",
    b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT", b"cICP", b"mDCv", b"cLLI", b"bKGD", b"pHYs",
    b"acTL", b"fcTL", b"fdAT",
})  # fmt: skip


def strip(data: bytes) -> bytes:
    """`data` with only the chunks in `_KEEP`, and nothing after the end chunk."""
    if not data.startswith(SIGNATURE):
        raise BadMediaError("PNG")
    out = [SIGNATURE]
    i = len(SIGNATURE)
    while i + 8 <= len(data):
        length = int.from_bytes(data[i : i + 4])
        kind = data[i + 4 : i + 8]
        end = i + 12 + length
        if end > len(data):
            raise BadMediaError("PNG")
        if kind in _KEEP:
            out.append(data[i:end])
        i = end
        if kind == b"IEND":
            return b"".join(out)
    raise BadMediaError("PNG")
