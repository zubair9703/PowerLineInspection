"""Camera pose per frame: where the camera is, which way it is travelling, and where
that puts the source.

With no surveyed tower coordinates there is nothing to point at, so the heading is the
aircraft's course over ground, measured across `course_window` frames of its own track.
Course is not gaze: on an inspection flight the drone often strafes sideways while the
gimbal stays locked on a tower. The HUD therefore reads TRK, not HDG.

References:
- ICAO Annex 2, Rules of the Air, Definitions -- the terms this module keeps apart: "track",
  the projection of the aircraft's path on the ground, against "heading", the direction its
  longitudinal axis points.
- Distances and bearings come from `geodesy`, which cites the great-circle formulae used.
"""

from .geodesy import bearing_deg, haversine_m, wrap180


class Pose:
    """One frame's camera position, course, and the source's position relative to it.

    Position, and the source's absolute distance and bearing, are known from a single fix.
    `yaw` needs two, so it is None until the aircraft has first moved -- and `src_rel`,
    which is measured against the course, is None with it. The HUD draws nothing while
    that is the case, rather than pointing somewhere arbitrary.
    """

    __slots__ = ("lat", "lon", "alt", "yaw", "speed_ms", "solved",
                 "src_dist_m", "src_bearing", "src_rel")

    def __init__(self, lat, lon, alt, yaw, speed_ms, solved, source_lat, source_lon):
        self.lat, self.lon, self.alt = lat, lon, alt
        self.yaw, self.speed_ms, self.solved = yaw, speed_ms, solved
        self.src_dist_m = haversine_m(lat, lon, source_lat, source_lon)
        self.src_bearing = bearing_deg(lat, lon, source_lat, source_lon)
        self.src_rel = wrap180(self.src_bearing - yaw) if yaw is not None else None

    @property
    def has_course(self):
        return self.yaw is not None


class CameraTrack:
    """The per-frame fixes of one clip, and the poses derived from them.

    The held course lives on the instance rather than in a module global, so a
    long-lived worker starts every run from a clean slate.
    """

    def __init__(self, fixes, fps, source_lat, source_lon,
                 course_window=30, course_min_m=1.0, initial_yaw=None):
        if not fixes:
            raise ValueError("camera track is empty")
        self.fixes = fixes
        self.fps = fps or 30.0
        self.source_lat, self.source_lon = source_lat, source_lon
        self.course_window = course_window
        self.course_min_m = course_min_m
        self.initial_yaw = initial_yaw
        self._last_yaw = initial_yaw

    def __len__(self):
        return len(self.fixes)

    def fix(self, frame_idx):
        """(lat, lon, alt) for a frame, straight from the video's own telemetry.

        The video and metadata tracks can differ by a frame or two, so an index past the
        end of the track walks back to the last good sample rather than failing.
        """
        for i in range(min(frame_idx, len(self.fixes) - 1), -1, -1):
            if self.fixes[i]:
                return self.fixes[i]
        raise RuntimeError(f"no telemetry fix at or before frame {frame_idx}")

    def course(self, frame_idx):
        """(course_deg, speed_m_s) across `course_window` frames centred on this one.

        Returns (None, speed) while the aircraft is effectively stationary -- the bearing
        between two fixes a few centimetres apart is noise, not a direction.
        """
        half = self.course_window // 2
        first = self.fix(max(0, frame_idx - half))
        last = self.fix(min(len(self.fixes) - 1, frame_idx + half))
        moved = haversine_m(first[0], first[1], last[0], last[1])
        speed = moved / (self.course_window / self.fps)
        if moved < self.course_min_m:
            return None, speed
        return bearing_deg(first[0], first[1], last[0], last[1]), speed

    def pose(self, frame_idx):
        """Everything known about the camera at this frame.

        Always returns a Pose: the position is known from the frame's own fix even while
        the course is not. Callers that need a heading check `has_course`.
        """
        lat, lon, alt = self.fix(frame_idx)
        course, speed = self.course(frame_idx)

        solved = course is not None
        if solved:
            self._last_yaw = course

        return Pose(lat, lon, alt, self._last_yaw, speed, solved,
                    self.source_lat, self.source_lon)

    def summary(self):
        """Run-level telemetry figures, as stored against the inspection."""
        fixes = [f for f in self.fixes if f]
        first, last = fixes[0], fixes[-1]
        length = sum(haversine_m(a[0], a[1], b[0], b[1]) for a, b in zip(fixes, fixes[1:]))
        distinct = len({(f[0], f[1]) for f in fixes})
        return {
            "telemetry_frames": len(self.fixes),
            "telemetry_fixes": len(fixes),
            "first_lat": first[0], "first_lon": first[1], "first_alt": first[2],
            "last_lat": last[0], "last_lon": last[1], "last_alt": last[2],
            "track_length_m": length,
            "source_distance_start_m": haversine_m(first[0], first[1],
                                                   self.source_lat, self.source_lon),
            "source_distance_end_m": haversine_m(last[0], last[1],
                                                 self.source_lat, self.source_lon),
            # The receiver runs slower than the video, so consecutive frames repeat a fix.
            "distinct_positions": distinct,
            "telemetry_hz": self.fps * distinct / len(fixes),
        }
