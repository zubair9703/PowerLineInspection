"""Image assignment on a made-up tower: three phase levels, seen from the east and the west."""

import math

import pytest

from Inspection.Geolocation_Meta_Data_Extraction.geodesy import EARTH_R
from Inspection.Image_Assignment.assignment import (ABOVE_TOP_PHASE, assign_images,
                                                    compass_point, phase_levels)
from Inspection.Image_Assignment.inspection_json import build_inspection, validate_inspection
from Inspection.config import PipelineConfig

TOWER_LAT, TOWER_LON = 20.0, 85.0
WIDTH, HEIGHT = 4000, 3000
LEVELS = {"R": 46.0, "Y": 38.0, "B": 30.0}


def east_of_tower(metres):
    return TOWER_LON + math.degrees(metres / (EARTH_R * math.cos(math.radians(TOWER_LAT))))


def still(name, side, altitude, classes=("Insulator - Perfect",), telemetry=True):
    """A still taken 40 m east (side 1) or west (side -1) of the tower, looking at it level,
    its rangefinder hitting the tower 5 m to that side at the drone's own altitude."""
    record = None
    if telemetry:
        record = {
            "captured_at": "2026-03-28T16:26:07+05:30", "metadata_source": ["xmp", "exif"],
            "gps": {"latitude": TOWER_LAT, "longitude": east_of_tower(40 * side),
                    "altitude": altitude},
            "flight": {"altitude": altitude, "relative_altitude": altitude - 15,
                       "heading": 270 if side > 0 else 90, "pitch": 0.0, "roll": 0.0},
            "gimbal": {"yaw": 270 if side > 0 else 90, "pitch": 0.0, "roll": 0.0},
            "camera": {"width": WIDTH, "height": HEIGHT, "focal_length": 50.0},
            "rangefinder": {"distance": 35.0, "valid": True, "target_latitude": TOWER_LAT,
                            "target_longitude": east_of_tower(5 * side),
                            "target_altitude": altitude},
        }
    centre_box = [WIDTH / 2 - 50, HEIGHT / 2 - 50, WIDTH / 2 + 50, HEIGHT / 2 + 50]
    return {"image_path": f"image/RGB/{name}.JPG", "width": WIDTH, "height": HEIGHT,
            "telemetry": record,
            "detections": [{"class_name": name, "bbox": centre_box} for name in classes]}


def reference():
    """The tower seen looking north: picture-left is west, picture-right is east."""
    keypoints = lambda x: [[x, 300.0, 1.0], [x, 500.0, 1.0], [x, 700.0, 1.0]]  # R, Y, B
    return {
        "image_path": "Tower_image/RGB/tower.jpg", "width": 1920, "height": 1080,
        "tower_boxes": [[700.0, 100.0, 1200.0, 1000.0]], "tower_confidences": [0.9],
        "circuit_boxes": [[720.0, 250.0, 780.0, 750.0], [1120.0, 250.0, 1180.0, 750.0]],
        "circuit_confidences": [0.8, 0.85],
        "phase_keypoints": [keypoints(750.0), keypoints(1150.0)],
        "telemetry": {"captured_at": None, "metadata_source": ["djmd"],
                      "gps": {"latitude": TOWER_LAT - 0.001, "longitude": TOWER_LON,
                              "altitude": 80.0},
                      "flight": {"altitude": None, "relative_altitude": None,
                                 "heading": 0.0, "pitch": 0.0, "roll": 0.0},
                      "gimbal": {"yaw": 0.0, "pitch": -40.0, "roll": 0.0}},
    }


def stills_of_the_tower():
    stills = [still(f"{phase}_{'E' if side > 0 else 'W'}_{n}", side, altitude)
              for phase, altitude in LEVELS.items() for side in (1, -1) for n in (1, 2)]
    return stills + [
        still("peak_with_wire", 1, 55.0, classes=("Earthing Wire",)),
        still("peak_without_wire", 1, 55.0, classes=("Conductor - Perfect",)),
        still("body", -1, 20.0, classes=("Cotter pin", "Bird nest")),
        still("no_telemetry", 1, 38.0, telemetry=False),
    ]


def test_compass_points_cover_45_degrees_each():
    assert [compass_point(b) for b in (0, 22, 23, 206.4, 337.6, 359)] == \
        ["N", "N", "NE", "SW", "N", "N"]


def test_three_best_supported_heights_are_the_phases():
    heights = sorted([30.0, 30.2, 30.4, 38.0, 38.1, 38.3, 46.0, 46.2, 46.5, 55.0])
    levels, found = phase_levels(heights, ["R", "Y", "B"], PipelineConfig())
    assert levels == {"R": 46.2, "Y": 38.1, "B": 30.2}
    assert len(found) == 3                  # the single height at 55 m is not a level

    levels, found = phase_levels(heights[:6], ["R", "Y", "B"], PipelineConfig())
    assert levels is None and len(found) == 2


def test_every_still_goes_to_one_place_on_the_tower():
    stills = stills_of_the_tower()
    assignment = assign_images([reference()], stills, PipelineConfig())

    assert assignment["frame"]["sides"] == {"left": "W", "right": "E"}
    assert assignment["phase_levels"] == LEVELS
    by_name = {d["image_path"].split("/")[-1][:-4]: d for d in assignment["decisions"]}
    assert (by_name["R_E_1"]["circuit_ids"], by_name["R_E_1"]["phase"]) == (["Circuit_E"], "R")
    assert (by_name["B_W_2"]["circuit_ids"], by_name["B_W_2"]["phase"]) == (["Circuit_W"], "B")
    assert (by_name["peak_with_wire"]["collection"],
            by_name["peak_with_wire"]["earth_peak_id"]) == ("earth_peak", "EarthPeak_E")
    assert by_name["peak_without_wire"]["reason"] == ABOVE_TOP_PHASE
    assert (by_name["body"]["collection"], by_name["body"]["direction"]) == ("tower_body", "W")
    assert by_name["no_telemetry"]["reason"] == "no telemetry for this image"

    folder = "s3://bucket/RawDataset/Test/400KV_Tower_1_Site_A"
    document = build_inspection("TOWER_1-400KV-SITE_A-TEST", "400KV_Tower_1_Site_A",
                                "400KV Tower 1 Site A", stills, assignment, folder,
                                from_to="Substation A - Substation B")
    validate_inspection(document, [s["image_path"] for s in stills])
    tower = document["tower"]
    assert tower["s3_path"] == folder
    assert tower["from_to"] == "Substation A - Substation B"       # as it was given
    assert [c["circuit_id"] for c in tower["circuits"]] == ["Circuit_W", "Circuit_E"]
    assert [c["images_shared_with"] for c in tower["circuits"]] == [[], []]
    assert tower["summary"]["image_counts"] == {"phase": 12, "earth_peak": 1, "tower_body": 1,
                                                "unassigned": 2}
    assert tower["summary"]["detection_counts"]["components"]["insulator"] == 12
    peak = tower["earth_peaks"][1]
    assert (peak["earth_peak_id"], peak["keypoint"], peak["location"]["measured_by"]) == \
        ("EarthPeak_E", None, 1)
    assert peak["location"]["absolute_altitude_m"] == 55.0
    # cotter pins are in the document; a class it has no component for is left out
    body_image = tower["tower_body"]["directions"]["W"]["images"][0]
    found = {name: len(d) for name, d in body_image["component_detections"].items() if d}
    assert found == {"cotter_pin": 1}
    assert "cotter_pin_missing" not in tower["summary"]["missing_components"]


def test_a_still_whose_rangefinder_missed_is_judged_where_the_phases_hang():
    """Looking 30 degrees down from 40 m east, with the rangefinder hitting the ground
    behind the tower. The line of sight is at 27.9 m where the phases hang, 5 m from
    the axis, which is phase B (30 m); at the axis it is 3 m lower, below the phases."""
    missed = still("missed", 1, 48.1)
    missed["telemetry"]["gimbal"]["pitch"] = -30.0
    missed["telemetry"]["rangefinder"] |= {"distance": 90.0, "target_altitude": 3.0,
                                           "target_longitude": east_of_tower(-38)}
    assignment = assign_images([reference()], stills_of_the_tower() + [missed],
                               PipelineConfig())

    # The tower is located 0.3 m east of its axis, one more hit being on that side, so
    # the hits 5 m from the axis are 4.7 m from it on the east and 5.3 m on the west.
    assert assignment["hardware_reach_m"] == {"left": 5.3, "right": 4.7}
    [decision] = [d for d in assignment["decisions"] if d["image_path"].endswith("missed.JPG")]
    assert decision["evidence"]["rangefinder_hit_on_tower"] is None
    assert decision["evidence"]["aim_altitude_m"] == pytest.approx(27.9, abs=0.05)
    assert (decision["circuit_ids"], decision["phase"]) == (["Circuit_E"], "B")


def test_without_three_phase_levels_no_still_is_given_a_phase():
    stills = [s for s in stills_of_the_tower() if not s["image_path"].split("/")[-1].startswith("R")]
    assignment = assign_images([reference()], stills, PipelineConfig())

    assert assignment["phase_levels"] is None
    assert {d["collection"] for d in assignment["decisions"]} == {"unassigned"}


def test_a_tower_image_without_camera_yaw_cannot_be_the_reference():
    unusable = reference()
    unusable["telemetry"] = None
    with pytest.raises(ValueError, match="no gimbal yaw"):
        assign_images([unusable], stills_of_the_tower(), PipelineConfig())


def test_earth_peaks_located_on_the_reference_are_the_ones_in_the_document():
    stills = stills_of_the_tower()

    # Two peaks, one per side: the still goes to the one on the side it looks at.
    twin = reference() | {"earth_peak_source": "OpenAI vision model", "earth_peaks": [
        {"earth_peak_id": "EarthPeak_W", "x": 760.0, "y": 110.0, "direction": "W"},
        {"earth_peak_id": "EarthPeak_E", "x": 1140.0, "y": 112.0, "direction": "E"}]}
    assignment = assign_images([twin], stills, PipelineConfig())
    document = build_inspection("ID", "400KV_Tower_1_Site_A", "name", stills, assignment)
    validate_inspection(document, [s["image_path"] for s in stills])
    assert document["tower"]["from_to"] is None                     # none was given
    west, east = document["tower"]["earth_peaks"]
    assert (west["keypoint"], len(west["images"])) == \
        ({"x": 760.0, "y": 110.0, "confidence": None}, 0)
    assert (east["earth_peak_id"], east["keypoint_source"], len(east["images"])) == \
        ("EarthPeak_E", "OpenAI vision model", 1)
    assert east["images"][0]["image_id"] == "IMG_EP_E_001"

    # A single apex has no side, and every earth-peak still goes to it.
    single = reference() | {"earth_peak_source": "OpenAI vision model", "earth_peaks": [
        {"earth_peak_id": "EarthPeak", "x": 950.0, "y": 105.0, "direction": None}]}
    assignment = assign_images([single], stills, PipelineConfig())
    document = build_inspection("ID", "400KV_Tower_1_Site_A", "name", stills, assignment)
    [apex] = document["tower"]["earth_peaks"]
    assert (apex["earth_peak_id"], apex["side"], len(apex["images"])) == ("EarthPeak", None, 1)
    assert apex["images"][0]["image_id"] == "IMG_EP_001"


def test_two_circuits_on_one_side_share_the_images_of_that_side():
    """A tower with three circuits: one on the west, two on the east. A still shows a
    side of the tower, so the two eastern circuits are given the same images."""
    three = reference()
    three["circuit_boxes"].append([1040.0, 250.0, 1100.0, 750.0])       # a second one, east
    three["circuit_confidences"].append(0.7)
    three["phase_keypoints"].append([[1070.0, 300.0, 1.0], [1070.0, 500.0, 1.0], [1070.0, 700.0, 1.0]])
    stills = stills_of_the_tower()
    assignment = assign_images([three], stills, PipelineConfig())

    # From the picture's left to its right; the second on a side is numbered apart.
    assert [c["circuit_id"] for c in assignment["frame"]["circuits"]] == \
        ["Circuit_W", "Circuit_E", "Circuit_E_2"]
    by_name = {d["image_path"].split("/")[-1][:-4]: d for d in assignment["decisions"]}
    assert by_name["Y_E_1"]["circuit_ids"] == ["Circuit_E", "Circuit_E_2"]
    assert by_name["Y_W_1"]["circuit_ids"] == ["Circuit_W"]

    document = build_inspection("ID", "400KV_Tower_2_Site_A", "name", stills, assignment)
    validate_inspection(document, [s["image_path"] for s in stills])
    west, east, east_2 = document["tower"]["circuits"]
    assert (west["images_shared_with"], east["images_shared_with"], east_2["images_shared_with"]) == \
        ([], ["Circuit_E_2"], ["Circuit_E"])
    assert east["phases"]["Y"]["images"] == east_2["phases"]["Y"]["images"]     # the same images
    assert [image["image_id"] for image in east["phases"]["Y"]["images"]] == \
        ["IMG_C2_Y_001", "IMG_C2_Y_002"]
    assert east["phases"]["Y"]["keypoint"]["x"] != east_2["phases"]["Y"]["keypoint"]["x"]
    # A shared image is one image: the counts are those of the tower with two circuits.
    summary = document["tower"]["summary"]
    assert summary["circuit_count"] == 3
    assert summary["image_counts"] == {"phase": 12, "earth_peak": 1, "tower_body": 1,
                                       "unassigned": 2}
    assert summary["detection_counts"]["components"]["insulator"] == 12
