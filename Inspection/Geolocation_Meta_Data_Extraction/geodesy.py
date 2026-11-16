"""Distances, bearings and small offsets between positions.

A tower and the drone inspecting it are tens of metres apart, so offsets around a tower
are worked out on a flat east-north plane; distances between positions use the sphere.

References:
- Haversine distance, in the form coded here:
  https://www.movable-type.co.uk/scripts/latlong.html
  (Sinnott, R. W., "Virtues of the Haversine", Sky and Telescope 68(2), 1984, p. 159.)
- EARTH_R is the IUGG mean radius R1 = (2a + b) / 3 = 6371008.77 m of the WGS 84 ellipsoid
  (a = 6378137 m, 1/f = 298.257223563). Treating the earth as a sphere of that radius costs
  up to about 0.5 percent in distance, which is well inside what a GPS fix needs:
  https://epsg.io/4326
"""

import math

EARTH_R = 6371008.8  # mean radius, m
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def compass_point(bearing):
    """Nearest of the eight compass points to a bearing; each covers 45 degrees."""
    return COMPASS[round(bearing % 360 / 45) % 8]


def haversine_m(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(math.sqrt(a))


def bearing_deg(lat1, lon1, lat2, lon2):
    """Compass bearing from point 1 to point 2, clockwise from north in [0, 360)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(y, x)) % 360


def angle_diff_deg(a, b):
    """Smallest difference between two compass angles, in [0, 180]."""
    return abs((a - b + 180) % 360 - 180)


def local_en_m(lat0, lon0, lat, lon):
    """(east, north) metres of a point from an origin."""
    east = math.radians(lon - lon0) * EARTH_R * math.cos(math.radians(lat0))
    north = math.radians(lat - lat0) * EARTH_R
    return east, north


def signed_axis_offset_m(lat0, lon0, axis_deg, lat, lon):
    """Distance of a point from the line through (lat0, lon0) with bearing `axis_deg`.

    Positive is right of the axis when facing along it, negative is left.
    """
    east, north = local_en_m(lat0, lon0, lat, lon)
    a = math.radians(axis_deg)
    return east * math.cos(a) - north * math.sin(a)


def point_along_ray(lat, lon, alt, ray, range_m):
    """(lat, lon, alt) of the point `range_m` along an (east, north, up) unit ray."""
    east, north, up = ray
    return (lat + math.degrees(range_m * north / EARTH_R),
            lon + math.degrees(range_m * east / (EARTH_R * math.cos(math.radians(lat)))),
            alt + range_m * up)


def range_to_vertical_line(lat, lon, ray, line_lat, line_lon, radius=0.0):
    """Distance along a ray to where it passes closest to a vertical line, such as a
    tower's axis. Negative when the line is behind; None for a ray straight up or down.

    With a `radius`, the distance to where the ray first comes within that many metres
    of the line. A ray that never comes that near, or that starts nearer already, gives
    its closest approach as before.
    """
    east, north = local_en_m(lat, lon, line_lat, line_lon)
    ray_east, ray_north, _ = ray
    horizontal_sq = ray_east ** 2 + ray_north ** 2
    if horizontal_sq < 1e-9:
        return None
    closest = (east * ray_east + north * ray_north) / horizontal_sq
    miss_sq = east ** 2 + north ** 2 - closest ** 2 * horizontal_sq
    if radius ** 2 <= miss_sq:
        return closest
    entry = closest - math.sqrt((radius ** 2 - miss_sq) / horizontal_sq)
    return entry if entry > 0 else closest
