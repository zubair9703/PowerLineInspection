"""Parser for the telemetry a DJI camera embeds in a still image.

A DJI still carries its telemetry in two places: an XMP packet with the `drone-dji`
attributes (position, altitudes, aircraft and gimbal angles, laser rangefinder target),
and the EXIF tags (camera settings and the GPS altitude). This module only parses: it
returns the values in the units the file holds, in the same shape `djmd.read_track` gives
for a video, so `telemetry` handles both alike. An image has one sample, for frame 0.

The XMP attribute names say what they hold, unlike the `djmd` payload. Not interpreted,
because their meaning is not established here: `FlightXSpeed`, `FlightYSpeed` and
`FlightZSpeed` (which axis each is), `GpsStatus`, `AltitudeType`, `RtkFlag` and the
`RtkStd*` values. They are returned unchanged under `raw_xmp`, so nothing is lost.

References:
- XMP Specification Part 3, Storage in Files -- the XMP packet in a JPEG APP1 segment:
  https://developer.adobe.com/xmp/docs/XMPSpecifications/
- Exif 2.3 (CIPA DC-008) -- the camera and GPS tags read here, through Pillow:
  https://pillow.readthedocs.io/en/stable/reference/ExifTags.html
"""

import re
from pathlib import Path

from PIL import ExifTags, Image

SOURCES = ["xmp", "exif"]
REFERENCE = "XMP and EXIF embedded in the image"

# schema field: (tag, where it is read from, original unit, factor, schema unit)
# Value in schema units = stored value * factor; these tags are already in schema units.
FIELDS = {
    "camera.exposure_time":         ("ExposureTime", "exif", "s", 1, "s"),
    "camera.iso":                   ("ISOSpeedRatings", "exif", None, 1, None),
    "camera.f_number":              ("FNumber", "exif", "f-number", 1, "f-number"),
    "camera.focal_length":          ("FocalLength", "exif", "mm", 1, "mm"),
    "camera.digital_zoom":          ("DigitalZoomRatio", "exif", "ratio", 1, "ratio"),
    "gps.latitude":                 ("GpsLatitude", "xmp", "deg", 1, "deg"),
    "gps.longitude":                ("GpsLongitude", "xmp", "deg", 1, "deg"),
    "gps.altitude":                 ("GPSAltitude", "exif", "m", 1, "m"),
    "flight.altitude":              ("AbsoluteAltitude", "xmp", "m", 1, "m"),
    "flight.relative_altitude":     ("RelativeAltitude", "xmp", "m", 1, "m"),
    "flight.heading":               ("FlightYawDegree", "xmp", "deg", 1, "deg"),
    "flight.pitch":                 ("FlightPitchDegree", "xmp", "deg", 1, "deg"),
    "flight.roll":                  ("FlightRollDegree", "xmp", "deg", 1, "deg"),
    "gimbal.yaw":                   ("GimbalYawDegree", "xmp", "deg", 1, "deg"),
    "gimbal.pitch":                 ("GimbalPitchDegree", "xmp", "deg", 1, "deg"),
    "gimbal.roll":                  ("GimbalRollDegree", "xmp", "deg", 1, "deg"),
    "rangefinder.distance":         ("LRFTargetDistance", "xmp", "m", 1, "m"),
    "rangefinder.target_latitude":  ("LRFTargetLat", "xmp", "deg", 1, "deg"),
    "rangefinder.target_longitude": ("LRFTargetLon", "xmp", "deg", 1, "deg"),
    "rangefinder.target_altitude":  ("LRFTargetAbsAlt", "xmp", "m", 1, "m"),
}

# Fields set from the sample directly rather than through the table.
OTHER_FIELDS = {
    "rangefinder.valid": {"source": 'xmp LRFStatus == "Normal"', "original_unit": None,
                          "unit": None},
    "captured_at": {"source": "xmp CreateDate", "original_unit": None, "unit": None},
}

_XMP_SEARCH_BYTES = 1 << 20     # the packet sits in an APP1 segment near the file's start


def source_label(field):
    """Where a field of `FIELDS` is read from, for the provenance report."""
    tag, origin, *_ = FIELDS[field]
    return f"{origin} {tag}"


def _read_xmp(image_path):
    """{attribute: text} of the image's XMP packet; empty if it has none."""
    with open(image_path, "rb") as handle:
        head = handle.read(_XMP_SEARCH_BYTES)
    start, end = head.find(b"<x:xmpmeta"), head.find(b"</x:xmpmeta>")
    if start < 0 or end < start:
        return {}
    packet = head[start:end].decode("utf-8", "replace")
    return {name: value for name, value in re.findall(r'([\w-]+:\w+)="([^"]*)"', packet)
            if not name.startswith(("xmlns:", "rdf:"))}


def _read_exif(image_path):
    """(width, height, {tag name: value}) from the image header and its EXIF blocks."""
    with Image.open(image_path) as image:
        width, height = image.size
        exif = image.getexif()
        tags = {ExifTags.TAGS.get(key, key): value for key, value in exif.items()}
        tags |= {ExifTags.TAGS.get(key, key): value
                 for key, value in exif.get_ifd(ExifTags.IFD.Exif).items()}
        gps = {ExifTags.GPSTAGS.get(key, key): value
               for key, value in exif.get_ifd(ExifTags.IFD.GPSInfo).items()}

    # Altitude below sea level is stored as a positive number with a reference flag.
    if "GPSAltitude" in gps:
        below_sea_level = gps.get("GPSAltitudeRef") in (1, b"\x01")
        tags["GPSAltitude"] = -float(gps["GPSAltitude"]) if below_sea_level \
            else float(gps["GPSAltitude"])
    return width, height, tags


def _number(value):
    """A tag's value as a float, or None when it is absent or not a number."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def read_image(image_path):
    """(header, samples) from a DJI still; (None, []) if it carries no DJI telemetry.

    `header` holds the device and image properties. `samples` has the one sample of the
    image, keyed by schema field like a `djmd` sample, plus what the table cannot carry:
    `rangefinder_valid`, `captured_at` and the unchanged attributes as `raw_xmp`.
    An image whose header cannot be read raises ValueError.
    """
    xmp = _read_xmp(image_path)
    drone = {name.split(":", 1)[1]: value for name, value in xmp.items()
             if name.startswith("drone-dji:")}
    if not drone:
        return None, []

    try:
        width, height, exif = _read_exif(image_path)
    except OSError as exc:
        raise ValueError(f"{Path(image_path).name}: the image header could not be read: "
                         f"{exc}") from exc

    sample = {field: _number((drone if origin == "xmp" else exif).get(tag))
              for field, (tag, origin, *_) in FIELDS.items()}
    sample |= {
        "device_time_us": None,
        "frame_index": 0,
        "rangefinder_returns_mm": None,
        "rangefinder_valid": drone["LRFStatus"] == "Normal" if "LRFStatus" in drone else None,
        "captured_at": xmp.get("xmp:CreateDate"),
        "raw_xmp": xmp,
        "error": None,
    }
    header = {
        "make": exif.get("Make") or xmp.get("tiff:Make"),
        "model": exif.get("Model") or xmp.get("tiff:Model"),
        "serial_number": exif.get("BodySerialNumber"),
        "firmware": exif.get("Software"),
        "width": width,
        "height": height,
        "fps": None,
    }
    return header, [sample]
