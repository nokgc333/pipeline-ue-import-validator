import io
import random
import struct
import zlib
from pathlib import Path

import pytest

from pipeline_ue_import_validator.image_header import read_image_size


def png(
    width: int = 32, height: int = 16, style: tuple[int, int, int, int, int] = (8, 2, 0, 0, 0)
) -> bytes:
    chunk = b"IHDR" + struct.pack(">IIBBBBB", width, height, *style)
    return (
        b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + chunk + struct.pack(">I", zlib.crc32(chunk))
    )


def tga(image_type: int = 2, color_map: int = 0, depth: int = 24) -> bytes:
    return struct.pack("<BBB5sHHHHBB", 0, color_map, image_type, bytes(5), 0, 0, 32, 16, depth, 0)


@pytest.mark.parametrize(
    ("suffix", "header", "expected"),
    [
        (".png", png(), (32, 16)),
        (".PNG", png(1, 2**31 - 1), (1, 2**31 - 1)),
        (".TGA", tga(), (32, 16)),
    ]
    + [
        (".tga", tga(kind, int(kind in (1, 9)), depth), (32, 16))
        for kind in (1, 2, 3, 9, 10, 11)
        for depth in (8, 15, 16, 24, 32)
    ]
    + [
        (".tga", tga(2, 1), (32, 16)),
        (".tga", struct.pack("<12sHHBB", bytes([0, 0, 2]) + bytes(9), 65535, 1, 8, 0), (65535, 1)),
    ],
)
def test_valid(tmp_path: Path, suffix: str, header: bytes, expected: tuple[int, int]) -> None:
    path = tmp_path / ("image" + suffix)
    for tail in (b"", b"trailing garbage"):
        path.write_bytes(header + tail)
        assert read_image_size(path) == expected


def test_png_depth_and_color_combinations(tmp_path: Path) -> None:
    allowed = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
    path = tmp_path / "image.png"
    for color in range(8):
        for depth in range(18):
            path.write_bytes(png(style=(depth, color, 0, 0, 1)))
            expected = (32, 16) if depth in allowed.get(color, ()) else None
            assert read_image_size(path) == expected, (depth, color)


@pytest.mark.parametrize("name", ["a\0.png", "\ud800.png", "a\0.tga"])
def test_unusable_path(tmp_path: Path, name: str) -> None:
    assert read_image_size(tmp_path / name) is None


@pytest.mark.parametrize(("suffix", "header"), [(".png", png()), (".tga", tga())])
def test_every_truncation(tmp_path: Path, suffix: str, header: bytes) -> None:
    path = tmp_path / ("image" + suffix)
    for length in range(len(header)):
        path.write_bytes(header[:length])
        assert read_image_size(path) is None, length


@pytest.mark.parametrize(
    ("suffix", "header"),
    [(".png", png(w, h)) for w, h in ((0, 16), (32, 0), (2**31, 16), (32, 2**31))]
    + [
        (".png", png()[:offset] + bytes([png()[offset] ^ 1]) + png()[offset + 1 :])
        for offset in (0, 8, 12, 29)
    ]
    + [(".png", png(style=s)) for s in ((8, 2, 1, 0, 0), (8, 2, 0, 1, 0), (8, 2, 0, 0, 2))]
    + [
        (".tga", tga()[:offset] + bytes([value]) + tga()[offset + 1 :])
        for offset, value in (
            (1, 2),
            (2, 0),
            (2, 4),
            (2, 8),
            (2, 12),
            (2, 32),
            (12, 0),
            (14, 0),
            (16, 0),
            (16, 7),
        )
    ]
    + [(".tga", tga(kind, 0)) for kind in (1, 9)]
    + [(".tga", png()), (".png", tga()), (".jpg", png())],
)
def test_invalid(tmp_path: Path, suffix: str, header: bytes) -> None:
    path = tmp_path / ("image" + suffix)
    path.write_bytes(header)
    assert read_image_size(path) is None


@pytest.mark.parametrize("suffix", [".png", ".tga"])
def test_io_errors_and_random_bytes(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / ("image" + suffix)
    assert read_image_size(path) is None
    path.mkdir()
    assert read_image_size(path) is None
    path.rmdir()
    rng = random.Random(271828)
    for _ in range(400):
        path.write_bytes(rng.randbytes(rng.randrange(100)))
        result = read_image_size(path)
        assert result is None or all(edge > 0 for edge in result)


@pytest.mark.parametrize(
    ("suffix", "header", "length"), [(".png", png(), 33), (".tga", tga(), 18), (".jpg", b"", 0)]
)
def test_read_bound(
    monkeypatch: pytest.MonkeyPatch, suffix: str, header: bytes, length: int
) -> None:
    reads = []

    class Reader(io.BytesIO):
        def read(self, size: int | None = -1, /) -> bytes:
            reads.append(size)
            return super().read(size)

    def open_header(self: Path, mode: str, buffering: int) -> Reader:
        assert length and mode == "rb" and buffering == 0
        return Reader(header + bytes(1000))

    monkeypatch.setattr(Path, "open", open_header)
    assert read_image_size(Path("image" + suffix)) == ((32, 16) if length else None)
    assert reads == ([length] if length else [])
