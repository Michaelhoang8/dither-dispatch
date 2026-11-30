"""Bounded GIF container inspection. Pixel decoding is delegated to Pillow/FFmpeg."""

import hashlib
import struct

MAX_BYTES = 16 * 1024 * 1024
MAX_FRAMES = 240


def inspect_gif(raw):
    if not isinstance(raw, bytes) or not 14 <= len(raw) <= MAX_BYTES:
        raise ValueError("GIF byte budget exceeded or header missing")
    position = 0

    def take(count):
        nonlocal position
        if position + count > len(raw):
            raise ValueError("Truncated GIF block")
        part = raw[position : position + count]
        position += count
        return part

    def subblocks():
        parts = []
        while True:
            count = take(1)[0]
            if not count:
                return b"".join(parts)
            parts.append(take(count))

    def palette(count):
        data = take(count * 3)
        return [list(data[i : i + 3]) for i in range(0, len(data), 3)]

    if take(6) not in (b"GIF87a", b"GIF89a"):
        raise ValueError("Unsupported GIF signature")
    width, height, packed, background, aspect = struct.unpack("<HHBBB", take(7))
    if not 1 <= width <= 512 or not 1 <= height <= 512:
        raise ValueError("GIF dimensions exceed the bounded inspection contract")
    global_palette = palette(2 << (packed & 7)) if packed & 128 else None
    if global_palette and background >= len(global_palette):
        raise ValueError("Background index outside global color table")
    frames, control, loop = [], None, None
    while True:
        offset = position
        marker = take(1)[0]
        if marker == 0x3B:
            if position != len(raw) or not frames or control is not None:
                raise ValueError(
                    "Invalid trailer, trailing bytes or unattached control"
                )
            break
        if marker == 0x21:
            kind = take(1)[0]
            if kind == 0xF9:
                if control is not None or take(1) != b"\x04":
                    raise ValueError("Invalid or duplicate graphics control")
                flags, delay, transparent = struct.unpack("<BHB", take(4))
                if take(1) != b"\x00" or flags & 0xE0 or ((flags >> 2) & 7) > 3:
                    raise ValueError("Invalid graphics control fields")
                control = {
                    "delay_cs": delay,
                    "disposal": (flags >> 2) & 7,
                    "transparent_index": transparent if flags & 1 else None,
                    "user_input": bool(flags & 2),
                    "control_offset": offset,
                }
            elif kind == 0xFF:
                identifier = take(take(1)[0])
                data = subblocks()
                if identifier == b"NETSCAPE2.0":
                    if loop is not None or len(data) != 3 or data[0] != 1:
                        raise ValueError("Invalid or repeated loop extension")
                    loop = int.from_bytes(data[1:], "little")
            elif kind == 0xFE:
                subblocks()
            else:
                raise ValueError("Unsupported extension in bounded animation contract")
        elif marker == 0x2C:
            left, top, w, h, flags = struct.unpack("<HHHHB", take(9))
            if not w or not h or left + w > width or top + h > height or flags & 0x18:
                raise ValueError("Image rectangle outside canvas or reserved flags set")
            colors = palette(2 << (flags & 7)) if flags & 128 else global_palette
            if colors is None:
                raise ValueError("Frame has no color table")
            gce = control or {
                "delay_cs": 0,
                "disposal": 0,
                "transparent_index": None,
                "user_input": False,
                "control_offset": None,
            }
            if gce["transparent_index"] is not None and gce["transparent_index"] >= len(
                colors
            ):
                raise ValueError("Transparent index outside color table")
            code_size = take(1)[0]
            if not 2 <= code_size <= 8:
                raise ValueError("Invalid GIF LZW minimum code size")
            compressed = subblocks()
            if not compressed:
                raise ValueError("Empty GIF image data")
            frames.append(
                {
                    **gce,
                    "index": len(frames),
                    "offset": offset,
                    "rectangle": [left, top, w, h],
                    "local_palette": bool(flags & 128),
                    "interlaced": bool(flags & 64),
                    "palette": colors,
                    "compressed_bytes": len(compressed),
                    "minimum_code_size": code_size,
                }
            )
            if len(frames) > MAX_FRAMES:
                raise ValueError("GIF frame budget exceeded")
            control = None
        else:
            raise ValueError("Unknown GIF block marker")
    return {
        "width": width,
        "height": height,
        "background_index": background,
        "pixel_aspect_byte": aspect,
        "global_palette": global_palette,
        "loop": loop,
        "frames": frames,
        "duration_cs": sum(f["delay_cs"] for f in frames),
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
