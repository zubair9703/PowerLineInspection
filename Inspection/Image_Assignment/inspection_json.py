"""The final inspection document, assembled from the image assignment, and its checks.

    inspection_id
    tower
    ├── tower_id, tower_name, s3_path, from_to, tower_location
    ├── tower_detection       the reference image: box, score and telemetry
    ├── summary               counts taken from what is actually in the document
    ├── circuits              every circuit of the tower, from the picture's left to right
    │   ├── images_shared_with  the other circuits on the same side of the tower
    │   └── phases R, Y, B    keypoint and images
    ├── earth_peaks           one per side of the tower: keypoint, location, images
    ├── tower_body
    │   └── directions        N, NE, E, SE, S, SW, W, NW, each with its images
    └── unassigned_images     the stills that could not be placed, each with its reason

Every still is placed exactly once. A still shows a side of the tower, and when two
circuits hang on that side nothing tells which of them it shows: both circuits then list
the same images, and name each other under `images_shared_with`. Such an image is still
one image: it has one id and is counted once.

An image entry carries its telemetry and its component
detections under every component, empty ones included; an unassigned image carries the
same, with the reason. Boxes are [x, y, width, height] in the image's own pixels. A
value that was not measured is null.
"""

import json
import statistics

from .assignment import (COMPASS, COMPONENT_KEYS, EARTH_PEAK, PHASE, PHASES, RANGEFINDER,
                         TOWER_BODY, UNASSIGNED, absolute_altitude)

COMPONENTS = sorted(COMPONENT_KEYS.values())
ID_PREFIX = {"arcing_horn": "AH", "conductor": "COND", "corona_ring": "CR",
             "earthing_wire": "EW", "insulator": "INS", "jumper_cable": "JC",
             "vibration_damper": "VD", "cotter_pin": "CP", "cotter_pin_missing": "CPM",
             "pg_clamp": "PGC"}
# A finding, not a part of the tower: finding none of it does not make a component missing.
FINDINGS = ("cotter_pin_missing",)
NORMAL_SUFFIX = " - Perfect"        # the component model's way of saying "no defect seen"
STILL_SOURCE = {"video_id": None, "frame_number": None, "timestamp": None}
NOT_LOCATED = "not located: earth-peak detection did not run on the tower reference image"


def _xywh(box):
    return [round(box[0], 1), round(box[1], 1), round(box[2] - box[0], 1),
            round(box[3] - box[1], 1)]


def telemetry_block(record):
    """The document's telemetry block from a telemetry record; None when there is none."""
    if record is None:
        return None
    gps, flight, gimbal = record["gps"], record["flight"], record["gimbal"]
    return {
        "captured_at": record.get("captured_at") or "",
        "metadata_source": ", ".join(record.get("metadata_source") or []),
        "location": {"latitude": gps["latitude"], "longitude": gps["longitude"],
                     "absolute_altitude_m": absolute_altitude(record),
                     "relative_altitude_m": flight["relative_altitude"]},
        "gimbal": {"yaw_deg": gimbal["yaw"], "pitch_deg": gimbal["pitch"],
                   "roll_deg": gimbal["roll"]},
        "flight": {"yaw_deg": flight["heading"], "pitch_deg": flight["pitch"],
                   "roll_deg": flight["roll"]},
    }


def _component_detections(detections, counters):
    """The component lists of one image, with ids numbered on from `counters`."""
    by_component = {component: [] for component in COMPONENTS}
    for detection in sorted(detections or [], key=lambda d: (d["class_name"], d["bbox"])):
        component = COMPONENT_KEYS.get(detection["class_name"])
        if component is None:
            continue        # a class the document has no component for
        counters[component] += 1
        normal = detection["class_name"].endswith(NORMAL_SUFFIX)
        by_component[component].append({
            "detection_id": f"{ID_PREFIX[component]}_{counters[component]:03d}",
            "confidence": detection.get("confidence"),
            "bbox": _xywh(detection["bbox"]),
            "status": "normal" if normal else "not_assessed",
            "defect": None,
        })
    return by_component


def _count_components(images):
    counts = dict.fromkeys(COMPONENTS, 0)
    for image in images:
        for component, detections in image["component_detections"].items():
            counts[component] += len(detections)
    return counts


def _collections(tower):
    """The images of every final collection: phases, earth peaks, tower body, unassigned."""
    # Circuits that share a side list the same images: each is taken once.
    phases = list({image["image_id"]: image for circuit in tower["circuits"]
                   for phase in circuit["phases"].values()
                   for image in phase["images"]}.values())
    peaks = [image for peak in tower["earth_peaks"] for image in peak["images"]]
    body = [image for direction in tower["tower_body"]["directions"].values()
            for image in direction["images"]]
    return {PHASE: phases, EARTH_PEAK: peaks, TOWER_BODY: body,
            UNASSIGNED: tower["unassigned_images"]}


def summarize(tower, detection_status):
    """The summary, counted from the document itself. Components are counted on the
    images that were placed on the tower, not on the unassigned ones."""
    collections = _collections(tower)
    placed = collections[PHASE] + collections[EARTH_PEAK] + collections[TOWER_BODY]
    counts = _count_components(placed)
    return {
        "circuit_count": len(tower["circuits"]),
        "component_detection_status": detection_status,
        "detection_counts": {"tower": int(bool(tower["tower_detection"]["bbox"])),
                             "circuit": len(tower["circuits"]), "components": counts},
        "missing_components": [c for c in COMPONENTS
                               if counts[c] == 0 and c not in FINDINGS],
        "image_counts": {name: len(images) for name, images in collections.items()},
    }


def build_inspection(inspection_id, tower_id, tower_name, stills, assignment, s3_path=None,
                     from_to=None):
    """The inspection document from the stills and their assignment.

    `s3_path` is the tower's dataset folder in S3, or None for a dataset that did not
    come from S3. `from_to` is the stretch of line the tower stands on, as it was given
    with the inspection's request, or None when none was given.

    Image and detection ids are numbered in the order of the document, so building it
    again gives the same ids.
    """
    reference, frame = assignment["reference"], assignment["frame"]
    by_path = {still["image_path"]: still for still in stills}
    counters = dict.fromkeys(COMPONENTS, 0)

    def entries(decisions, id_prefix):
        images = []
        for number, decision in enumerate(decisions, start=1):
            still = by_path[decision["image_path"]]
            images.append({
                "image_id": f"{id_prefix}_{number:03d}",
                "image_path": still["image_path"],
                "image_url": "",
                "image_width": still["width"],
                "image_height": still["height"],
                "distance_to_tower_m": decision.get("distance_to_tower_m"),
                "telemetry": telemetry_block(still["telemetry"]),
                "source": dict(STILL_SOURCE),
                "component_detections": _component_detections(still["detections"], counters),
            })
        return images

    def chosen(collection, **match):
        return [d for d in assignment["decisions"] if d["collection"] == collection
                and all(d[key] == value for key, value in match.items())]

    circuits, side_images = [], {}
    for number, circuit in enumerate(frame["circuits"], start=1):
        side = circuit["picture_side"]
        phases = {}
        for phase in PHASES:
            # The images of a side's phase are built once, with the first circuit of that
            # side, and listed by every circuit on it.
            if (side, phase) not in side_images:
                decisions = [d for d in chosen(PHASE, phase=phase)
                             if circuit["circuit_id"] in d["circuit_ids"]]
                side_images[side, phase] = entries(decisions, f"IMG_C{number}_{phase}")
            x, y, confidence = circuit["keypoints"][phase]
            phases[phase] = {
                "keypoint": {"x": round(x, 1), "y": round(y, 1), "confidence": confidence},
                "images": side_images[side, phase],
            }
        circuits.append({
            "circuit_id": circuit["circuit_id"],
            "images_shared_with": [other["circuit_id"] for other in frame["circuits"]
                                   if other["picture_side"] == side and other is not circuit],
            "circuit_detection": {"confidence": circuit["confidence"],
                                  "bbox": _xywh(circuit["box"])},
            "phases": phases,
        })

    earth_peaks = []
    for peak in frame["earth_peaks"]:
        decisions = chosen(EARTH_PEAK, earth_peak_id=peak["earth_peak_id"])
        hits = [d["evidence"]["rangefinder_hit_on_tower"] for d in decisions
                if d["evidence"]["aim_source"] == RANGEFINDER]

        def median(index, digits):
            return round(statistics.median(hit[index] for hit in hits), digits) if hits else None

        keypoint = peak["keypoint"] and {"x": peak["keypoint"]["x"],
                                         "y": peak["keypoint"]["y"], "confidence": None}
        source = reference.get("earth_peak_source")
        earth_peaks.append({
            "earth_peak_id": peak["earth_peak_id"],
            "side": peak["side"],
            "keypoint": keypoint,
            "keypoint_source": source if keypoint else NOT_LOCATED,
            "location": {
                "latitude": median(0, 7), "longitude": median(1, 7),
                "absolute_altitude_m": median(2, 2),
                "source": "median rangefinder hit of the earth-peak images (altitude in the "
                          "drone absolute datum)",
                "measured_by": len(hits),
            },
            "images": entries(decisions,
                              "IMG_" + peak["earth_peak_id"].replace("EarthPeak", "EP")),
        })

    directions = {direction: {"images": entries(chosen(TOWER_BODY, direction=direction),
                                                f"IMG_TB_{direction}")}
                  for direction in COMPASS}

    unassigned = chosen(UNASSIGNED)
    unassigned_images = [image | {"reason": decision["reason"]}
                         for image, decision in zip(entries(unassigned, "IMG_UN"), unassigned)]

    location = assignment["tower_location"] or {}
    tower = {
        "tower_id": tower_id,
        "tower_name": tower_name,
        "s3_path": s3_path,
        "from_to": from_to,
        "tower_location": {"latitude": location.get("latitude"),
                           "longitude": location.get("longitude"), "altitude_m": None},
        "tower_detection": {
            "confidence": frame["tower_confidence"],
            "bbox": _xywh(frame["tower_box"]),
            "image_path": reference["image_path"],
            "image_url": "",
            "image_width": reference["width"],
            "image_height": reference["height"],
            **STILL_SOURCE,
            "telemetry": telemetry_block(reference["telemetry"]),
        },
        "summary": None,
        "circuits": circuits,
        "earth_peaks": earth_peaks,
        "tower_body": {"directions": directions},
        "unassigned_images": unassigned_images,
    }
    has_all = all(still["detections"] is not None for still in stills)
    tower["summary"] = summarize(tower, "completed" if has_all else "incomplete")
    return {"inspection_id": inspection_id, "tower": tower}


def validate_inspection(document, still_paths):
    """Raise ValueError listing every way the document departs from its contract."""
    problems = []
    tower = document["tower"]
    if not document["inspection_id"] or not tower["tower_id"]:
        problems.append("inspection_id or tower_id is empty")

    circuit_ids = [circuit["circuit_id"] for circuit in tower["circuits"]]
    if len(circuit_ids) != len(set(circuit_ids)):
        problems.append(f"circuit ids are not unique: {circuit_ids}")
    for circuit in tower["circuits"]:
        if set(circuit["phases"]) != set(PHASES):
            problems.append(f"{circuit['circuit_id']}: phases are {sorted(circuit['phases'])}")
    if list(tower["tower_body"]["directions"]) != list(COMPASS):
        problems.append("tower_body does not hold the eight directions")

    image_ids, detection_ids, paths = [], [], []
    for images in _collections(tower).values():
        for image in images:
            where = image["image_id"]
            image_ids.append(where)
            paths.append(image["image_path"])
            if not image["image_width"] or not image["image_height"]:
                problems.append(f"{where}: image size missing")
            if set(image["component_detections"]) != set(COMPONENTS):
                problems.append(f"{where}: component keys differ from the components")
            for detections in image["component_detections"].values():
                for detection in detections:
                    detection_ids.append(detection["detection_id"])
                    x, y, width, height = detection["bbox"]
                    inside = (0 <= x and 0 <= y and width > 0 and height > 0
                              and x + width <= image["image_width"] + 0.1
                              and y + height <= image["image_height"] + 0.1)
                    if not inside:
                        problems.append(f"{where}: box of {detection['detection_id']} is "
                                        "outside the image")
    for image in tower["unassigned_images"]:
        if not image.get("reason"):
            problems.append(f"{image['image_id']}: unassigned without a reason")

    if len(image_ids) != len(set(image_ids)):
        problems.append("image ids are not unique")
    if len(detection_ids) != len(set(detection_ids)):
        problems.append("detection ids are not unique")
    if sorted(paths) != sorted(still_paths):
        missing = sorted(set(still_paths) - set(paths))
        twice = sorted({path for path in paths if paths.count(path) > 1})
        problems.append(f"every still must appear exactly once: missing {missing}, "
                        f"more than once {twice}")

    expected = summarize(tower, tower["summary"]["component_detection_status"])
    if tower["summary"] != expected:
        problems.append("summary does not match the document's contents")
    try:
        json.dumps(document)
    except (TypeError, ValueError) as error:
        problems.append(f"not JSON serialisable: {error}")
    if problems:
        raise ValueError("the inspection document is invalid:\n  " + "\n  ".join(problems))
