"""Parser for the DJI `djmd` timed-metadata track in an MP4.

DJI writes one protobuf sample per video frame. This module only parses: it walks the MP4
atoms to the track, reads each sample, and returns the values in the units the file holds.
Conversion to the telemetry schema's units and validation live in `telemetry`.

DJI publishes no schema for this payload. The field numbers in `FIELDS` were identified on
ZH20T firmware 07.00.01.05 clips and cross-checked as follows:

- Device model, serial and firmware (1.1.2-4) and the camera fields (5.6-5.10) equal the
  EXIF Model, BodySerialNumber, Software, ExposureTime, ISO, FNumber, FocalLength and
  DigitalZoomRatio of stills taken by the same camera.
- Velocity (7.4-7.6) correlates at r = 0.999 with the velocity derived from consecutive
  GPS positions, as north, east and down in 0.1 m/s.
- GPS altitude minus relative altitude (6.6, 7.10) is constant over a flight and equals
  AbsoluteAltitude minus RelativeAltitude in the XMP of stills from that flight.
- The angles (7.7-7.9, 8.6-8.8) are zigzag-coded tenths of a degree: their parity only
  changes where the sign does. Heading and gimbal yaw are measured clockwise from north.
- Gimbal roll (8.7) was never written in these clips, which under proto3 means zero; the
  stills report a gimbal roll of 0.00 throughout. Its field number is inferred from the
  pitch, roll, yaw order of the aircraft fields.
- The rangefinder ranges (9.12, 9.14, 9.16, 9.18) are quantized at about 94 mm and match
  the slant ranges to the tower and to the ground. Which of them is the aimed target is
  not established, so they are returned as a list and none is singled out.

Fields 1.4, 1.11, 1.12, 6.8, 8.5 and 9.13/15/17/19 are not identified and are not read.

References:
- ISO/IEC 14496-12, ISO base media file format -- the moov/trak/mdia/minf/stbl atom tree,
  the stsd/stsz/stsc/stco/co64 sample tables and the 64-bit `size == 1` header form.
- Apple, QuickTime File Format Specification, "Movie Atoms" -- the freely readable
  description of those same sample tables:
  https://developer.apple.com/library/archive/documentation/QuickTime/QTFF/QTFFChap2/qtff2.html
- Protocol Buffers encoding -- varints, wire types, zigzag (`sint`) coding, and the proto3
  rule that a zero-valued field is left out of the message:
  https://protobuf.dev/programming-guides/encoding/
"""

import math
import struct
from pathlib import Path

# schema field: ((message, field), wire reading, original unit, factor, schema unit)
# Readings: "double" and "float" are IEEE little-endian, "int" is a two's-complement
# varint, "sint" is a zigzag varint. Value in schema units = stored value * factor.
FIELDS = {
    "camera.exposure_time":     ((5, 6), "float", "s", 1, "s"),
    "camera.iso":               ((5, 7), "int", None, 1, None),
    "camera.f_number":          ((5, 8), "int", "f-number x10", 0.1, "f-number"),
    "camera.focal_length":      ((5, 9), "float", "mm", 1, "mm"),
    "camera.digital_zoom":      ((5, 10), "float", "ratio", 1, "ratio"),
    "gps.latitude":             ((6, 4), "double", "rad", 180 / math.pi, "deg"),
    "gps.longitude":            ((6, 5), "double", "rad", 180 / math.pi, "deg"),
    "gps.altitude":             ((6, 6), "int", "mm", 0.001, "m"),
    "flight.velocity_north":    ((7, 4), "int", "0.1 m/s", 0.1, "m/s"),
    "flight.velocity_east":     ((7, 5), "int", "0.1 m/s", 0.1, "m/s"),
    "flight.vertical_speed":    ((7, 6), "int", "0.1 m/s, positive down", -0.1, "m/s"),
    "flight.pitch":             ((7, 7), "sint", "0.1 deg", 0.1, "deg"),
    "flight.roll":              ((7, 8), "sint", "0.1 deg", 0.1, "deg"),
    "flight.heading":           ((7, 9), "sint", "0.1 deg", 0.1, "deg"),
    "flight.relative_altitude": ((7, 10), "sint", "0.1 m", 0.1, "m"),
    "gimbal.pitch":             ((8, 6), "sint", "0.1 deg", 0.1, "deg"),
    "gimbal.roll":              ((8, 7), "sint", "0.1 deg", 0.1, "deg"),
    "gimbal.yaw":               ((8, 8), "sint", "0.1 deg", 0.1, "deg"),
}

RANGEFINDER = 9
RANGEFINDER_RETURNS = (12, 14, 16, 18)      # fields of message 9, each a range in mm

SOURCES = ["djmd"]
REFERENCE = "djmd sample {index}"

# Fields set from the sample directly rather than through the table.
OTHER_FIELDS = {
    "rangefinder.returns": {
        "source": "djmd " + ", ".join(f"{RANGEFINDER}.{field}" for field in RANGEFINDER_RETURNS),
        "original_unit": "mm", "unit": "m"},
}

_HEADER = 1                                 # clip header, in the first sample only
_PER_FRAME = (5, 6, 7, 8, 9)                # each starts with device time (2), frame (3)
_WIRE_TYPE = {"int": 0, "sint": 0, "double": 1, "float": 5}


def source_label(field):
    """Where a field of `FIELDS` is read from, for the provenance report."""
    (message, number), *_ = FIELDS[field]
    return f"djmd {message}.{number}"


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
    """Raw bytes of every sample in the MP4's djmd track, in frame order."""
    size = Path(path).stat().st_size
    with open(path, "rb") as f:
        moov = _find(f, ["moov"], 0, size)
        if not moov:
            raise ValueError(f"{Path(path).name}: no moov atom, so this is not an MP4/MOV "
                             "file or it is truncated")
        for b, e in [(bb, ee) for t, bb, ee in _atoms(f, *moov) if t == "trak"]:
            stbl = _find(f, ["mdia", "minf", "stbl"], b, e)
            if not stbl:
                continue
            tabs = {t: (bb, ee) for t, bb, ee in _atoms(f, *stbl)}
            f.seek(tabs["stsd"][0])
            if f.read(16)[12:16] != b"djmd":      # the sample entry's format
                continue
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


def _messages(sample):
    """{message number: {field number: (wire type, payload)}} for the messages read here."""
    return {fn: {sub_fn: (sub_wt, sub) for sub_fn, sub_wt, sub in _fields(payload)}
            for fn, wt, payload in _fields(sample)
            if wt == 2 and fn in (_HEADER, *_PER_FRAME)}


def _value(message, field, reading):
    """One field of a message, read as `reading`.

    Proto3 leaves a zero-valued field out of the message, so a missing varint is zero.
    A missing float or double is returned as None instead: a latitude and longitude of
    exactly zero is far more likely a receiver without a fix than a real position.
    """
    if field not in message:
        return 0 if _WIRE_TYPE[reading] == 0 else None
    wire_type, payload = message[field]
    if wire_type != _WIRE_TYPE[reading]:
        raise ValueError(f"field {field} has wire type {wire_type}, expected {reading}")
    if reading == "double":
        return struct.unpack("<d", payload)[0]
    if reading == "float":
        # A float32 holds about seven significant digits; the rest is conversion noise.
        return float(f"{struct.unpack('<f', payload)[0]:.7g}")
    if reading == "sint":
        return (payload >> 1) ^ -(payload & 1)
    return payload - (1 << 64) if payload >> 63 else payload


def _header(message):
    """Device and video properties from the clip header message."""
    device = {}
    if 1 in message:
        device = {fn: payload.decode("utf-8", "replace")
                  for fn, wt, payload in _fields(message[1][1]) if wt == 2}
    model = device.get(2)
    return {
        "make": "DJI",
        "model": model.removeprefix("DJI ") if model else None,
        "serial_number": device.get(3),
        "firmware": device.get(4),
        "height": _value(message, 6, "int") or None,
        "width": _value(message, 7, "int") or None,
        "fps": _value(message, 8, "float"),
    }


def _sample(messages):
    """One sample's values in the units the file holds, keyed by schema field.

    A field is None when its whole message is missing from the sample.
    """
    sample = {name: None if number not in messages
              else _value(messages[number], field, reading)
              for name, ((number, field), reading, *_) in FIELDS.items()}

    timed = next((messages[n] for n in _PER_FRAME if n in messages), None)
    sample["device_time_us"] = _value(timed, 2, "int") if timed else None
    sample["frame_index"] = _value(timed, 3, "int") if timed else None

    laser = messages.get(RANGEFINDER)
    sample["rangefinder_returns_mm"] = None if laser is None else [
        _value(laser, field, "int") for field in RANGEFINDER_RETURNS if field in laser]
    sample["error"] = None
    return sample


def read_track(video_path):
    """(header, samples) from a clip's djmd track; (None, []) if it has no such track.

    `header` holds the device and video properties, or None if the first sample carries
    no header. `samples` has one dict per video frame, in frame order. A sample that
    cannot be decoded is kept, with every value None and the reason under "error", so the
    frame it belongs to is reported rather than silently shifted.
    """
    name = Path(video_path).name
    try:
        raw_samples = list(_meta_samples(video_path))
    except (struct.error, KeyError) as exc:
        raise ValueError(f"{name}: the djmd track could not be read: {exc!r}") from exc

    header, samples = None, []
    for index, raw in enumerate(raw_samples):
        try:
            messages = _messages(raw)
            if header is None and _HEADER in messages:
                header = _header(messages[_HEADER])
            samples.append(_sample(messages))
        except (IndexError, struct.error, TypeError, ValueError) as exc:
            samples.append(dict.fromkeys(
                [*FIELDS, "device_time_us", "frame_index", "rangefinder_returns_mm"])
                | {"error": f"sample {index} could not be decoded: {exc!r}"})
    return header, samples
