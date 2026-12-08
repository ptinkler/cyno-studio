"""JPEG without metadata: segment by segment, the picture data untouched."""

from web.media.scrub.errors import BadMediaError

MARK = 0xFF
SOI, EOI, SOS, COM = 0xD8, 0xD9, 0xDA, 0xFE
APP0, APP2, APP14, APP15 = 0xE0, 0xE2, 0xEE, 0xEF
RST0, RST7, TEM = 0xD0, 0xD7, 0x01
LENGTH_BYTES = 2

# The APP segments a decoder needs: JFIF's header, the colour profile, Adobe's colour transform
_KEEP_APP = {APP0: b"JFIF\0", APP2: b"ICC_PROFILE\0", APP14: b"Adobe"}


def _bad() -> BadMediaError:
    return BadMediaError("JPEG")


def _keep(marker: int, payload: bytes) -> bool:
    if marker == COM:
        return False
    if APP0 <= marker <= APP15:
        prefix = _KEEP_APP.get(marker)
        return prefix is not None and payload.startswith(prefix)
    return True


def _standalone(marker: int) -> bool:
    """A marker with no length or payload after it."""
    return RST0 <= marker <= RST7 or marker in {TEM, SOI}


def _scan_end(data: bytes, i: int) -> int:
    """Where the entropy-coded data starting at `i` ends: the next real marker."""
    while True:
        j = data.find(MARK.to_bytes(), i)
        if j < 0 or j + 1 >= len(data):
            raise _bad()
        nxt = data[j + 1]
        if nxt == 0 or RST0 <= nxt <= RST7:
            i = j + 2  # a stuffed 0xFF, or a restart marker inside the data
        elif nxt == MARK:  # a fill byte before a marker
            i = j + 1
        else:
            return j


def _next_marker(data: bytes, i: int) -> tuple[int, int]:
    """The marker at `i` (past any fill bytes), and where its segment starts."""
    if i >= len(data) or data[i] != MARK:
        raise _bad()
    while i < len(data) and data[i] == MARK:
        i += 1
    if i >= len(data):
        raise _bad()
    return data[i], i + 1


def _segment_end(data: bytes, i: int) -> int:
    end = i + int.from_bytes(data[i : i + LENGTH_BYTES])
    if end < i + LENGTH_BYTES or end > len(data):
        raise _bad()
    return end


def strip(data: bytes) -> bytes:
    """`data` without EXIF, XMP, IPTC, comments, thumbnails or anything after the picture."""
    if data[:2] != bytes((MARK, SOI)):
        raise _bad()
    out = [data[:2]]
    i = 2
    while True:
        marker, i = _next_marker(data, i)
        if marker == EOI:
            out.append(bytes((MARK, EOI)))
            return b"".join(out)  # anything after it (extra pictures, vendor trailers) is dropped
        if _standalone(marker):
            out.append(bytes((MARK, marker)))
            continue
        end = _segment_end(data, i)
        if _keep(marker, data[i + LENGTH_BYTES : end]):
            out.append(bytes((MARK, marker)) + data[i:end])
        i = end
        if marker == SOS:
            j = _scan_end(data, i)
            out.append(data[i:j])
            i = j
