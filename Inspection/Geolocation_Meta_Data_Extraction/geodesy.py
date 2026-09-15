"""Great-circle geometry and GeoJSON point reading.

Points are plain GeoJSON Point features in CRS84 (lon, lat[, altitude]), read with
`json` so no GIS dependency is needed.

References:
- RFC 7946, The GeoJSON Format -- FeatureCollection/Feature/Point, and the CRS84
  lon-lat-altitude coordinate order `read_points` relies on:
  https://datatracker.ietf.org/doc/html/rfc7946
- Haversine distance and initial great-circle bearing, in the forms coded here:
  https://www.movable-type.co.uk/scripts/latlong.html
  (Sinnott, R. W., "Virtues of the Haversine", Sky and Telescope 68(2), 1984, p. 159.)
- EARTH_R is the IUGG mean radius R1 = (2a + b) / 3 = 6371008.77 m of the WGS 84 ellipsoid
  (a = 6378137 m, 1/f = 298.257223563). Treating the earth as a sphere of that radius costs
  up to about 0.5 percent in distance, which is well inside what a GPS fix and a HUD arrow
  need: https://epsg.io/4326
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
