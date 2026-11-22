from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

import display

FRONTEND_DISPLAY = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "display.ts"


def test_display_size():
    assert (display.WIDTH, display.HEIGHT, display.LEVELS, display.BYTES) == (256, 64, 16, 8192)


def test_unpack_order():
    assert display.unpack_gray4(bytes([0xAB])) == bytes([0xA, 0xB])
    assert display.unpack_gray4(bytes([0xAB]), high_nibble_first=False) == bytes([0xB, 0xA])


def _decode_png(png: bytes) -> tuple[int, int, bytes]:
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    pos, chunks = 8, {}
    while pos < len(png):
        (length,) = struct.unpack(">I", png[pos : pos + 4])
        tag = png[pos + 4 : pos + 8]
        chunks.setdefault(tag, b"")
        chunks[tag] += png[pos + 8 : pos + 8 + length]
        pos += 12 + length
    width, height = struct.unpack(">II", chunks[b"IHDR"][:8])
    rows = zlib.decompress(chunks[b"IDAT"])
    pixels = b"".join(rows[y * (width + 1) + 1 : (y + 1) * (width + 1)] for y in range(height))
    return width, height, pixels


def test_png_preview_scales_levels():
    data = bytes([0x0F] * display.BYTES)
    width, height, pixels = _decode_png(display.to_png(data))
    assert (width, height) == (256, 64)
    assert pixels[:4] == bytes([0, 255, 0, 255])


def test_png_rejects_wrong_sizes():
    with pytest.raises(ValueError):
        display.to_png(bytes(10))
    with pytest.raises(ValueError):
        display.to_png(bytes(10), "jpeg")


def test_frontend_constants_match():
    source = FRONTEND_DISPLAY.read_text()

    def constant(name: str) -> str:
        match = re.search(rf"export const {name} = ([^;]+);", source)
        assert match, f"{name} missing from display.ts"
        return match.group(1).strip()

    assert int(constant("DISPLAY_WIDTH")) == display.WIDTH
    assert int(constant("DISPLAY_HEIGHT")) == display.HEIGHT
    assert int(constant("DISPLAY_BITS_PER_PIXEL")) == display.BITS_PER_PIXEL
    assert int(constant("DISPLAY_LEVELS")) == display.LEVELS
    assert constant("HIGH_NIBBLE_FIRST") == str(display.HIGH_NIBBLE_FIRST).lower()


@pytest.mark.skipif(shutil.which("node") is None, reason="node isn't installed")
def test_frontend_packing_matches_backend_unpacking():
    script = (
        f"import {{ packGray4 }} from {json.dumps(FRONTEND_DISPLAY.as_uri())};"
        "const gray = new Uint8Array(256 * 64).map((_, i) => (i * 37) % 256);"
        "process.stdout.write(Buffer.from(packGray4(gray)).toString('hex'));"
    )
    result = subprocess.run(
        ["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60
    )
    if result.returncode != 0 and "Unknown file extension" in result.stderr:
        pytest.skip("this node can't load TypeScript directly")
    assert result.returncode == 0, result.stderr
    packed = bytes.fromhex(result.stdout)
    assert len(packed) == display.BYTES
    expected = bytes(round(((i * 37) % 256) / 17) for i in range(256 * 64))
    assert display.unpack_gray4(packed) == expected
