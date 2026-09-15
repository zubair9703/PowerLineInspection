"""Per-frame camera position read from the DJI `djmd` timed-metadata track in an MP4.

DJI writes one metadata sample per video frame. The samples are protobuf without a public
schema, but the GPS submessage is unambiguous: field 6 carries latitude and longitude as
radian doubles and altitude as millimetres. The atoms are walked directly here, so neither
ffprobe nor exiftool is required.

References:
- ISO/IEC 14496-12, ISO base media file format -- the moov/trak/mdia/minf/stbl atom tree,
  the stsz/stsc/stco/co64 sample tables and the 64-bit `size == 1` header form walked below.
- Apple, QuickTime File Format Specification, "Movie Atoms" -- the freely readable
  description of those same sample tables:
  https://developer.apple.com/library/archive/documentation/QuickTime/QTFF/QTFFChap2/qtff2.html
- Registered box and handler types, including the `meta` handler this track carries:
  https://mp4ra.org/
- Protocol Buffers encoding -- the varints and wire types read in `_varint` and `_fields`:
  https://protobuf.dev/programming-guides/encoding/
- The DJI `djmd` payload itself has no published schema. Field 6.4/6.5/6.6 is read off this
  firmware's own files, which is why `_sample_fix` range-checks what it decodes.
"""

import math
import struct
from pathlib import Path


def _atoms(f, off, end):
    while off < end:
        f.seek(off)
        hdr = f.read(8)
        if len(hdr) < 8:
            return
        size, typ = struct.unpack(">I4s", hdr)
        typ, body = typ.decode("latin1"), off + 8
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]
            body = off + 16
        if size == 0:
            size = end - off
        yield typ, body, off + size
        off += size


def _find(f, path, off, end):
    for typ, body, stop in _atoms(f, off, end):
        if typ != path[0]:
            continue
        if len(path) == 1:
            return body, stop
        hit = _find(f, path[1:], body + 4 if typ == "meta" else body, stop)
        if hit:
            return hit
    return None


def _meta_samples(path):
    """Raw bytes of every sample in the MP4's timed-metadata track, in frame order."""
    size = Path(path).stat().st_size
    with open(path, "rb") as f:
        moov = _find(f, ["moov"], 0, size)
        if not moov:
            return
        for b, e in [(bb, ee) for t, bb, ee in _atoms(f, *moov) if t == "trak"]:
            hdlr = _find(f, ["mdia", "hdlr"], b, e)
            f.seek(hdlr[0])
            if f.read(12)[8:12] != b"meta":
                continue
            stbl = _find(f, ["mdia", "minf", "stbl"], b, e)
            tabs = {t: (bb, ee) for t, bb, ee in _atoms(f, *stbl)}
            f.seek(tabs["stsz"][0]); f.read(4)
            fixed, count = struct.unpack(">II", f.read(8))
            sizes = ([fixed] * count if fixed
                     else list(struct.unpack(f">{count}I", f.read(4 * count))))
            key = "stco" if "stco" in tabs else "co64"
            f.seek(tabs[key][0]); f.read(4)
            n_chunks = struct.unpack(">I", f.read(4))[0]
            wide = key == "co64"
            offsets = list(struct.unpack(f">{n_chunks}{'Q' if wide else 'I'}",
                                         f.read((8 if wide else 4) * n_chunks)))
            f.seek(tabs["stsc"][0]); f.read(4)
            stsc = [struct.unpack(">III", f.read(12))
                    for _ in range(struct.unpack(">I", f.read(4))[0])]
            plan, si = [], 0
            for i, (first_chunk, per_chunk, _) in enumerate(stsc):
                last = stsc[i + 1][0] - 1 if i + 1 < len(stsc) else n_chunks
                for chunk in range(first_chunk, last + 1):
                    o = offsets[chunk - 1]
                    for _ in range(per_chunk):
                        if si >= count:
                            break
                        plan.append((o, sizes[si]))
                        o += sizes[si]
                        si += 1
            for o, n in plan:
                f.seek(o)
                yield f.read(n)
            return


def _varint(buf, i):
    val = shift = 0
    while True:
        byte = buf[i]
        i += 1
        val |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            return val, i


def _fields(buf):
    """Yield (field_number, wire_type, payload) for one protobuf message."""
    i = 0
    while i < len(buf):
        key, i = _varint(buf, i)
        fn, wt = key >> 3, key & 7
        if wt == 0:
            val, i = _varint(buf, i)
            yield fn, wt, val
        elif wt == 1:
            yield fn, wt, buf[i:i + 8]; i += 8
        elif wt == 2:
            n, i = _varint(buf, i)
            yield fn, wt, buf[i:i + n]; i += n
        elif wt == 5:
            yield fn, wt, buf[i:i + 4]; i += 4
        else:
            return


def _sample_fix(sample):
    """(lat_deg, lon_deg, alt_m) from one telemetry sample, or None.

    The radians-and-millimetres reading below is an assumption about this firmware,
    not something the file states. A sample whose decoded coordinate cannot be one
    is rejected rather than passed on: were another firmware to write plain degrees,
    `math.degrees` would turn a valid 20.8 into 1192, and an unchecked value like
    that travels all the way to the HUD looking perfectly ordinary.
    """
    for fn, wt, payload in _fields(sample):
        if fn != 6 or wt != 2:  # 6 = GPS submessage
            continue
        lat = lon = alt = None
        for sub_fn, sub_wt, sub in _fields(payload):
            if sub_wt == 1 and sub_fn in (4, 5):
                value = math.degrees(struct.unpack("<d", sub)[0])
                lat, lon = (value, lon) if sub_fn == 4 else (lat, value)
            elif sub_wt == 0 and sub_fn == 6:
                alt = sub / 1000.0
        if lat is not None and lon is not None:
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                return None                       # not a coordinate under this reading
            return lat, lon, alt
    return None


def load_camera_track(video_path):
    """Per-frame [(lat, lon, alt_m)], index = frame number. Empty if no telemetry."""
    track, n_samples, rejected = [], 0, 0
    try:
        for sample in _meta_samples(video_path):
            n_samples += 1
            fix = _sample_fix(sample)
            rejected += fix is None
            track.append(fix)
    except Exception as exc:                      # unknown layout -> fall back
        print("telemetry parse failed:", exc)
        return []

    # Samples were found but none decoded to a coordinate: the track is there and the
    # GPS submessage is laid out differently. Say so loudly -- returning an empty track
    # would report this as "no telemetry", which is a different and misleading problem.
    if n_samples and rejected == n_samples:
        raise ValueError(
            f"{Path(video_path).name}: {n_samples} telemetry samples found, not one of them "
            "holding a usable coordinate. Field 6.4/6.5 is not radian latitude/longitude in "
            "this firmware -- re-identify the fields before trusting anything it reports."
        )
    if rejected:
        print(f"  {rejected} of {n_samples} samples rejected as out-of-range coordinates")

    while track and track[-1] is None:
        track.pop()
    return track
