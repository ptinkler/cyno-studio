"""GIF without metadata: comments and application blocks dropped, except the one that makes it loop."""

from web.media.scrub.errors import BadMediaError

_IMAGE, _EXTENSION, _TRAILER = 0x2C, 0x21, 0x3B
_COMMENT, _APPLICATION = 0xFE, 0xFF
_LOOPING = (b"NETSCAPE2.0", b"ANIMEXTS1.0")


def _color_table(packed: int) -> int:
    """The size of the colour table a packed-fields byte announces (0 when there is none)."""
    return 3 * 2 ** ((packed & 0x07) + 1) if packed & 0x80 else 0


def _sub_blocks(data: bytes, i: int) -> int:
    """Where the run of data sub-blocks starting at `i` ends (past its zero terminator)."""
    while True:
        if i >= len(data):
            raise BadMediaError("GIF")
        size = data[i]
        i += 1 + size
        if size == 0:
            return i


def strip(data: bytes) -> bytes:
    """`data` with only the pictures, their timing and the loop setting."""
    if data[:3] != b"GIF":
        raise BadMediaError("GIF")
    i = 13 + _color_table(data[10])
    out = [data[:i]]
    while i < len(data):
        start, block = i, data[i]
        if block == _TRAILER:
            out.append(b"\x3b")
            return b"".join(out)
        if block == _IMAGE:
            i = start + 10 + _color_table(data[start + 9])
            i = _sub_blocks(data, i + 1)  # past the LZW code size byte, then the picture data
            out.append(data[start:i])
        elif block == _EXTENSION:
            label = data[i + 1]
            i = _sub_blocks(data, i + 2)
            app_id = data[start + 3 : start + 14]
            if label != _COMMENT and (label != _APPLICATION or app_id in _LOOPING):
                out.append(data[start:i])
        else:
            raise BadMediaError("GIF")
    raise BadMediaError("GIF")
