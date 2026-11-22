from __future__ import annotations

import struct
import zlib

WIDTH = 256
HEIGHT = 64
BITS_PER_PIXEL = 4
LEVELS = 16
BYTES = WIDTH * HEIGHT * BITS_PER_PIXEL // 8
FORMAT = "gray4"
HIGH_NIBBLE_FIRST = True

DESCRIPTION = {
    "width": WIDTH,
    "height": HEIGHT,
    "bits_per_pixel": BITS_PER_PIXEL,
    "pixel_order": "high_nibble_first" if HIGH_NIBBLE_FIRST else "low_nibble_first",
}

PREVIEWABLE = {"gray4", "gray8"}


def unpack_gray4(data: bytes, high_nibble_first: bool = HIGH_NIBBLE_FIRST) -> bytes:
    out = bytearray(len(data) * 2)
    for i, byte in enumerate(data):
        high, low = byte >> 4, byte & 0x0F
        out[2 * i], out[2 * i + 1] = (high, low) if high_nibble_first else (low, high)
    return bytes(out)


def to_png(data: bytes, fmt: str = FORMAT, width: int = WIDTH, height: int = HEIGHT) -> bytes:
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive")
    if fmt == "gray4":
        if len(data) * 2 != width * height:
            raise ValueError(f"gray4 {width}x{height} needs {width * height // 2} bytes, got {len(data)}")
        pixels = bytes(level * 17 for level in unpack_gray4(data))
    elif fmt == "gray8":
        if len(data) != width * height:
            raise ValueError(f"gray8 {width}x{height} needs {width * height} bytes, got {len(data)}")
        pixels = data
    else:
        raise ValueError(f"no preview for format {fmt!r}")
    return _png_gray8(pixels, width, height)


def _png_gray8(pixels: bytes, width: int, height: int) -> bytes:
    def chunk(tag: bytes, body: bytes) -> bytes:
        return (
            struct.pack(">I", len(body))
            + tag
            + body
            + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
        )

    rows = b"".join(b"\x00" + pixels[y * width : (y + 1) * width] for y in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows, 9))
        + chunk(b"IEND", b"")
    )
