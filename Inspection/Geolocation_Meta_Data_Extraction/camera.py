"""Camera geometry: from a pixel and the frame's telemetry to a direction in the world.

Conventions:
- World axes are east, north, up.
- Camera axes are right, down, forward (the optical axis), the usual pinhole layout with
  pixel u growing to the right and v growing downwards.
- The camera's orientation is the gimbal's, never the aircraft's: yaw clockwise from
  north, pitch positive upwards, roll positive right-side-down, applied in that order
  (yaw about the vertical, pitch about the camera's right axis, roll about its optical
  axis).
- The pinhole model has its principal point at the image centre, square pixels and no
  lens distortion. The focal length in pixels comes from the telemetry's focal length in
  millimetres and the sensor width the frame spans. None of this is a calibration.

References:
- Hartley and Zisserman, Multiple View Geometry in Computer Vision, 2nd ed., ch. 6 --
  the pinhole camera and the back-projection of a pixel to a ray.
"""

import math


def camera_axes(yaw, pitch, roll):
    """(forward, right, down): the camera's axes as east-north-up unit vectors."""
    y, p, r = math.radians(yaw), math.radians(pitch), math.radians(roll)
    forward = (math.sin(y) * math.cos(p), math.cos(y) * math.cos(p), math.sin(p))
    level_right = (math.cos(y), -math.sin(y), 0.0)
    level_down = (math.sin(p) * math.sin(y), math.sin(p) * math.cos(y), -math.cos(p))
    right = tuple(a * math.cos(r) + b * math.sin(r) for a, b in zip(level_right, level_down))
    down = tuple(b * math.cos(r) - a * math.sin(r) for a, b in zip(level_right, level_down))
    return forward, right, down


def pixel_ray(u, v, telemetry, sensor_width_mm):
    """The (east, north, up) unit direction of the ray through pixel (u, v).

    Returns None when the telemetry lacks the gimbal angles, the focal length or the
    frame size.
    """
    camera, gimbal = telemetry["camera"], telemetry["gimbal"]
    needed = (gimbal["yaw"], gimbal["pitch"], gimbal["roll"],
              camera["focal_length"], camera["width"], camera["height"])
    if any(value is None for value in needed):
        return None

    focal_px = camera["focal_length"] / sensor_width_mm * camera["width"]
    x = (u - camera["width"] / 2) / focal_px
    y = (v - camera["height"] / 2) / focal_px
    forward, right, down = camera_axes(gimbal["yaw"], gimbal["pitch"], gimbal["roll"])
    ray = [f + x * r + y * d for f, r, d in zip(forward, right, down)]
    length = math.sqrt(sum(value * value for value in ray))
    return tuple(value / length for value in ray)


def plane_point(u, v, telemetry, sensor_width_mm, min_depression_deg):
    """Where the ray through pixel (u, v) meets the horizontal plane one unit below the camera.

    Returns (east, north) measured from the point directly below the camera, in units of
    the plane's depth. Two points at the same height can therefore be compared without
    knowing that height: the true offset between them is this offset times the depth.

    Returns None when the telemetry lacks the gimbal angles or focal length, or when the
    ray descends less steeply than `min_depression_deg` and so meets the plane too far
    away to be measured.
    """
    ray = pixel_ray(u, v, telemetry, sensor_width_mm)
    if ray is None:
        return None
    east, north, up = ray

    if -up <= math.hypot(east, north) * math.tan(math.radians(min_depression_deg)):
        return None
    return east / -up, north / -up
