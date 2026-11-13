"""Per-frame telemetry from the JSON file beside a clip that carries no track of its own.

A clip cut from a recording loses the recording's `djmd` track. The tool that cuts it
writes the telemetry of the frames it kept to a JSON file instead:

    {"fps": ..., "width": ..., "height": ..., "start_s": ...,
     "frames": [{"frame_number": 0, "source_time_s": ..., "captured_at": ...,
                 "location": {"latitude": ..., "longitude": ..., "absolute_altitude_m": ...,
                              "relative_altitude_m": ...},
                 "flight": {"yaw_deg": ...},
                 "gimbal": {"yaw_deg": ..., "pitch_deg": ..., "roll_deg": ...},
                 "range_finder_m": ...}, ...]}

This module hands those frames over as samples, in the shape `djmd` and `dji_image` use,
so they go through the same scaling, checks and record building.

The file's `flight.pitch_deg` and `flight.roll_deg` are not read. The tool takes them
from djmd 7.4 and 7.5, which hold the north and east velocity (see `djmd.FIELDS`), and
they follow the velocity worked out from the positions, not the aircraft's attitude.
"""

SOURCES = ["json"]
REFERENCE = "telemetry file, frame {index}"

# schema field: (where a frame holds it, reading, original unit, factor, schema unit)
# The file is already in the schema's units, so every factor is 1.
FIELDS = {
    "gps.latitude":             (("location", "latitude"), "number", "deg", 1, "deg"),
    "gps.longitude":            (("location", "longitude"), "number", "deg", 1, "deg"),
    "gps.altitude":             (("location", "absolute_altitude_m"), "number", "m", 1, "m"),
    "flight.relative_altitude": (("location", "relative_altitude_m"), "number", "m", 1, "m"),
    "flight.heading":           (("flight", "yaw_deg"), "number", "deg", 1, "deg"),
    "gimbal.yaw":               (("gimbal", "yaw_deg"), "number", "deg", 1, "deg"),
    "gimbal.pitch":             (("gimbal", "pitch_deg"), "number", "deg", 1, "deg"),
    "gimbal.roll":              (("gimbal", "roll_deg"), "number", "deg", 1, "deg"),
    "rangefinder.distance":     (("range_finder_m",), "number", "m", 1, "m"),
}

# Fields set from the sample directly rather than through the table.
OTHER_FIELDS = {
    "captured_at": {"source": "json captured_at", "original_unit": None, "unit": None},
}


def source_label(field):
    """Where a field of `FIELDS` is read from, for the provenance report."""
    path, *_ = FIELDS[field]
    return "json " + ".".join(path)


def _number(frame, path):
    """The number a frame holds at `path`, or None when it holds none there."""
    value = frame
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def read_frames(content):
    """(header, samples) from the parsed file.

    `header` holds the frame size and rate the file states; it names no device. Each
    sample is keyed by schema field like a `djmd` sample and carries the index of the
    frame it belongs to. Its `timestamp` is the frame's time from the start of the clip.
    """
    header = {"make": None, "model": None, "serial_number": None, "firmware": None,
              "width": content.get("width"), "height": content.get("height"),
              "fps": content.get("fps")}
    start_s = content.get("start_s")

    samples = []
    for frame in content["frames"]:
        sample = {name: _number(frame, path) for name, (path, *_) in FIELDS.items()}
        source_s = _number(frame, ("source_time_s",))
        sample["timestamp"] = (round(source_s - start_s, 3)
                               if source_s is not None and start_s is not None else None)
        sample["frame_index"] = frame.get("frame_number")
        sample["captured_at"] = frame.get("captured_at")
        sample["device_time_us"] = None
        sample["rangefinder_returns_mm"] = None
        sample["error"] = None
        samples.append(sample)
    return header, samples
