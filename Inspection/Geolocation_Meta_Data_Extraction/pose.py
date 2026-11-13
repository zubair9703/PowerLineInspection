"""Camera pose per frame: where the camera is and which way it looks.

The pose is read from the frame's telemetry record. The view direction is the gimbal
yaw, not the aircraft heading and not the direction of travel: on an inspection flight
the drone often flies sideways while the gimbal stays on a tower, so all three differ.

References:
- ICAO Annex 2, Rules of the Air, Definitions -- "heading", the direction the
  longitudinal axis points, against "track", the path over the ground.
- Distances come from `geodesy`, which cites the great-circle formula used.
"""

from .geodesy import haversine_m


class Pose:
    """One frame's camera position and view direction.

    `yaw` is None when the record has no gimbal yaw. `record` is the telemetry record
    the pose was read from, which may belong to a slightly earlier frame.
    """

    __slots__ = ("record", "lat", "lon", "alt", "yaw", "speed_ms")

    def __init__(self, record):
        self.record = record
        gps = record["gps"]
        self.lat, self.lon, self.alt = gps["latitude"], gps["longitude"], gps["altitude"]
        self.yaw = record["gimbal"]["yaw"]
        self.speed_ms = record["flight"]["ground_speed"]


class CameraTrack:
    """The telemetry records of one clip, and the poses read from them."""

    def __init__(self, records, fps, max_stale_frames=15):
        # A record without a usable position cannot place the camera.
        self.records = {r["frame_index"]: r for r in records
                        if r["validation_status"] != "invalid"}
        if not self.records:
            raise ValueError("camera track holds no usable telemetry record")
        self.n_samples = len(records)
        self.fps = fps or 30.0
        self.max_stale_frames = max_stale_frames

    def record(self, frame_idx):
        """The telemetry record for a frame, or None.

        The video and metadata tracks can differ by a frame or two, and a sample can be
        unusable, so a frame without a record of its own takes the closest earlier one.
        It only reaches back `max_stale_frames`: older telemetry describes a different
        camera position and is not passed off as this frame's.
        """
        for i in range(frame_idx, frame_idx - self.max_stale_frames - 1, -1):
            if i in self.records:
                return self.records[i]
        return None

    def pose(self, frame_idx):
        """The camera pose at this frame, or None when no telemetry is close enough."""
        record = self.record(frame_idx)
        if record is None:
            return None
        return Pose(record)

    def summary(self):
        """Run-level telemetry figures, as stored against the inspection."""
        fixes = [(r["gps"]["latitude"], r["gps"]["longitude"], r["gps"]["altitude"])
                 for _, r in sorted(self.records.items())]
        first, last = fixes[0], fixes[-1]
        length = sum(haversine_m(a[0], a[1], b[0], b[1]) for a, b in zip(fixes, fixes[1:]))
        distinct = len({(f[0], f[1]) for f in fixes})
        return {
            "telemetry_frames": self.n_samples,
            "telemetry_fixes": len(fixes),
            "first_lat": first[0], "first_lon": first[1], "first_alt": first[2],
            "last_lat": last[0], "last_lon": last[1], "last_alt": last[2],
            "track_length_m": length,
            # The receiver runs slower than the video, so consecutive frames repeat a fix.
            "distinct_positions": distinct,
            "telemetry_hz": self.fps * distinct / len(fixes),
        }
