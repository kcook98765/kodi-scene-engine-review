# SPDX-License-Identifier: GPL-2.0-or-later
"""Encode the disposable Xvfb harness's 24-bit XWD capture as RGB PNG."""
import struct
import sys
import zlib
from pathlib import Path


def chunk(name, data):
    return struct.pack('>i', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))


def png(width, height, rows):
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    image = zlib.compress(b''.join(b'\0' + row for row in rows), 7)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', image) + chunk(b'IEND', b'')


def convert(source, target):
    content = Path(source).read_bytes()
    h = struct.unpack_from('>25I', content)
    start, version, fmt, depth, width, height = h[:6]
    endian, bpp, stride, reds, greens, blues, lut = h[7], h[11], h[12], h[14], h[15], h[16], h[19]
    if (version, fmt, depth, endian, bpp, reds, greens, blues) != (7, 2, 24, 0, 32, 0xff0000, 0xff00, 0xff):
        raise ValueError(f'unexpected capture format {h}')
    offset = start + 12 * lut
    rows = []
    for y in range(height):
        pixel = content[offset + y * stride:offset + y * stride + width * 4]
        row = bytearray(width * 3)
        row[0::3], row[1::3], row[2::3] = pixel[2::4], pixel[1::4], pixel[0::4]
        rows.append(bytes(row))
    Path(target).write_bytes(png(width, height, rows))


if __name__ == '__main__':
    convert(*sys.argv[1:])
