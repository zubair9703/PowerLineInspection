"""Which side of its tower each detected circuit is on, as a compass sector.

Assignment is geographic: the reference origin is the tower's centre and the sector is
the bearing from that centre to the circuit, clockwise from north.

Method, per frame and per tower:

1. A circuit's three phase keypoints are ordered top to bottom, giving three levels.
   Phase identity plays no part; only the level does.
2. Every keypoint is projected along its camera ray onto a horizontal plane
   (`camera.plane_point`). The same level of two circuits of one tower hangs at the same
   height, so the offset between their projections is their true horizontal offset up to
   one scale factor. Its direction needs no altitude, range or tower height.
3. The tower's centre is taken as the midpoint of the two circuits that are farthest
   apart, and each circuit's bearing is measured from it, level by level.

No absolute position is produced: without a range to the tower there is none to give.
The rangefinder is not used, because the telemetry does not say which of its returns is
the aimed target.

A circuit is left without a sector, with the reason recorded, when:
- the frame has no usable camera orientation, or the camera looks too flat (UNKNOWN);
- a phase keypoint is below the confidence threshold (UNKNOWN);
- it is the only circuit detected on its tower, so the centre cannot be located (UNKNOWN);
- every circuit detected on the tower is on the same side of it (AMBIGUOUS). A tension
  tower carries each circuit on both of its faces, and the model detects each face as a
  circuit of its own. Two faces of one side are told from two sides by comparing their
  separation with the vertical spacing of the phases;
- its three levels give bearings that disagree (AMBIGUOUS).

Across frames, `consolidate_tracks` then gives every tracked circuit the one bearing its
track agrees on. That steadies a sector that flips from frame to frame because the bearing
sits near a sector boundary, and it covers the frames in which the circuit could not be
assigned on its own.
"""

import math
from itertools import combinations

from .camera import plane_point

SECTORS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
METHOD = "horizontal-plane projection of level-matched phase keypoints"


def _result(status, reason, quadrant=None, bearing=None, evidence=None):
    return {
        "quadrant": quadrant,
        "assignment_mode": "geographic",
        "bearing_deg": bearing,
        "latitude": None,
        "longitude": None,
        "confidence": None,
        "status": status,
        "reason": reason,
        "method": METHOD,
        "evidence": dict(evidence or {}),
    }


def sector(bearing):
    """The eight-point compass sector a bearing falls in."""
    return SECTORS[int((bearing % 360 + 22.5) // 45) % 8]


def _bearing(origin, point):
    """Degrees clockwise from north, from one (east, north) point to another."""
    return math.degrees(math.atan2(point[0] - origin[0], point[1] - origin[1])) % 360


def _mean_bearing(bearings):
    """(circular mean, largest deviation from it, agreement) of a list of bearings.

    Agreement is the mean resultant length: 1 when the bearings are identical, falling
    towards 0 as they spread around the compass.
    """
    east = sum(math.sin(math.radians(b)) for b in bearings) / len(bearings)
    north = sum(math.cos(math.radians(b)) for b in bearings) / len(bearings)
    mean = math.degrees(math.atan2(east, north)) % 360
    spread = max(abs((b - mean + 180) % 360 - 180) for b in bearings)
    return mean, spread, math.hypot(east, north)


def _tower_of(box, tower_boxes):
    """Index of the first tower box holding the circuit box's centre, or None."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    for index, (x1, y1, x2, y2) in enumerate(tower_boxes):
        if x1 <= cx <= x2 and y1 <= cy <= y2:
            return index
    return None


def _phase_spacing(levels):
    """Vertical spacing of a circuit's phases, in the unit of its plane points.

    A point's distance from the spot below the camera shrinks as the point gets lower, so
    for phases hanging one above the other the ratio of those distances gives the height
    between them. Returns None when the levels are not seen one above the other.
    """
    reach = [math.hypot(*point) for point in levels]
    if min(reach) <= 0 or not all(a > b for a, b in zip(reach, reach[1:])):
        return None
    return sum(a / b - 1 for a, b in zip(reach, reach[1:])) / (len(reach) - 1)


def _assign_tower(circuits, config):
    """{circuit index: result} for the usable circuits of one tower.

    `circuits` is {circuit index: [plane point of each level, top to bottom]}.
    """
    if len(circuits) < 2:
        return {index: _result("UNKNOWN", "it is the only circuit detected on its tower, "
                                          "so the tower centre cannot be located")
                for index in circuits}

    def separation(pair):
        """Mean distance between the matching levels of two circuits."""
        levels = list(zip(circuits[pair[0]], circuits[pair[1]]))
        return sum(math.dist(a, b) for a, b in levels) / len(levels)

    first, second = max(combinations(circuits, 2), key=separation)
    spacings = [_phase_spacing(levels) for levels in circuits.values()]
    if None in spacings:
        return {index: _result("AMBIGUOUS", "the phase levels are not seen one above the "
                                            "other, so they cannot be matched between circuits")
                for index in circuits}

    ratio = separation((first, second)) / (sum(spacings) / len(spacings))
    evidence = {"circuits_used": len(circuits), "separation_ratio": round(ratio, 2)}
    if ratio < config.min_circuit_separation_ratio:
        return {index: _result("AMBIGUOUS", "every circuit detected on the tower is on the "
                                            "same side of it", evidence=evidence)
                for index in circuits}

    centres = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
               for a, b in zip(circuits[first], circuits[second])]
    results = {}
    for index, levels in circuits.items():
        bearing, spread, _ = _mean_bearing([_bearing(c, p) for c, p in zip(centres, levels)])
        found = evidence | {"spread_deg": round(spread, 1)}
        if spread > config.max_bearing_spread_deg:
            results[index] = _result(
                "AMBIGUOUS", f"its phase levels give bearings {spread:.0f} deg apart",
                evidence=found)
        else:
            results[index] = _result("ASSIGNED", "bearing from the tower centre",
                                     sector(bearing), round(bearing, 1), found)
    return results


def assign_circuits(tower_frame, phase_frame, telemetry, config):
    """One spatial assignment per circuit box, in the order of the phase record's boxes.

    `tower_frame` and `phase_frame` are the frame's records from the two detection
    passes and `telemetry` is its normalized record, or None. Each assignment also names
    the track of its circuit and of the tower it belongs to, where the passes tracked
    them.
    """
    tower_boxes = tower_frame.get("tower_boxes", [])
    tower_ids = tower_frame.get("tower_ids") or [None] * len(tower_boxes)
    boxes = phase_frame.get("circuit_boxes", [])
    circuit_ids = phase_frame.get("circuit_ids") or [None] * len(boxes)

    results = [None] * len(boxes)
    owners = [_tower_of(box, tower_boxes) for box in boxes]
    towers = {}
    for index, phases in enumerate(phase_frame.get("phase_keypoints", [])):
        if telemetry is None:
            results[index] = _result("UNKNOWN", "no telemetry for this frame")
            continue
        if any(score < config.kpt_conf for _, _, score in phases):
            results[index] = _result("UNKNOWN", "a phase keypoint is below the confidence "
                                                "threshold")
            continue
        if owners[index] is None:
            results[index] = _result("UNKNOWN", "it is not inside a detected tower")
            continue

        levels = [plane_point(x, y, telemetry, config.sensor_width_mm,
                              config.min_depression_deg)
                  for x, y, _ in sorted(phases, key=lambda phase: phase[1])]
        if None in levels:
            results[index] = _result("UNKNOWN", "no camera orientation for this frame, or "
                                                "the camera looks too flat to project it")
            continue
        towers.setdefault(owners[index], {})[index] = levels

    for circuits in towers.values():
        for index, result in _assign_tower(circuits, config).items():
            results[index] = result

    for index, result in enumerate(results):
        result["circuit_id"] = circuit_ids[index]
        result["tower_id"] = None if owners[index] is None else tower_ids[owners[index]]
    return results


def consolidate_tracks(assignments_by_frame, config):
    """Give every tracked circuit the one bearing its track agrees on, in place.

    A track is consolidated when at least `min_track_frames` of its frames were assigned
    and their bearings agree to `min_track_agreement`. Every frame of the track, assigned
    or not, then takes the circular mean of those bearings and its sector. What the frame
    measured on its own is kept under `evidence["frame"]`. Other tracks, and circuits
    without a track, keep their per-frame result.
    """
    tracks = {}
    for assignments in assignments_by_frame:
        for assignment in assignments:
            if assignment["circuit_id"] is not None:
                tracks.setdefault(assignment["circuit_id"], []).append(assignment)

    for track_id, members in tracks.items():
        bearings = [a["bearing_deg"] for a in members if a["status"] == "ASSIGNED"]
        if len(bearings) < config.min_track_frames:
            continue
        bearing, _, agreement = _mean_bearing(bearings)
        if agreement < config.min_track_agreement:
            continue
        for assignment in members:
            frame = {key: assignment[key]
                     for key in ("status", "quadrant", "bearing_deg", "reason")}
            assignment.update(
                status="ASSIGNED", quadrant=sector(bearing), bearing_deg=round(bearing, 1),
                reason=f"agreed bearing of {len(bearings)} frames of circuit track {track_id}",
                evidence={"track_frames": len(bearings),
                          "track_agreement": round(agreement, 3),
                          "frame": frame | assignment["evidence"]})
