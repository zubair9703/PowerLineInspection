"""Normalized telemetry for a drone video or still image.

Parsing is the source module's job: `djmd` for the metadata track of a DJI clip,
`dji_image` for the XMP and EXIF a DJI still carries. Both hand over samples in the same
shape, and this module turns them into records in one fixed schema, in three separate
steps: `_scale` converts to the schema's units, `_check` drops and names values that
cannot be real, and `_record` assembles the record. A video gives one record per frame;
an image gives one record, for frame 0.

Media that carries no telemetry of its own can have it in a JSON file beside it. The
media's own telemetry always comes first; the file is read only when there is none. A
file may hold finished records in this schema, one for an image or one in each frame of a
clip, which are used as they are. A clip's per-frame file without them is handed over by
`telemetry_json` as samples, like the other sources.

Conventions of the record:
- Angles are degrees. `flight.heading` and `gimbal.yaw` run clockwise from north in
  [0, 360). Pitch is positive nose-up (camera-up for the gimbal), roll positive
  right-side-down. Aircraft and gimbal angles are kept apart; neither stands in for the
  other.
- `gps.altitude` is the absolute altitude the positioning block reports, `flight.altitude`
  the aircraft's own absolute altitude where the source gives one, and
  `flight.relative_altitude` the height above the takeoff point. They are different
  quantities and none is derived from another.
- Speeds are m/s; `flight.vertical_speed` is positive upwards.
- `timestamp` is seconds from a clip's first sample by the device's own clock, and
  `device_time_us` is that clock as stored. A telemetry file has no device clock; its
  `timestamp` is the frame's time from the start of the clip. An image has neither; its
  `captured_at` is the capture time as the camera wrote it.
- `rangefinder.returns` lists every laser range a video sample holds, without saying
  which is the aimed target. An image names its target instead: `rangefinder.distance`
  and the target's position.
- A value that is unavailable is None, never zero.

The raw metadata is not copied from a video: it stays in the original file, and every
record names the sample it was read from in `raw_metadata_reference`. An image's XMP
attributes are few, so they are kept with its record under `raw_xmp`.
"""

import json
import math
from pathlib import Path

from ..config import MEDIA_VIDEO
from . import dji_image, djmd, telemetry_json

# A value outside its range cannot be what the field says it is.
RANGES = {
    "camera.exposure_time": (1e-9, math.inf),
    "camera.iso": (1, math.inf),
    "camera.f_number": (0.1, math.inf),
    "camera.focal_length": (0.1, math.inf),
    "camera.digital_zoom": (0.1, math.inf),
    "gps.latitude": (-90, 90),
    "gps.longitude": (-180, 180),
    "flight.pitch": (-90, 90),
    "flight.roll": (-180, 180),
    "flight.heading": (-180, 360),
    "gimbal.pitch": (-180, 180),
    "gimbal.roll": (-180, 180),
    "gimbal.yaw": (-180, 360),
    "rangefinder.target_latitude": (-90, 90),
    "rangefinder.target_longitude": (-180, 180),
}


def _empty_record():
    """The schema, with every value unavailable."""
    return {
        "media_id": None,
        "media_type": None,
        "frame_index": None,
        "timestamp": None,
        "captured_at": None,
        "device_time_us": None,
        "sample_index": None,
        "interpolated": False,
        "camera": {"make": None, "model": None, "serial_number": None, "firmware": None,
                   "width": None, "height": None, "focal_length": None,
                   "exposure_time": None, "iso": None, "f_number": None,
                   "digital_zoom": None},
        "gps": {"latitude": None, "longitude": None, "altitude": None},
        "flight": {"heading": None, "pitch": None, "roll": None, "altitude": None,
                   "relative_altitude": None, "ground_speed": None,
                   "vertical_speed": None, "velocity_north": None, "velocity_east": None},
        "gimbal": {"yaw": None, "pitch": None, "roll": None},
        "rangefinder": {"distance": None, "unit": "m", "valid": None, "returns": None,
                        "target_latitude": None, "target_longitude": None,
                        "target_altitude": None},
        "metadata_source": [],
        "raw_metadata_reference": None,
        "validation_status": None,
        "issues": [],
    }


def _scale(sample, fields):
    """{schema field: value in the schema's unit}, from the units the file holds.

    `fields` is the source's field table. Rounding removes the binary noise of the
    multiplication (3535 * 0.1 is not 353.5); adding zero turns the -0.0 a negative factor
    makes of zero into 0.0.
    """
    return {name: None if sample[name] is None else round(sample[name] * factor, 9) + 0
            for name, (_, _, _, factor, _) in fields.items()}


def _check(values):
    """Issues found in one frame's values. An impossible value is set to None."""
    issues = []
    for name, value in values.items():
        if value is None:
            issues.append(f"{name} missing")
        elif name in RANGES and not RANGES[name][0] <= value <= RANGES[name][1]:
            issues.append(f"{name} out of range: {value}")
            values[name] = None
    return issues


def _record(values, sample, header):
    """The schema record for one frame, from its checked values."""
    record = _empty_record()
    for name, value in values.items():
        section, key = name.split(".")
        record[section][key] = value

    for key in ("make", "model", "serial_number", "firmware", "width", "height"):
        record["camera"][key] = header[key] if header else None

    flight, gimbal = record["flight"], record["gimbal"]
    if flight["heading"] is not None:
        flight["heading"] = round(flight["heading"] % 360.0, 1)
    if gimbal["yaw"] is not None:
        gimbal["yaw"] = round(gimbal["yaw"] % 360.0, 1)
    if flight["velocity_north"] is not None and flight["velocity_east"] is not None:
        flight["ground_speed"] = round(
            math.hypot(flight["velocity_north"], flight["velocity_east"]), 3)

    # What a source hands over outside its field table.
    returns = sample["rangefinder_returns_mm"]
    if returns is not None:
        record["rangefinder"]["returns"] = [round(r / 1000, 3) for r in returns if r > 0]
    if sample.get("rangefinder_valid") is not None:
        record["rangefinder"]["valid"] = sample["rangefinder_valid"]
    record["captured_at"] = sample.get("captured_at")
    record["timestamp"] = sample.get("timestamp")
    if "raw_xmp" in sample:
        record["raw_xmp"] = sample["raw_xmp"]
    return record


def _fields_report(frames, source):
    """Where each schema field came from, and which ones this media never carries."""
    report = {name: {"source": source.source_label(name), "original_unit": original_unit,
                     "unit": unit}
              for name, (_, _, original_unit, _, unit) in source.FIELDS.items()}
    report |= source.OTHER_FIELDS
    if "flight.velocity_north" in source.FIELDS:
        report["flight.ground_speed"] = {
            "source": "derived from flight.velocity_north and flight.velocity_east",
            "original_unit": "m/s", "unit": "m/s"}

    unavailable = [f"{section}.{key}"
                   for section in ("camera", "gps", "flight", "gimbal", "rangefinder")
                   for key in _empty_record()[section]
                   if all(frame[section][key] is None for frame in frames)]
    return {"provided": report, "unavailable": unavailable}


def _read_telemetry_file(telemetry_path):
    """The parsed JSON telemetry file. Raises ValueError when it is not a JSON object."""
    name = Path(telemetry_path).name
    try:
        content = json.loads(Path(telemetry_path).read_text())
    except (OSError, ValueError) as exc:
        raise ValueError(f"{name} is not a readable JSON file: {exc}") from exc
    if not isinstance(content, dict):
        raise ValueError(f"{name} holds no telemetry: it is not a JSON object")
    return content


def _finished_records(holders, media):
    """The result for a telemetry file that holds finished records.

    Each of `holders` holds one record in this module's schema, on its own or under a
    "telemetry" key: the file itself when it describes one image, or each of its frames
    when it describes a clip. Such a record is typically the one extracted from the
    recording the media was cut or saved from. It is used as it is, for the frame its
    holder numbers (`frame_number`) or else its place in the file; its `sample_index` and
    `raw_metadata_reference` still name where it came from. Raises ValueError when a
    holder has no such record.
    """
    name = media["telemetry_file"]
    blocks = ("camera", "gps", "flight", "gimbal")
    frames = []
    for index, holder in enumerate(holders):
        record = holder.get("telemetry", holder)
        is_record = isinstance(record, dict) and all(isinstance(record.get(block), dict)
                                                     for block in blocks)
        if not is_record:
            raise ValueError(f"{name} holds no telemetry: it needs either a \"frames\" list, "
                             f"or one record with the blocks {', '.join(blocks)}, on its "
                             "own or under a \"telemetry\" key")
        status = record.get("validation_status")
        if status not in ("valid", "partial", "invalid"):
            raise ValueError(f"{name}: the record has no validation_status")
        media[status] += 1
        frames.append(record | {"frame_index": holder.get("frame_number", index)})

    camera = frames[0]["camera"]
    media.update(metadata_source=frames[0].get("metadata_source", []), frames=len(frames),
                 width=camera.get("width"), height=camera.get("height"))
    return {"media": media, "fields": {"provided": {}, "unavailable": []}, "frames": frames}


def extract_telemetry(media_path, media_type, media_id, telemetry_path=None):
    """Telemetry for every frame of a video, or for an image.

    The media's own telemetry is used when it carries any. When it carries none and
    `telemetry_path` names a JSON file, the telemetry is read from that file instead, and
    `media` names the file under `telemetry_file`.

    Returns {"media": ..., "fields": ..., "frames": [...]}. For a video, `frames` holds one
    record per metadata sample, and each sample belongs to the frame whose index it
    carries, so no interpolation takes place. For an image it holds the one record of
    frame 0. `fields` records the source and units of every field. Media with no
    telemetry of either kind returns no frames and an empty `metadata_source`.

    Raises ValueError when a file cannot be read, when the telemetry file holds no
    telemetry, or when a video's samples are present but none of them holds a usable
    position: that means the payload is laid out differently from what `djmd.FIELDS`
    describes, and nothing decoded from it should be trusted.
    """
    name = Path(media_path).name
    media = {"media_id": media_id, "media_type": media_type, "file": name,
             "telemetry_file": None, "metadata_source": [], "device": None, "width": None,
             "height": None, "fps": None, "frames": 0, "valid": 0, "partial": 0,
             "invalid": 0}

    is_video = media_type == MEDIA_VIDEO
    source = djmd if is_video else dji_image
    header, samples = djmd.read_track(media_path) if is_video \
        else dji_image.read_image(media_path)

    # The media carries none of its own, so the file beside it is read in its place.
    if not samples and telemetry_path is not None:
        content = _read_telemetry_file(telemetry_path)
        media["telemetry_file"] = Path(telemetry_path).name
        file_frames = content.get("frames")
        if file_frames is None:
            return _finished_records([content], media)
        if not (isinstance(file_frames, list)
                and all(isinstance(frame, dict) for frame in file_frames)):
            raise ValueError(f"{media['telemetry_file']}: \"frames\" must be a list of "
                             "frame objects")
        # Frames that each carry their finished record need no reading of their own.
        if file_frames and all("telemetry" in frame for frame in file_frames):
            return _finished_records(file_frames, media)
        source = telemetry_json
        header, samples = telemetry_json.read_frames(content)

    if not samples:
        return {"media": media, "fields": {"provided": {}, "unavailable": []},
                "frames": []}

    fps = header["fps"] if header else None
    frame_us = 1e6 / fps if fps else None
    start_us = previous_us = None
    frames = []
    for index, sample in enumerate(samples):
        values = _scale(sample, source.FIELDS)
        issues = [sample["error"]] if sample["error"] else _check(values)
        record = _record(values, sample, header)

        # Each sample names its own frame, so that is what ties telemetry to video.
        frame_index = sample["frame_index"]
        if frame_index is None:
            frame_index = index
        elif frame_index != index:
            issues.append(f"sample {index} carries frame index {frame_index}")

        device_us = sample["device_time_us"]
        if device_us is not None:
            start_us = device_us if start_us is None else start_us
            step = None if previous_us is None else device_us - previous_us
            if step is not None and frame_us and abs(step - frame_us) > frame_us / 2:
                issues.append(f"device time step {step / 1000:.1f} ms, "
                              f"expected {frame_us / 1000:.1f} ms")
            previous_us = device_us
            record["timestamp"] = round((device_us - start_us) / 1e6, 6)

        has_position = (record["gps"]["latitude"] is not None
                        and record["gps"]["longitude"] is not None)
        status = "invalid" if not has_position else "partial" if issues else "valid"
        record.update(
            media_id=media_id, media_type=media_type, frame_index=frame_index,
            device_time_us=device_us, sample_index=index, metadata_source=source.SOURCES,
            raw_metadata_reference=source.REFERENCE.format(index=index),
            validation_status=status, issues=issues)
        media[status] += 1
        frames.append(record)

    if source is djmd and media["invalid"] == len(frames):
        raise ValueError(
            f"{name}: {len(frames)} telemetry samples found, not one of them holding a "
            "usable position. The djmd fields are not laid out as djmd.FIELDS describes "
            "in this firmware -- re-identify them before trusting anything it reports.")

    media.update(metadata_source=source.SOURCES, frames=len(frames), fps=fps,
                 width=header["width"] if header else None,
                 height=header["height"] if header else None,
                 device={k: header[k] for k in ("make", "model", "serial_number",
                                                "firmware")} if header else None)
    return {"media": media, "fields": _fields_report(frames, source), "frames": frames}
