"""Great-circle geometry and GeoJSON point reading.

Points are plain GeoJSON Point features in CRS84 (lon, lat[, altitude]), read with
`json` so no GIS dependency is needed.
"""

import json
import math
from pathlib import Path

EARTH_R = 6371008.8  # mean radius, m


def read_points(path):
    """[(name, lon, lat, alt_or_None)] from a GeoJSON FeatureCollection of Points."""
    fc = json.loads(Path(path).read_text())
    pts = []
    for feat in fc["features"]:
        coords = feat["geometry"]["coordinates"]
        props = feat.get("properties") or {}
        name = props.get("Name") or props.get("name") or fc.get("name") or Path(path).stem
        pts.append((name, coords[0], coords[1], coords[2] if len(coords) > 2 else None))
    return pts


def read_source(path):
    """The first point of a GeoJSON file, as (name, lon, lat, alt)."""
    points = read_points(path)
    if not points:
        raise ValueError(f"{path} holds no point features")
    return points[0]


def haversine_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(a))


def bearing_deg(lat1, lon1, lat2, lon2):
    """Initial great-circle bearing, degrees clockwise from true north."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(y, x)) % 360.0


def wrap180(deg):
    """An angle folded into [-180, 180)."""
    return (deg + 180.0) % 360.0 - 180.0
