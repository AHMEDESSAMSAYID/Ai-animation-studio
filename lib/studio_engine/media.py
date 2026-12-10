"""Deterministic media inspection.

Images: format by magic bytes, dimensions, integrity (PNG chunk CRCs + IEND,
JPEG SOI/EOI, WebP RIFF size), colour-space hints, alpha. A stdlib PNG decoder
(8-bit, non-interlaced) provides pixels for measurement and swatches; Pillow is
used instead when installed. Video/audio: ffprobe when available.
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import struct
import subprocess
import zlib

from .util import StudioError, sha256_file

PNG_SIG = b"\x89PNG\r\n\x1a\n"


def inspect_image(path: str | os.PathLike) -> dict:
    p = pathlib.Path(path)
    if not p.exists():
        raise StudioError("FILE_MISSING", f"File does not exist: {p}")
    data = p.read_bytes()
    info = {"path": str(p), "bytes": len(data), "sha256": sha256_file(p), "format": None, "width": None,
            "height": None, "alpha": None, "color_space": "unspecified", "integrity": "unknown", "problems": []}
    if data.startswith(PNG_SIG):
        _png(data, info)
    elif data[:3] == b"\xff\xd8\xff":
        _jpeg(data, info)
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        _webp(data, info)
    else:
        info["integrity"] = "fail"
        info["problems"].append("unrecognised or unsupported image format")
    if info["width"] and info["height"]:
        info["long_edge"] = max(info["width"], info["height"])
    return info


def _png(data: bytes, info: dict) -> None:
    info["format"] = "png"
    pos, seen_iend, ok = 8, False, True
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        crc_bytes = data[pos + 8 + length:pos + 12 + length]
        if len(body) != length or len(crc_bytes) != 4:
            ok = False
            info["problems"].append(f"truncated chunk {ctype!r}")
            break
        if zlib.crc32(ctype + body) & 0xFFFFFFFF != struct.unpack(">I", crc_bytes)[0]:
            ok = False
            info["problems"].append(f"CRC mismatch in chunk {ctype.decode('latin1')}")
        if ctype == b"IHDR":
            w, h, depth, ctype_px, _, _, interlace = struct.unpack(">IIBBBBB", body)
            info.update(width=w, height=h, bit_depth=depth, png_color_type=ctype_px, interlaced=bool(interlace),
                        alpha=ctype_px in (4, 6))
        elif ctype == b"tRNS":
            info["alpha"] = True
        elif ctype == b"sRGB":
            info["color_space"] = "sRGB"
        elif ctype == b"iCCP":
            name = body.split(b"\0", 1)[0].decode("latin1")
            info["color_space"] = f"icc:{name}"
        elif ctype == b"gAMA" and info["color_space"] == "unspecified":
            info["color_space"] = "gamma-tagged"
        elif ctype == b"IEND":
            seen_iend = True
            break
        pos += 12 + length
    if not seen_iend:
        ok = False
        info["problems"].append("missing IEND (file truncated)")
    info["integrity"] = "pass" if ok else "fail"


def _jpeg(data: bytes, info: dict) -> None:
    info["format"] = "jpeg"
    info["alpha"] = False
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        seg = struct.unpack(">H", data[pos + 2:pos + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            h, w = struct.unpack(">HH", data[pos + 5:pos + 9])
            info.update(width=w, height=h)
        if marker == 0xE2 and data[pos + 4:pos + 15] == b"ICC_PROFILE":
            info["color_space"] = "icc"
        if marker == 0xDA:
            break
        pos += 2 + seg
    eoi = data.rstrip(b"\x00").endswith(b"\xff\xd9")
    if not eoi:
        info["problems"].append("missing JPEG EOI (file truncated)")
    if not info["width"]:
        info["problems"].append("no SOF segment")
    info["integrity"] = "pass" if eoi and info["width"] else "fail"


def _webp(data: bytes, info: dict) -> None:
    info["format"] = "webp"
    riff = struct.unpack("<I", data[4:8])[0]
    ok = riff + 8 == len(data)
    if not ok:
        info["problems"].append("RIFF size mismatch (file truncated)")
    chunk = data[12:16]
    if chunk == b"VP8X":
        info["alpha"] = bool(data[20] & 0x10)
        info["width"] = 1 + int.from_bytes(data[24:27], "little")
        info["height"] = 1 + int.from_bytes(data[27:30], "little")
        if data[20] & 0x20:
            info["color_space"] = "icc"
    elif chunk == b"VP8 ":
        info["alpha"] = False
        info["width"], info["height"] = (x & 0x3FFF for x in struct.unpack("<HH", data[26:30]))
    elif chunk == b"VP8L":
        b = int.from_bytes(data[21:25], "little")
        info["width"], info["height"] = (b & 0x3FFF) + 1, ((b >> 14) & 0x3FFF) + 1
        info["alpha"] = bool((b >> 28) & 1)
    info["integrity"] = "pass" if ok and info["width"] else "fail"


# ---------------- pixel access ----------------
def load_rgba(path: str | os.PathLike) -> tuple[int, int, list[tuple[int, int, int, int]]]:
    """Return (w, h, pixels RGBA). Uses Pillow if available, else stdlib PNG decoding."""
    try:
        from PIL import Image  # type: ignore
        with Image.open(path) as im:
            im = im.convert("RGBA")
            data = im.get_flattened_data() if hasattr(im, "get_flattened_data") else im.getdata()
            return im.width, im.height, [tuple(p) for p in data]
    except ImportError:
        pass
    data = pathlib.Path(path).read_bytes()
    if not data.startswith(PNG_SIG):
        raise StudioError("UNSUPPORTED", "Pixel measurement without Pillow supports PNG only.")
    pos, idat, plte, trns, hdr = 8, b"", None, None, None
    while pos < len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        if ctype == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", body)
        elif ctype == b"PLTE":
            plte = body
        elif ctype == b"tRNS":
            trns = body
        elif ctype == b"IDAT":
            idat += body
        elif ctype == b"IEND":
            break
        pos += 12 + length
    w, h, depth, ct, _, _, interlace = hdr
    if depth != 8 or interlace:
        raise StudioError("UNSUPPORTED", "Stdlib PNG decoding supports 8-bit non-interlaced images; install Pillow.")
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ct]
    raw = zlib.decompress(idat)
    stride = w * ch
    out = bytearray()
    prev = bytearray(stride)
    i = 0
    for _ in range(h):
        f = raw[i]; i += 1
        line = bytearray(raw[i:i + stride]); i += stride
        for x in range(stride):
            a = line[x - ch] if x >= ch else 0
            b = prev[x]
            c = prev[x - ch] if x >= ch else 0
            if f == 1: line[x] = (line[x] + a) & 255
            elif f == 2: line[x] = (line[x] + b) & 255
            elif f == 3: line[x] = (line[x] + ((a + b) >> 1)) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[x] = (line[x] + pr) & 255
        out += line
        prev = line
    px = []
    for k in range(0, len(out), ch):
        if ct == 6: px.append(tuple(out[k:k + 4]))
        elif ct == 2:
            r, g, b_ = out[k:k + 3]
            px.append((r, g, b_, 0 if trns and len(trns) >= 6 and (r, g, b_) == struct.unpack(">HHH", trns)[:3] else 255))
        elif ct == 0: px.append((out[k],) * 3 + (255,))
        elif ct == 4: px.append((out[k],) * 3 + (out[k + 1],))
        elif ct == 3:
            j = out[k]
            r, g, b_ = plte[3 * j:3 * j + 3]
            px.append((r, g, b_, trns[j] if trns and j < len(trns) else 255))
    return w, h, px


def foreground_bbox(path, bg_tolerance: int = 12) -> dict:
    """Bounding box of the subject: alpha>16, or pixels differing from the corner colour."""
    w, h, px = load_rgba(path)
    has_alpha = any(p[3] < 250 for p in px[:: max(1, len(px) // 5000)])
    corner = px[0]
    def fg(p):
        if has_alpha:
            return p[3] > 16
        return max(abs(p[i] - corner[i]) for i in range(3)) > bg_tolerance
    xs, ys = [], []
    for y in range(h):
        row = px[y * w:(y + 1) * w]
        for x, p in enumerate(row):
            if fg(p):
                xs.append(x); ys.append(y)
    if not xs:
        raise StudioError("EMPTY_IMAGE", "No foreground subject detected.")
    top, bottom, left, right = min(ys), max(ys), min(xs), max(xs)
    return {"image_width": w, "image_height": h, "top": top, "bottom": bottom, "left": left, "right": right,
            "height_px": bottom - top + 1, "width_px": right - left + 1, "method": "alpha" if has_alpha else "background-difference",
            "touches_edge": top == 0 or left == 0 or bottom == h - 1 or right == w - 1}


def dominant_colors(path, n: int = 6) -> list[dict]:
    """Estimated representative sRGB swatches from opaque pixels (quantised histogram)."""
    w, h, px = load_rgba(path)
    has_alpha = any(p[3] < 250 for p in px[:: max(1, len(px) // 5000)])
    corner = px[0]
    buckets: dict[tuple, list] = {}
    step = max(1, len(px) // 200000)
    for p in px[::step]:
        if has_alpha and p[3] < 200:
            continue
        if not has_alpha and max(abs(p[i] - corner[i]) for i in range(3)) <= 12:
            continue
        key = (p[0] >> 4, p[1] >> 4, p[2] >> 4)
        b = buckets.setdefault(key, [0, 0, 0, 0])
        b[0] += p[0]; b[1] += p[1]; b[2] += p[2]; b[3] += 1
    total = sum(b[3] for b in buckets.values()) or 1
    top = sorted(buckets.values(), key=lambda b: -b[3])[:n]
    return [{"hex": "#%02X%02X%02X" % (b[0] // b[3], b[1] // b[3], b[2] // b[3]), "share": round(b[3] / total, 4),
             "note": "estimate sampled from lit reference image, not an intrinsic material colour"} for b in top]


# ---------------- video / audio ----------------
def tools() -> dict:
    out = {}
    for t in ("ffmpeg", "ffprobe"):
        path = shutil.which(t)
        ver = None
        if path:
            try:
                ver = subprocess.run([path, "-version"], capture_output=True, text=True, timeout=20).stdout.splitlines()[0]
            except (OSError, subprocess.SubprocessError, IndexError):
                ver = "unknown"
        out[t] = {"available": bool(path), "path": path, "version": ver}
    return out


def probe(path: str | os.PathLike) -> dict:
    p = pathlib.Path(path)
    if not p.exists():
        raise StudioError("FILE_MISSING", f"File does not exist: {p}")
    exe = shutil.which("ffprobe")
    if not exe:
        raise StudioError("TOOL_MISSING", "ffprobe is not installed; technical media validation is unavailable.")
    r = subprocess.run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(p)],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        return {"path": str(p), "integrity": "fail", "problems": [r.stderr.strip()[:500]]}
    d = json.loads(r.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), None)
    def fps(s):
        try:
            n, dn = s.split("/")
            return round(int(n) / int(dn), 3) if int(dn) else None
        except (ValueError, AttributeError):
            return None
    out = {"path": str(p), "sha256": sha256_file(p), "integrity": "pass", "problems": [],
           "duration": float(d.get("format", {}).get("duration", 0) or 0), "format": d.get("format", {}).get("format_name")}
    if v:
        out["video"] = {"codec": v.get("codec_name"), "width": v.get("width"), "height": v.get("height"),
                        "fps": fps(v.get("avg_frame_rate") or v.get("r_frame_rate"))}
    if a:
        out["audio"] = {"codec": a.get("codec_name"), "sample_rate": int(a.get("sample_rate", 0) or 0),
                        "channels": a.get("channels")}
    return out


def loudness(path) -> dict | None:
    exe = shutil.which("ffmpeg")
    if not exe:
        return None
    r = subprocess.run([exe, "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=600)
    txt = r.stderr
    import re
    i = re.findall(r"I:\s+(-?[\d.]+) LUFS", txt)
    pk = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", txt)
    if not i:
        return None
    return {"integrated_lufs": float(i[-1]), "true_peak_dbtp": float(pk[-1]) if pk else None}


def write_png(path, width: int, height: int, pixel) -> None:
    """Write an 8-bit RGBA PNG (sRGB tagged). `pixel(x, y)` -> (r, g, b, a). Used by mocks and tests."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw += bytes(pixel(x, y))
    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xFFFFFFFF)
    data = PNG_SIG + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) + \
        chunk(b"sRGB", b"\x00") + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")
    pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(path).write_bytes(data)
