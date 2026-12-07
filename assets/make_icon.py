# -*- coding: utf-8 -*-
"""
إنشاء ملف icon.ico متعدد المقاسات من assets/source-icon.png
باستخدام مكتبة بايثون القياسية فقط (zlib/struct) - بدون Pillow.

الأيقونة المصدر (مؤقتة): "Clipboard - icon.png" من ويكيميديا كومنز (CC0).
الرابط: https://commons.wikimedia.org/wiki/File:Clipboard_-_icon.png
"""
import struct
import zlib
from pathlib import Path

BASE = Path(__file__).resolve().parent
SRC = BASE / "source-icon.png"
ICO_PATH = BASE / "icon.ico"
LOGO_PATH = BASE / "logo.png"

CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def decode_png(data):
    """يفك PNG بعمق 8 بت غير متداخل (أنواع الألوان 0,2,3,4,6) إلى RGBA."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    pos = 8
    width = height = bit_depth = color_type = interlace = None
    palette = []
    trns = b""
    idat = bytearray()
    while pos < len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _c, _f, interlace = struct.unpack(
                ">IIBBBBB", chunk)
        elif ctype == b"PLTE":
            palette = [tuple(chunk[i:i + 3]) for i in range(0, len(chunk), 3)]
        elif ctype == b"tRNS":
            trns = chunk
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
        pos += 8 + length + 4

    if bit_depth != 8:
        raise ValueError(f"unsupported bit depth {bit_depth}")
    if interlace != 0:
        raise ValueError("interlaced PNG not supported")
    channels = CHANNELS[color_type]
    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    rows = []
    prev = bytearray(stride)
    p = 0
    for _y in range(height):
        ftype = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if ftype == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                a = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                a = line[i - channels] if i >= channels else 0
                b = prev[i]
                c = prev[i - channels] if i >= channels else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        elif ftype != 0:
            raise ValueError(f"bad filter {ftype}")
        rows.append(bytes(line))
        prev = line

    # التحويل إلى RGBA
    rgba = []
    for line in rows:
        out = bytearray(width * 4)
        for x in range(width):
            src = x * channels
            dst = x * 4
            if color_type == 6:
                out[dst:dst + 4] = line[src:src + 4]
            elif color_type == 2:
                out[dst:dst + 3] = line[src:src + 3]
                out[dst + 3] = 255
            elif color_type == 0:
                g = line[src]
                out[dst] = out[dst + 1] = out[dst + 2] = g
                out[dst + 3] = 255
            elif color_type == 4:
                g, a = line[src], line[src + 1]
                out[dst] = out[dst + 1] = out[dst + 2] = g
                out[dst + 3] = a
            elif color_type == 3:
                idx = line[src]
                r, g, b = palette[idx]
                out[dst], out[dst + 1], out[dst + 2] = r, g, b
                out[dst + 3] = trns[idx] if idx < len(trns) else 255
        rgba.append(bytes(out))
    return width, height, rgba


def resize_nearest(rgba, src_w, src_h, dst):
    out = []
    for y in range(dst):
        sy = min(src_h - 1, int((y + 0.5) * src_h / dst))
        row = rgba[sy]
        new_row = bytearray(dst * 4)
        for x in range(dst):
            sx = min(src_w - 1, int((x + 0.5) * src_w / dst))
            new_row[x * 4:x * 4 + 4] = row[sx * 4:sx * 4 + 4]
        out.append(bytes(new_row))
    return out


def ico_image(rgba, size):
    """صورة BMP واحدة داخل ملف ICO: ترويسة + XOR (BGRA) + قناع AND."""
    xor = bytearray()
    for y in range(size - 1, -1, -1):  # من الأسفل للأعلى
        row = rgba[y]
        for x in range(size):
            r, g, b, a = row[x * 4:x * 4 + 4]
            xor += bytes((b, g, r, a))
    and_row_bytes = ((size + 31) // 32) * 4
    and_mask = bytearray()
    for y in range(size - 1, -1, -1):
        row = bytearray(and_row_bytes)
        for x in range(size):
            if rgba[y][x * 4 + 3] < 128:
                row[x // 8] |= 0x80 >> (x % 8)
        and_mask += row
    pixels = bytes(xor) + bytes(and_mask)
    header = struct.pack(
        "<IIIHHIIIIII", 40, size, size * 2, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    return header + pixels


def write_ico(path, images):
    # images: قائمة (الحجم, بيانات الصورة)
    count = len(images)
    offset = 6 + 16 * count
    entries = bytearray()
    blobs = []
    for size, blob in images:
        entries += struct.pack(
            "<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset)
        blobs.append(blob)
        offset += len(blob)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<HHH", 0, 1, count))
        fh.write(entries)
        for blob in blobs:
            fh.write(blob)


def write_png(path, rgba, size):
    def chunk(ctype, payload):
        return (struct.pack(">I", len(payload)) + ctype + payload
                + struct.pack(">I", zlib.crc32(ctype + payload) & 0xFFFFFFFF))

    raw = bytearray()
    for row in rgba:
        raw.append(0)
        raw.extend(row)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    path.write_bytes(png)


def main():
    width, height, rgba = decode_png(SRC.read_bytes())
    print(f"source: {width}x{height}")
    images = []
    logo_rows = None
    for size in (16, 24, 32, 48, 64, 128, 256):
        resized = resize_nearest(rgba, width, height, size)
        images.append((size, ico_image(resized, size)))
        if size == 32:
            logo_rows = resized
    write_ico(ICO_PATH, images)
    write_png(LOGO_PATH, logo_rows, 32)
    print(f"wrote {ICO_PATH} ({ICO_PATH.stat().st_size} bytes)")
    print(f"wrote {LOGO_PATH} ({LOGO_PATH.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
