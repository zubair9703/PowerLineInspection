"""The inspection report on a made-up tower: two circuits, an earth peak, one photo each."""

import json
import re
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader

import settings
from Inspection.Inspection_Report.report import (PDF_CREATOR, build_report, component_conditions,
                                                 create_report, find_issues, load_severity,
                                                 report_components, report_groups, set_flags)

REPORT_DIR = Path(__file__).parent.parent / "input/report"
COMPONENTS = ("arcing_horn", "conductor", "corona_ring", "cotter_pin", "cotter_pin_missing",
              "earthing_wire", "insulator", "jumper_cable", "pg_clamp", "vibration_damper")
FOLDER = "s3://bucket/Region/400KV_Tower_9"


def image(name, **found):
    """An image entry of the document with `found` components, as component=count."""
    detections = {component: [] for component in COMPONENTS}
    for component, count in found.items():
        detections[component] = [
            {"detection_id": f"{component}_{n}", "confidence": None,
             "bbox": [100 + 150 * n, 200, 80, 60], "status": "not_assessed", "defect": None}
            for n in range(count)]
    return {"image_id": f"IMG_{name}", "image_path": f"{FOLDER}/image/RGB/{name}.JPG",
            "image_url": "", "image_width": 1200, "image_height": 900,
            "distance_to_tower_m": 22.24,
            "telemetry": {"captured_at": "2026-03-28T16:03:34+05:30"},
            "component_detections": detections}


def phases(r, y, b):
    return {phase: {"keypoint": {"x": 0, "y": 300 + 150 * n, "confidence": 1.0}, "images": images}
            for n, (phase, images) in enumerate(zip("RYB", (r, y, b)))}


def document():
    west = phases([image("W_R_1", insulator=2, cotter_pin_missing=1)],      # no pin seen
                  [image("W_Y_1", cotter_pin=1, cotter_pin_missing=1)],     # a pin is seen
                  [image("W_B_1", conductor=1)])
    east = phases([image("E_R_1", cotter_pin=2, cotter_pin_missing=3)],     # three issues
                  [], [image("E_B_1")])
    for circuit, x in ((west, 760), (east, 1150)):
        for entry in circuit.values():
            entry["keypoint"]["x"] = x
    return {"inspection_id": "TOWER_9-400KV-REGION", "tower": {
        "tower_id": "400KV_Tower_9", "tower_name": "400KV Tower 9", "s3_path": FOLDER,
        "from_to": "Substation A - Substation B",
        "tower_location": {"latitude": 20.80535, "longitude": 85.2851686, "altitude_m": None},
        "tower_detection": {"confidence": 0.9, "bbox": [700, 100, 500, 900],
                            "image_path": f"{FOLDER}/Tower_image/RGB/tower.jpg",
                            "telemetry": {"captured_at": ""}},
        "circuits": [
            {"circuit_id": "Circuit_W", "circuit_detection": {"bbox": [730, 250, 60, 500]},
             "phases": west},
            {"circuit_id": "Circuit_E", "circuit_detection": {"bbox": [1120, 250, 60, 500]},
             "phases": east}],
        "earth_peaks": [
            {"earth_peak_id": "EarthPeak_W", "side": "W", "keypoint": {"x": 800, "y": 120},
             "images": [image("EP_W_1", earthing_wire=1)]},
            {"earth_peak_id": "EarthPeak_E", "side": "E", "keypoint": None, "images": []}],
        "tower_body": {"directions": {"N": {"images": [image("BODY_1", insulator=1)]}}},
        "unassigned_images": [image("UNASSIGNED_1") | {"reason": "not aimed at the tower"}]}}


def write_photos(folder, inspection):
    """A file for every image of the document; returns the document's paths to them."""
    tower = inspection["tower"]
    entries = [image for circuit in tower["circuits"] for entry in circuit["phases"].values()
               for image in entry["images"]]
    entries += [image for peak in tower["earth_peaks"] for image in peak["images"]]
    photos = {}
    for path, size in ([(tower["tower_detection"]["image_path"], (1920, 1080))]
                       + [(entry["image_path"], (1200, 900)) for entry in entries]):
        file = folder / Path(path).name
        Image.new("RGB", size, (90, 110, 90)).save(file)
        photos[path] = str(file)
    return photos


@pytest.fixture
def groups():
    severity = load_severity(REPORT_DIR)
    groups = report_groups(document()["tower"])
    find_issues(groups, severity)
    set_flags(groups, severity)
    return {group["key"]: group for group in groups}


def test_groups_are_the_phases_and_the_earth_peaks(groups):
    assert list(groups) == ["Circuit_W R", "Circuit_W Y", "Circuit_W B", "Circuit_E R",
                            "Circuit_E Y", "Circuit_E B", "EarthPeak_W", "EarthPeak_E"]
    assert groups["Circuit_W R"]["title"] == "Circuit W - Phase R"
    assert groups["EarthPeak_W"]["title"] == "Earth peak - W side"


def test_issues_are_numbered_and_a_phase_is_flagged_by_the_rule(groups):
    issues = [issue for group in groups.values() for issue in group["issues"]]
    assert sorted(issue["number"] for issue in issues) == [1, 2, 3, 4, 5]
    assert {issue["severity"] for issue in issues} == {"Critical"}
    assert groups["Circuit_W R"]["flag"] == "Critical"      # a missing pin, no pin seen
    assert groups["Circuit_W Y"]["flag"] is None            # a pin is seen there
    assert groups["Circuit_E R"]["flag"] == "Critical"      # more than two issues
    assert groups["Circuit_W B"]["badge"] == "ok"
    assert groups["EarthPeak_E"]["badge"] == "not inspected"


def test_a_defect_is_shown_on_the_row_of_its_component(groups):
    severity = load_severity(REPORT_DIR)
    components, alone = report_components(list(groups.values()), severity)
    assert "cotter_pin_missing" not in components and alone == []
    rows = {row["component"]: row for row in component_conditions(
        groups["Circuit_E R"], components, alone, severity)}
    assert rows["Cotter pin"] == {"component": "Cotter pin", "seen": 2, "condition": "DEFECT",
                                  "notes": ["3 missing"]}
    assert rows["PG clamp"]["condition"] is None           # not on this phase's images


def test_a_defect_class_that_is_not_mapped_stops_the_report():
    inspection = document()
    first = inspection["tower"]["circuits"][0]["phases"]["R"]["images"][0]
    first["component_detections"]["insulator_broken"] = []
    with pytest.raises(ValueError, match="insulator_broken"):
        find_issues(report_groups(inspection["tower"]), load_severity(REPORT_DIR))


def test_the_pages_are_for_the_reader(tmp_path):
    inspection = document()
    html_path, pages, issues = build_report(inspection, write_photos(tmp_path, inspection),
                                            REPORT_DIR, tmp_path / "work")
    html = html_path.read_text()
    text = re.sub(r"<[^>]+>", " ", html.split("</style>", 1)[1])

    # cover, tower, summary, legend, index; 8 groups and their 6 images; findings, conclusion
    assert (pages, issues) == (5 + 8 + 6 + 2, 5)
    assert len(re.findall(r'<section class="page"', html)) == pages
    assert "BODY_1" not in html and "UNASSIGNED_1" not in html      # not part of the report
    assert "Inspection date 28 Mar 2026" in " ".join(text.split())  # from the photos
    assert "400 kV Tower 9" in text and "not available" in text     # no altitude given
    # The stretch of line given with the inspection: on the cover and the tower page.
    assert " ".join(text.split()).count("From – To Substation A - Substation B") == 2
    assert not re.search(r"detections?\b|confiden|not_assessed", text, re.IGNORECASE)
    assert not re.search(r"IMG_|Circuit_|EarthPeak_|TOWER_9-400KV", text)
    assert text.count("400KV_Tower_9") == 1                         # the tower id: cover only
    assert "No component could be identified in this image." in text
    # A component that was not seen is left out, on every page.
    assert not re.search(r"not seen", text, re.IGNORECASE)
    assert "PG clamp" not in text and "<td>Jumper cable</td>" not in html
    # The earthing wire is on the earth peak only: its row of the findings table, the last
    # table that lists it, is shown with the cells of the phases left empty.
    row = re.findall(r"<tr><td>Earthing wire</td>(.*?)</tr>", html)[-1]
    assert row.count('<td class=""></td>') == 7 and row.count(">NO<") == 1


def test_a_photo_without_a_file_stops_the_report(tmp_path):
    inspection = document()
    photos = write_photos(tmp_path, inspection)
    del photos[f"{FOLDER}/image/RGB/W_B_1.JPG"]
    with pytest.raises(ValueError, match="W_B_1.JPG"):
        build_report(inspection, photos, REPORT_DIR, tmp_path / "work")


@pytest.mark.skipif(not settings.CHROME_PATH, reason="no Chrome to print the report with")
def test_the_pdf_has_every_page_and_names_the_report_as_its_creator(tmp_path):
    inspection = document()
    pdf_path = tmp_path / "report.pdf"
    result = create_report(inspection, write_photos(tmp_path, inspection), REPORT_DIR,
                           tmp_path / "work", pdf_path, settings.CHROME_PATH)
    pdf = PdfReader(pdf_path)
    assert len(pdf.pages) == result["pages"] == 21
    assert pdf.metadata.title == "400 kV Tower 9 – Inspection report"
    assert pdf.metadata.creator == PDF_CREATOR


def test_a_document_without_from_to_says_so_and_guesses_nothing(tmp_path):
    none_given, from_before_the_field = document(), document()
    none_given["tower"]["from_to"] = None
    del from_before_the_field["tower"]["from_to"]
    for inspection in (none_given, from_before_the_field):
        html = build_report(inspection, write_photos(tmp_path, inspection), REPORT_DIR,
                            tmp_path / "work")[0].read_text()
        assert html.count("<td>From – To</td><td>not available</td>") == 2


def test_two_circuits_that_share_their_images_are_reported_together(tmp_path):
    """The east side carries two circuits, which list the same images in the document."""
    inspection = document()
    tower = inspection["tower"]
    east = tower["circuits"][1]
    second = {"circuit_id": "Circuit_E_2", "images_shared_with": ["Circuit_E"],
              "circuit_detection": {"bbox": [1040, 250, 60, 500]},
              "phases": {phase: {"keypoint": entry["keypoint"] | {"x": 1070}, "images": entry["images"]}
                         for phase, entry in east["phases"].items()}}
    east["images_shared_with"] = ["Circuit_E_2"]
    tower["circuits"][0]["images_shared_with"] = []
    tower["circuits"].append(second)

    groups = report_groups(tower)
    assert [group["title"] for group in groups][3:6] == [
        "Circuit E and Circuit E 2 - Phase R", "Circuit E and Circuit E 2 - Phase Y",
        "Circuit E and Circuit E 2 - Phase B"]
    assert len(groups) == 8 and len(groups[3]["points"]) == 2       # one marker per circuit

    html_path, pages, issues = build_report(inspection, write_photos(tmp_path, inspection),
                                            REPORT_DIR, tmp_path / "work")
    text = " ".join(re.sub(r"<[^>]+>", " ", html_path.read_text().split("</style>", 1)[1]).split())
    assert (pages, issues) == (21, 5)               # every image once, as with two circuits
    assert "Circuits 3 (Circuit W, Circuit E, Circuit E 2)" in text
