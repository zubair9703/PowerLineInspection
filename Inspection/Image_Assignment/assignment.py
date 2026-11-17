"""Which part of the tower each inspection still shows.

Every still goes to exactly one place: a phase (R, Y or B) of the circuits on one side of
the tower, an earth peak, a side of the tower body, or the unassigned images with the
reason.

The evidence is the still's telemetry, judged against one reference image of the tower:

- The reference image gives the tower, its circuits and their R/Y/B keypoints. Its gimbal
  yaw says which compass direction the picture's left and right are (yaw - 90 and
  yaw + 90), so a circuit is named by the side it hangs on: Circuit_SW, Circuit_NE.
  A tower can show more than one circuit on a side; they share the side's name and are
  numbered apart, Circuit_NE and Circuit_NE_2. The telemetry says which side of the
  tower a still looks at, not which of two circuits on that side, so such a still is
  given to both of them together.
- The tower stands where the stills' rangefinder hits gather.
- A still looks at the side of the tower its rangefinder hit lands on, when the hit is on
  the tower and clearly to one side; otherwise at the side the drone is on.
- The height it looks at is the altitude of its rangefinder hit. A still whose
  rangefinder missed the tower is judged by the line of sight through the image centre,
  at the distance from the tower's axis where the phases hang: the distance the other
  stills' rangefinder hits on that side landed at. The phases hang from the cross-arms,
  in front of the axis, and a camera looking down reads lower the further it is followed.
  On a side with no such hit, the height is taken where the line of sight passes closest
  to the axis.
- The phase levels are the three heights where insulators and corona rings, placed by the
  rangefinder, concentrate. A still aimed between them shows the nearest phase; aimed
  above the top one it shows the tower peak, and with an earthing wire on it an earth
  peak; aimed below the bottom one it shows the tower body, from the compass side the
  drone is on.
- The earth peaks are the ones located on the reference image, each with its keypoint: a
  single apex, or one peak per side of the tower. A still of an earth peak goes to the
  tower's only peak, or to the one on the side it looks at. When no peaks were located,
  the tower is taken to have one on each side, without keypoints.

This holds for a circuit whose phases hang in one line. A circuit whose phases form a
triangle is recognised, and its stills are left unassigned: telling its phases apart needs
their directions, which this module does not work out.

Nothing is guessed. A still whose evidence is missing or unclear stays unassigned.
"""

import math
import statistics

from ..Geolocation_Meta_Data_Extraction.camera import pixel_ray
from ..Geolocation_Meta_Data_Extraction.geodesy import (COMPASS, angle_diff_deg, bearing_deg,
                                                        compass_point, haversine_m,
                                                        point_along_ray,
                                                        range_to_vertical_line,
                                                        signed_axis_offset_m)

PHASES = ("R", "Y", "B")
LEFT, RIGHT = "left", "right"

# The component model's class names, and the component each one is in the inspection.
# The first seven are the components of the established inspection layout; cotter pins
# and PG clamps are the further classes the component model knows.
COMPONENT_KEYS = {
    "Arcing horns": "arcing_horn",
    "Conductor - Perfect": "conductor",
    "Coronary Ring": "corona_ring",
    "Earthing Wire": "earthing_wire",
    "Insulator - Perfect": "insulator",
    "Jumper Cable - Perfect": "jumper_cable",
    "Vibration Damper": "vibration_damper",
    "Cotter pin": "cotter_pin",
    "Cotter pin missing": "cotter_pin_missing",
    "PG clamp": "pg_clamp",
}
HARDWARE = ("corona_ring", "insulator")     # sit where a phase hangs from its cross-arm
EARTH_WIRE = "earthing_wire"

SAME_LINE, TRIANGULAR, UNRESOLVED = "same_line", "triangular", "unresolved"
PHASE, EARTH_PEAK, TOWER_BODY, UNASSIGNED = "phase", "earth_peak", "tower_body", "unassigned"
RANGEFINDER = "rangefinder"
CLOSEST_APPROACH = "closest approach to tower axis"
HARDWARE_DISTANCE = "line of sight at the phase hardware's distance from the tower axis"

ABOVE_TOP_PHASE = "aimed above the top phase level (tower peak / earth wire)"


# ---------------------------------------------------------------------- reference frame


def _centre(box):
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _configuration(keypoints, config):
    """Whether three phase keypoints hang in one line or form a triangle.

    Measured by how far the triangle they span is from flat: its height over its longest
    side, as a fraction of that side. Zero is a perfect line.
    """
    (x1, y1), (x2, y2), (x3, y3) = (point[:2] for point in keypoints)
    longest = max(math.dist((x1, y1), (x2, y2)), math.dist((x2, y2), (x3, y3)),
                  math.dist((x1, y1), (x3, y3)))
    if longest == 0:
        return UNRESOLVED
    area = abs((x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1)) / 2
    ratio = 2 * area / longest ** 2
    if ratio <= config.phase_line_max_ratio:
        return SAME_LINE
    return TRIANGULAR if ratio >= config.phase_triangle_min_ratio else UNRESOLVED


def _reference_earth_peaks(detected, sides):
    """The tower's earth peaks as {"earth_peak_id", "side", "keypoint"}.

    `detected` are the peaks located on the reference image, already named and given
    their sides. Without any, the tower is given one peak per picture side, which has no
    keypoint.
    """
    if detected:
        return [{"earth_peak_id": peak["earth_peak_id"], "side": peak["direction"],
                 "keypoint": {"x": peak["x"], "y": peak["y"]}} for peak in detected]
    return [{"earth_peak_id": f"EarthPeak_{sides[side]}", "side": sides[side],
             "keypoint": None} for side in (LEFT, RIGHT)]


def _earth_peak_on(earth_peaks, compass_side):
    """The earth peak a still looking at `compass_side` shows, or None."""
    if len(earth_peaks) == 1 and earth_peaks[0]["side"] is None:
        return earth_peaks[0]               # the tower's single apex
    return next((peak for peak in earth_peaks if peak["side"] == compass_side), None)


def reference_frame(reference, config):
    """The tower reference frame: every circuit of the tower, named by its compass side.

    `reference` holds the tower image's detections and telemetry record, and the earth
    peaks located on it where that ran. Returns the camera yaw, the tower box, the
    circuits from the picture's left to its right, each with its picture side, the earth
    peaks and the order of the phases from the top down. Raises ValueError when the image
    cannot serve as the reference.
    """
    name = reference["image_path"].rsplit("/", 1)[-1]
    telemetry = reference["telemetry"]
    yaw = telemetry["gimbal"]["yaw"] if telemetry else None
    if yaw is None:
        raise ValueError(f"tower reference {name} has no gimbal yaw, so the picture's sides "
                         "cannot be given compass directions")
    if not reference["tower_boxes"]:
        raise ValueError(f"no tower was detected on the tower reference {name}")

    def by_confidence(count, confidences):
        return sorted(range(count), key=lambda i: -(confidences[i] if confidences else 0))

    tower_index = by_confidence(len(reference["tower_boxes"]),
                                reference["tower_confidences"])[0]
    tower_box = reference["tower_boxes"][tower_index]
    tower_x = _centre(tower_box)[0]

    # Every circuit detected on the tower, from the picture's left to its right. Those on
    # one side of the tower's centre share that side's compass name; a second and a third
    # are numbered apart, as Circuit_NE_2.
    circuits, named = [], {}
    confidences = reference["circuit_confidences"]
    boxes = reference["circuit_boxes"]
    for index in sorted(range(len(boxes)), key=lambda i: _centre(boxes[i])[0]):
        box = boxes[index]
        x, y = _centre(box)
        if not (tower_box[0] <= x <= tower_box[2] and tower_box[1] <= y <= tower_box[3]):
            continue
        side = LEFT if x < tower_x else RIGHT
        bearing = (yaw - 90 if side == LEFT else yaw + 90) % 360
        keypoints = reference["phase_keypoints"][index]
        side_name = f"Circuit_{compass_point(bearing)}"
        named[side_name] = named.get(side_name, 0) + 1
        circuits.append({
            "circuit_id": side_name if named[side_name] == 1 else f"{side_name}_{named[side_name]}",
            "picture_side": side,
            "bearing_deg": round(bearing, 1),
            "box": box,
            "confidence": confidences[index] if confidences else None,
            "keypoints": dict(zip(PHASES, keypoints)),
            "configuration": _configuration(keypoints, config),
        })
    if not circuits:
        raise ValueError(f"no circuit was detected on the tower in the tower reference {name}")

    orders = {tuple(sorted(PHASES, key=lambda phase: circuit["keypoints"][phase][1]))
              for circuit in circuits if circuit["configuration"] == SAME_LINE}
    if len(orders) > 1:
        raise ValueError(f"the circuits of the tower reference {name} disagree on the "
                         f"order of their phases from the top down: {sorted(orders)}")
    sides = {side: compass_point(yaw - 90 if side == LEFT else yaw + 90)
             for side in (LEFT, RIGHT)}
    return {
        "yaw": yaw,
        "tower_box": tower_box,
        "tower_confidence": (reference["tower_confidences"][tower_index]
                             if reference["tower_confidences"] else None),
        "circuits": circuits,
        "sides": sides,
        "earth_peaks": _reference_earth_peaks(reference.get("earth_peaks"), sides),
        "phase_order": list(orders.pop()) if orders else None,
    }


# ------------------------------------------------------------------------ still evidence


def absolute_altitude(record):
    """The drone's absolute altitude: the aircraft's own value, or else the position fix's."""
    altitude = record["flight"]["altitude"]
    return altitude if altitude is not None else record["gps"]["altitude"]


def pose_problem(record):
    """Why a still cannot be projected at all, or None when it can."""
    gps, gimbal, camera = record["gps"], record["gimbal"], record["camera"]
    needed = (gps["latitude"], gps["longitude"], absolute_altitude(record), gimbal["yaw"],
              gimbal["pitch"], gimbal["roll"], camera["width"], camera["height"],
              camera["focal_length"])
    return "camera pose incomplete" if any(value is None for value in needed) else None


def rangefinder_hit(record, config):
    """(lat, lon, altitude) of a usable rangefinder hit, or None.

    Usable means the rangefinder reports a valid reading with a real coordinate, close
    enough to be the tower. The altitude is None when the camera did not record one.
    """
    finder = record["rangefinder"]
    lat, lon = finder.get("target_latitude"), finder.get("target_longitude")
    distance = finder["distance"]
    if not finder["valid"] or lat is None or lon is None or distance is None:
        return None
    if (lat == 0 and lon == 0) or distance >= config.max_lrf_distance_m:
        return None
    return lat, lon, finder.get("target_altitude")


def locate_tower(stills, config):
    """The tower's position: the centre of the stills' rangefinder hits, or None.

    Hits further than the cluster radius from their median are aimed past the tower and
    are left out. Fewer hits than the minimum give no location.
    """
    hits = [hit[:2] for hit in (rangefinder_hit(still["telemetry"], config)
                                for still in stills if still["telemetry"]) if hit]
    if len(hits) < config.tower_cluster_min_points:
        return None
    median_lat = statistics.median(lat for lat, _ in hits)
    median_lon = statistics.median(lon for _, lon in hits)
    cluster = [(lat, lon) for lat, lon in hits
               if haversine_m(median_lat, median_lon, lat, lon) <= config.tower_cluster_radius_m]
    if len(cluster) < config.tower_cluster_min_points:
        return None
    lat = statistics.fmean(lat for lat, _ in cluster)
    lon = statistics.fmean(lon for _, lon in cluster)
    spread = statistics.median(haversine_m(lat, lon, a, b) for a, b in cluster)
    return {"latitude": round(lat, 7), "longitude": round(lon, 7),
            "method": "centre of the stills' rangefinder hits", "hits": len(cluster),
            "spread_m": round(spread, 1)}


def _hit_on_tower(record, location, config):
    """The still's rangefinder hit when it lands on this tower, else None."""
    hit = rangefinder_hit(record, config)
    if hit is None:
        return None
    distance = haversine_m(location["latitude"], location["longitude"], hit[0], hit[1])
    return hit if distance <= config.tower_radius_m else None


def hardware_heights(stills, location, yaw, config):
    """Altitudes of the insulators and corona rings the rangefinder places on the tower.

    A detection lies along the ray through its centre, at the still's rangefinder
    distance. Only stills whose rangefinder hit the tower are used, and only detections
    that land on the tower and off its axis.
    """
    heights = []
    for still in stills:
        record = still["telemetry"]
        if not record or not still["detections"] or pose_problem(record):
            continue
        if _hit_on_tower(record, location, config) is None:
            continue
        gps = record["gps"]
        for detection in still["detections"]:
            if COMPONENT_KEYS.get(detection["class_name"]) not in HARDWARE:
                continue
            ray = pixel_ray(*_centre(detection["bbox"]), record, config.sensor_width_mm)
            lat, lon, alt = point_along_ray(gps["latitude"], gps["longitude"],
                                            absolute_altitude(record), ray,
                                            record["rangefinder"]["distance"])
            on_tower = haversine_m(location["latitude"], location["longitude"], lat,
                                   lon) <= config.tower_radius_m
            offset = signed_axis_offset_m(location["latitude"], location["longitude"], yaw,
                                          lat, lon)
            if on_tower and abs(offset) >= config.side_min_m:
                heights.append(alt)
    return sorted(heights)


def phase_levels(heights, phase_order, config):
    """({phase: altitude} or None, the levels found) from the hardware heights.

    Every height counts the heights within the band window of it. The best-supported
    ones that keep the minimum separation from each other are levels; the three with
    most support are the phases, named from the top down in `phase_order`. A level with
    less support, such as the earth-wire peak, is left out. With fewer than three levels
    the phases cannot be told apart, and none is returned.
    """
    support = {h: sum(abs(other - h) <= config.band_window_m for other in heights)
               for h in heights}
    levels = []     # (support, altitude)
    for h in sorted(heights, key=lambda h: (-support[h], h)):
        if support[h] < config.min_band_points:
            break
        if all(abs(h - other) >= config.min_band_separation_m for _, other in levels):
            members = [other for other in heights if abs(other - h) <= config.band_window_m]
            levels.append((support[h], round(statistics.median(members), 2)))
    found = [{"altitude_m": altitude, "observations": count} for count, altitude in levels]
    if len(levels) < len(PHASES) or phase_order is None:
        return None, found
    top_down = sorted((altitude for _, altitude in levels[:len(PHASES)]), reverse=True)
    return dict(zip(phase_order, top_down)), found


def hardware_reach(stills, location, yaw, levels, config):
    """{picture side: metres} from the tower's axis to where its phases hang.

    The median distance from the axis of the rangefinder hits that landed on that side
    of the tower at the height of the phases. A side without such a hit is left out.
    """
    tower_lat, tower_lon = location["latitude"], location["longitude"]
    bottom = min(levels.values()) - config.band_half_width_m
    top = max(levels.values()) + config.band_half_width_m
    distances = {LEFT: [], RIGHT: []}
    for still in stills:
        hit = still["telemetry"] and _hit_on_tower(still["telemetry"], location, config)
        if not hit or hit[2] is None or not bottom <= hit[2] <= top:
            continue
        offset = signed_axis_offset_m(tower_lat, tower_lon, yaw, hit[0], hit[1])
        if abs(offset) >= config.side_min_m:
            distances[LEFT if offset < 0 else RIGHT].append(
                haversine_m(tower_lat, tower_lon, hit[0], hit[1]))
    return {side: statistics.median(values) for side, values in distances.items() if values}


# --------------------------------------------------------------------------- assignment


def _decide(still, frame, location, levels, levels_found, reach, config):
    """Where one still goes, as (collection, details, evidence).

    `reach` is how far from the tower's axis the phases hang on each picture side.
    """
    record, details, evidence = still["telemetry"], {}, {}

    def unassigned(reason):
        return UNASSIGNED, details | {"reason": reason}, evidence

    if record is None:
        return unassigned("no telemetry for this image")
    problem = pose_problem(record)
    if problem:
        return unassigned(problem)
    if still["detections"] is None:
        return unassigned("component detection has not run on this image")
    if location is None:
        return unassigned("tower location could not be established: fewer than "
                          f"{config.tower_cluster_min_points} rangefinder hits on one spot")

    tower_lat, tower_lon = location["latitude"], location["longitude"]
    gps, gimbal = record["gps"], record["gimbal"]
    drone_alt = absolute_altitude(record)
    hit = _hit_on_tower(record, location, config)
    drone_distance = haversine_m(gps["latitude"], gps["longitude"], tower_lat, tower_lon)
    evidence.update({
        "drone": {"latitude": gps["latitude"], "longitude": gps["longitude"],
                  "absolute_altitude_m": drone_alt,
                  "distance_to_tower_m": round(drone_distance, 1),
                  "bearing_from_tower_deg": round(bearing_deg(
                      tower_lat, tower_lon, gps["latitude"], gps["longitude"]), 1)},
        "gimbal": dict(gimbal),
        "flight": {key: record["flight"][key] for key in ("heading", "pitch", "roll")},
        "rangefinder_hit_on_tower": hit,
    })

    # The side of the reference axis the still looks at.
    side = side_evidence = None
    if hit is not None:
        offset = signed_axis_offset_m(tower_lat, tower_lon, frame["yaw"], hit[0], hit[1])
        if abs(offset) >= config.side_min_m:
            side, side_evidence = (LEFT if offset < 0 else RIGHT), "rangefinder aim point"
    if side is None:
        offset = signed_axis_offset_m(tower_lat, tower_lon, frame["yaw"], gps["latitude"],
                                      gps["longitude"])
        if abs(offset) >= config.side_min_m:
            side, side_evidence = (LEFT if offset < 0 else RIGHT), "drone position"
    if side is None:
        return unassigned("drone above the line, circuit side unclear")
    evidence.update({"picture_side": side, "compass_side": frame["sides"][side],
                     "side_evidence": side_evidence, "axis_offset_m": round(offset, 1)})

    # The point the camera is aimed at.
    if hit is not None and hit[2] is not None:
        aim_alt, aim_source = hit[2], RANGEFINDER
        aim_distance = haversine_m(tower_lat, tower_lon, hit[0], hit[1])
        distance_to_tower = record["rangefinder"]["distance"]
    else:
        # No rangefinder altitude: follow the line of sight through the image centre to
        # where the phases hang on this side, or to the tower's axis when that is unknown.
        centre = pixel_ray(record["camera"]["width"] / 2, record["camera"]["height"] / 2,
                           record, config.sensor_width_mm)
        side_reach = reach.get(side, 0.0)
        range_m = range_to_vertical_line(gps["latitude"], gps["longitude"], centre,
                                         tower_lat, tower_lon, side_reach)
        if range_m is None or range_m <= 0:
            return unassigned("camera facing away from the tower")
        lat, lon, aim_alt = point_along_ray(gps["latitude"], gps["longitude"], drone_alt,
                                            centre, range_m)
        aim_source = HARDWARE_DISTANCE if side_reach else CLOSEST_APPROACH
        evidence["hardware_reach_m"] = round(side_reach, 1) if side_reach else None
        aim_distance = haversine_m(tower_lat, tower_lon, lat, lon)
        distance_to_tower = round(drone_distance, 1)
    evidence.update({"aim_altitude_m": round(aim_alt, 2), "aim_source": aim_source,
                     "aim_distance_from_tower_m": round(aim_distance, 1)})
    details["distance_to_tower_m"] = distance_to_tower
    if aim_distance > config.tower_radius_m:
        return unassigned("camera not aimed at this tower")

    # The circuits on the side the still looks at. With two of them there, the still
    # belongs to both: nothing in its telemetry tells them apart.
    circuits = [circuit for circuit in frame["circuits"] if circuit["picture_side"] == side]
    if not circuits:
        return unassigned(f"no circuit detected on the {frame['sides'][side]} side of the "
                          "tower reference")
    configurations = {circuit["configuration"] for circuit in circuits}
    evidence["circuit_configurations"] = sorted(configurations)
    if TRIANGULAR in configurations:
        return unassigned("the circuit's phases form a triangle: telling them apart by "
                          "direction is not available")
    if UNRESOLVED in configurations:
        return unassigned("the circuit's phase configuration is unresolved")
    if levels is None:
        return unassigned(f"phase levels could not be established: {len(levels_found)} of "
                          f"{len(PHASES)} found in the stills' hardware heights")

    top, bottom = max(levels.values()), min(levels.values())
    if aim_alt > top + config.band_half_width_m:
        wires = sum(COMPONENT_KEYS.get(d["class_name"]) == EARTH_WIRE
                    for d in still["detections"])
        evidence["earthing_wire_detections"] = wires
        if not wires:
            return unassigned(ABOVE_TOP_PHASE)
        peak = _earth_peak_on(frame["earth_peaks"], frame["sides"][side])
        if peak is None:
            return unassigned(f"no earth peak was located on the {frame['sides'][side]} "
                              "side of the tower reference")
        return EARTH_PEAK, details | {"earth_peak_id": peak["earth_peak_id"]}, evidence

    if aim_alt < bottom - config.band_half_width_m:
        if drone_distance < config.side_min_m:
            return unassigned("drone above the tower, viewing direction unclear")
        to_tower = bearing_deg(gps["latitude"], gps["longitude"], tower_lat, tower_lon)
        off_axis = angle_diff_deg(gimbal["yaw"], to_tower)
        evidence["off_axis_deg"] = round(off_axis, 1)
        if off_axis > config.max_off_axis_deg:
            return unassigned("aimed below the bottom phase level, camera not pointed at "
                              "the tower")
        direction = compass_point(to_tower + 180)       # the side the drone looks from
        return TOWER_BODY, details | {"direction": direction}, evidence

    phase = min(levels, key=lambda name: abs(levels[name] - aim_alt))
    circuit_ids = [circuit["circuit_id"] for circuit in circuits]
    return PHASE, details | {"circuit_ids": circuit_ids, "phase": phase}, evidence


def select_reference(references, config):
    """(reference, its frame): the first tower image that can serve as the reference.

    Raises ValueError saying why none can.
    """
    reasons = []
    for reference in references:
        try:
            return reference, reference_frame(reference, config)
        except ValueError as exc:
            reasons.append(str(exc))
    raise ValueError("no tower reference image: " + ("; ".join(reasons) or
                     "the inspection has no image of the tower with detections"))


def assign_images(references, stills, config):
    """Assign every still, in the order of their paths.

    `references` are the images of the tower with their detections and telemetry
    records; the first usable one becomes the reference. Each still is a dict of
    `image_path`, `width`, `height`, `telemetry` (its record, or None) and `detections`
    (its component detections, or None when none were made).

    Returns the reference and its frame, the tower location, the phase levels, how far
    from the tower's axis the phases hang on each picture side, and one decision per still:
    its `collection` and what goes with it (`circuit_ids`, the circuits of the side it
    looks at, and `phase`,
    the `earth_peak_id`, the tower body's `direction`, or the `reason` it stays
    unassigned), with the evidence the decision was taken on. Raises ValueError when no
    image can serve as the reference.
    """
    reference, frame = select_reference(references, config)
    stills = sorted(stills, key=lambda still: still["image_path"])
    location = locate_tower(stills, config)

    levels, levels_found, reach = None, [], {}
    if location is not None:
        heights = hardware_heights(stills, location, frame["yaw"], config)
        levels, levels_found = phase_levels(heights, frame["phase_order"], config)
    if levels is not None:
        reach = hardware_reach(stills, location, frame["yaw"], levels, config)

    decisions = []
    for still in stills:
        collection, details, evidence = _decide(still, frame, location, levels,
                                                levels_found, reach, config)
        decisions.append({"image_path": still["image_path"], "collection": collection,
                          **details, "evidence": evidence})
    return {"reference": reference, "frame": frame, "tower_location": location,
            "phase_levels": levels, "levels_found": levels_found,
            "hardware_reach_m": {side: round(metres, 1) for side, metres in reach.items()},
            "decisions": decisions}
