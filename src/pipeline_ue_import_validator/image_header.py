"""Read bounded PNG/TGA headers without decoding pixel data."""

import struct
import zlib
from pathlib import Path

_HEADER_LENGTHS = {".png": 33, ".tga": 18}
_PNG_DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}


def read_image_size(path: Path) -> tuple[int, int] | None:
    """Return header dimensions, or None for unsupported, unreadable or invalid headers.

    Read at most 33 PNG bytes or 18 TGA bytes, chosen by case-insensitive suffix.
    A file truncated after its header still yields a size; pixels are not inspected.
    """
    suffix = path.suffix.lower()
    length = _HEADER_LENGTHS.get(suffix)
    if length is None:
        return None
    try:
        with path.open("rb", buffering=0) as stream:
            header = stream.read(length)
    except (OSError, ValueError):  # ValueError: the path cannot be encoded for the system
        return None
    if len(header) != length:
        return None
    if suffix == ".png":
        if header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
            return None
        width, height = struct.unpack(">II", header[16:24])
        if not (1 <= width <= 2**31 - 1 and 1 <= height <= 2**31 - 1):
            return None
        depth, color, compression, filtering, interlace = header[24:29]
        if depth not in _PNG_DEPTHS.get(color, ()) or compression or filtering or interlace > 1:
            return None
        if zlib.crc32(header[12:29]) != struct.unpack(">I", header[29:33])[0]:
            return None
    else:
        color_map, image_type = header[1:3]
        if color_map not in (0, 1) or image_type not in (1, 2, 3, 9, 10, 11):
            return None
        if image_type in (1, 9) and color_map != 1:
            return None
        width, height = struct.unpack("<HH", header[12:16])
        if width < 1 or height < 1 or header[16] not in (8, 15, 16, 24, 32):
            return None
    return width, height
