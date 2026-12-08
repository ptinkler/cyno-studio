"""WebP without metadata: the EXIF and XMP chunks dropped and the header's flags for them cleared."""

from web.media.scrub.errors import BadMediaError

_KEEP = frozenset({b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP"})
_EXIF_FLAG, _XMP_FLAG = 0x08, 0x04


def strip(data: bytes) -> bytes:
    """`data` with only the picture, animation and colour-profile chunks."""
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise BadMediaError("WebP")
    end_of_riff = min(len(data), 8 + int.from_bytes(data[4:8], "little"))
    chunks: list[bytes] = []
    i = 12
    while i + 8 <= end_of_riff:
        kind = data[i : i + 4]
        size = int.from_bytes(data[i + 4 : i + 8], "little")
        end = i + 8 + size + (size & 1)
        if i + 8 + size > len(data):
            raise BadMediaError("WebP")
        chunk = data[i : min(end, len(data))]
        if kind == b"VP8X" and size >= 1:
            chunk = chunk[:8] + bytes((chunk[8] & ~(_EXIF_FLAG | _XMP_FLAG) & 0xFF,)) + chunk[9:]
        if kind in _KEEP:
            chunks.append(chunk)
        i = end
    body = b"WEBP" + b"".join(chunks)
    return b"RIFF" + len(body).to_bytes(4, "little") + body
