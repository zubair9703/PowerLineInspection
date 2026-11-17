"""The client's inspection report of one tower, as a PDF, from its inspection document.

The report covers the circuit phases and the earth peaks. Each of them is a **group**: it
gets a summary page, followed by one page per image. The images of the tower body and the
unassigned images are not part of the report.

Two circuits on one side of the tower share their images, as the document says under
`images_shared_with`. They are reported together: one group per phase, named after both
circuits, with a marker for each of them on the tower diagram.

    cover, tower structure, summary, severity legend, issue index,
    then each group with its images, findings of the tower, conclusion

What the report says about severity comes from two files of the report folder
(`input/report/`):

- `defect_severity.json`, the severity table: a list of `{"defects", "severity"}`, the
  severity being Critical, Major or Minor;
- `defect_classes.yaml`, which maps a component class of the document to an entry of that
  table. A finding of a mapped class is an **issue**. Classes that are not mapped are
  ordinary components: they are counted, and have no severity.

The logos in the folder's `logos/` are shown in every page header, in name order.

The report is read by line engineers. It shows no identifier of the document except the
tower's, on the cover, and the photos' file names. A value the document does not hold is
shown as "not available" or "—", never worked out. The document itself is not changed.

Pillow draws the pictures, Jinja2 fills the page template, headless Chrome prints the
pages to PDF, and pypdf sets the PDF's creator.
"""

import datetime as dt
import json
import re
import shutil
import subprocess
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from PIL import Image
from pypdf import PdfReader, PdfWriter

from . import drawing

SEVERITIES = ("Critical", "Major", "Minor")         # most severe first
SEVERITY_SYMBOLS = {"Critical": "✕", "Major": "!!", "Minor": "!"}
DEFECT_SUFFIXES = ("_missing", "_damaged", "_broken", "_corroded", "_fault", "_loose",
                   "_detached")
PHASES = ("R", "Y", "B")
# A component's condition on a group. One that is not on the group's images has none:
# it is left out of the group's page, and its cell of the findings table stays empty.
DEFECT, NORMAL = "DEFECT", "NORMAL"
CONDITION_COLOURS = {DEFECT: "#d63a2f", NORMAL: "#2e9d57"}
FOUND_A_DEFECT = {DEFECT: "YES", NORMAL: "NO", None: ""}

DISPLAY_NAMES = {"pg_clamp": "PG clamp"}
DATE_FORMAT = "%d %b %Y"
NOT_AVAILABLE = "not available"
INDEX_ROWS_FIRST_PAGE = 17      # the first index page also holds the tower diagram
INDEX_ROWS_PER_PAGE = 26
MAX_CLOSE_UPS = 8
TEMPLATE = "report.html.j2"
PDF_CREATOR = "Tower inspection report"     # in place of the browser's name


# ------------------------------------------------------------------------------ severity


def load_severity(report_dir):
    """The severity table and the defect class mapping of the report folder.

    Raises ValueError when a severity is not one of the three, or when a class is mapped
    to an entry the table does not have.
    """
    table_path = Path(report_dir) / "defect_severity.json"
    classes_path = Path(report_dir) / "defect_classes.yaml"
    table = {row["defects"]: row["severity"] for row in json.loads(table_path.read_text())}
    unknown = sorted({level for level in table.values() if level not in SEVERITIES})
    if unknown:
        raise ValueError(f"{table_path.name}: severities {unknown} are not one of "
                         f"{', '.join(SEVERITIES)}")

    mapping = yaml.safe_load(classes_path.read_text())
    classes = mapping.get("classes") or {}
    missing = sorted(entry for entry in classes.values() if entry not in table)
    if missing:
        raise ValueError(f"{classes_path.name}: entries {missing} are not in "
                         f"{table_path.name}")
    return {
        "table": table,
        "classes": classes,
        "issue_names": mapping.get("issue_names") or {},
        "flag_when_more_than": mapping.get("flag_when_more_than"),
        "badge_cleared_by": mapping.get("badge_cleared_by") or {},
        "remedy_by_severity": mapping.get("remedy_by_severity") or {},
        "default_remedy": mapping.get("default_remedy") or "",
    }


# ----------------------------------------------------------- names as the reader sees them


def label(identifier):
    """An identifier of the document as a name: Circuit_SW -> Circuit SW."""
    return identifier.replace("EarthPeak", "Earth peak").replace("_", " ")


def display_name(component):
    return DISPLAY_NAMES.get(component, component.replace("_", " ").capitalize())


def voltage_label(name):
    """The voltage in a tower's name with its unit as it is written: 400KV -> 400 kV."""
    return re.sub(r"(\d)\s*KV\b", r"\1 kV", name, flags=re.IGNORECASE)


def counted(number, noun):
    """no issue, 1 issue, 5 issues."""
    if number == 0:
        return f"no {noun}"
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def location_text(location):
    latitude, longitude = location.get("latitude"), location.get("longitude")
    if latitude is None or longitude is None:
        return NOT_AVAILABLE
    return (f"{abs(latitude):.5f}° {'N' if latitude >= 0 else 'S'}, "
            f"{abs(longitude):.5f}° {'E' if longitude >= 0 else 'W'}")


def distance_text(distance):
    return "—" if distance is None else f"{distance:.1f} m"


def captured_at(entry):
    """When an image of the document was taken, or None when it does not say."""
    captured = (entry.get("telemetry") or {}).get("captured_at")
    try:
        return dt.datetime.fromisoformat(captured) if captured else None
    except ValueError:
        return None


def captured_text(image):
    captured = captured_at(image)
    return captured.strftime(f"{DATE_FORMAT}, %H:%M:%S") if captured else ""


def inspection_date(tower, groups):
    """The day of the inspection: the day the image of the tower was taken, or else the
    days the report's photos were taken."""
    tower_image = captured_at(tower["tower_detection"])
    if tower_image:
        return tower_image.strftime(DATE_FORMAT)
    days = sorted({captured_at(image).date() for group in groups for image in group["images"]
                   if captured_at(image)})
    if not days:
        return NOT_AVAILABLE
    first, last = days[0].strftime(DATE_FORMAT), days[-1].strftime(DATE_FORMAT)
    return first if first == last else f"{first} – {last}"


# -------------------------------------------------------------- groups, issues, conditions


def report_groups(tower):
    """The groups of the report: every phase of every circuit, then every earth peak.

    Circuits that share their images are one group per phase between them. A group has a
    point on the tower image for each of its circuits, and the box that holds them all.
    """
    def point(keypoint):
        return (keypoint["x"], keypoint["y"]) if keypoint else None

    groups, reported = [], set()
    for circuit in tower["circuits"]:
        if circuit["circuit_id"] in reported:
            continue                    # reported with the circuit it shares its images with
        shared_with = circuit.get("images_shared_with", [])
        together = [circuit] + [other for other in tower["circuits"]
                                if other["circuit_id"] in shared_with]
        reported.update(member["circuit_id"] for member in together)
        names = " and ".join(label(member["circuit_id"]) for member in together)
        boxes = [member["circuit_detection"]["bbox"] for member in together]
        left, top = min(box[0] for box in boxes), min(box[1] for box in boxes)
        right = max(box[0] + box[2] for box in boxes)
        bottom = max(box[1] + box[3] for box in boxes)
        for phase in PHASES:
            points = [point(member["phases"][phase]["keypoint"]) for member in together]
            groups.append({
                "key": f"{'+'.join(member['circuit_id'] for member in together)} {phase}",
                "title": f"{names} - Phase {phase}",
                "place": names, "phase": phase,
                "column": {"over": names, "name": phase},
                "letter": phase, "colour": drawing.PHASE_COLOURS[phase],
                "points": [found for found in points if found],
                "circuit_box": [left, top, right - left, bottom - top],
                "images": circuit["phases"][phase]["images"]})
    for peak in tower["earth_peaks"]:
        side = peak["side"]
        groups.append({
            "key": peak["earth_peak_id"],
            "title": f"Earth peak - {side} side" if side else "Earth peak",
            "place": label(peak["earth_peak_id"]), "phase": None,
            "column": {"over": "Earth peaks", "name": side or "Peak"},
            "letter": "E", "colour": drawing.EARTH_PEAK_COLOUR,
            "points": [point(peak["keypoint"])] if peak["keypoint"] else [],
            "circuit_box": None,
            "images": peak["images"]})
    return groups


def find_issues(groups, severity):
    """Every finding of a mapped defect class, most severe first and then in the order
    of the report, numbered from 1. Each group gets its own issues under `issues`.

    Raises ValueError for a class that names a defect and is not mapped: the report
    stops rather than hide a defect.
    """
    issues = []
    for group in groups:
        for image in group["images"]:
            for component, found in sorted(image["component_detections"].items()):
                entry = severity["classes"].get(component)
                if entry is None:
                    if component.endswith(DEFECT_SUFFIXES):
                        raise ValueError(
                            f"'{component}' names a defect but is not mapped to an entry of "
                            "the severity table in defect_classes.yaml")
                    continue
                level = severity["table"][entry]
                for detection in found:
                    issues.append({
                        "group": group, "image": image, "component": component,
                        "box": detection["bbox"],
                        "name": severity["issue_names"].get(component, entry),
                        "severity": level,
                        "remedy": severity["remedy_by_severity"].get(
                            level, severity["default_remedy"]),
                        "page": None})
    issues.sort(key=lambda issue: SEVERITIES.index(issue["severity"]))
    for number, issue in enumerate(issues, start=1):
        issue["number"] = number
    for group in groups:
        group["issues"] = [issue for issue in issues if issue["group"] is group]
    return issues


def most_severe(issues):
    return min((issue["severity"] for issue in issues), key=SEVERITIES.index)


def set_flags(groups, severity):
    """Give every group its `flag` (a severity, or None) and the `badge` drawn for it.

    A group is flagged with its most severe issue when it has more issues than
    `flag_when_more_than`, or an issue whose `badge_cleared_by` class is not seen on it.
    """
    limit, cleared_by = severity["flag_when_more_than"], severity["badge_cleared_by"]
    for group in groups:
        seen = {component for image in group["images"]
                for component, found in image["component_detections"].items() if found}
        mine = group["issues"]
        many = limit is not None and len(mine) > limit
        uncleared = any(cleared_by.get(issue["component"]) not in seen for issue in mine)
        group["flag"] = most_severe(mine) if mine and (many or uncleared) else None
        group["badge"] = (drawing.NOT_INSPECTED if not group["images"]
                          else group["flag"] or drawing.OK)


def flag_rule(severity):
    """The sentence of the legend that says when a phase is flagged."""
    limit = severity["flag_when_more_than"]
    cleared_by = sorted({display_name(c).lower() for c in severity["badge_cleared_by"].values()})
    start = "A phase is flagged with the symbol of its most severe defect "
    if not cleared_by:
        return start + "whenever it has a defect."
    unseen = f"a defect while no {' or '.join(cleared_by)} is seen on it."
    if limit is None:
        return start + "when it has " + unseen
    return start + f"when it has more than {limit} defects, or " + unseen


def report_components(groups, severity):
    """(components, defect classes on a row of their own) over the report's images.

    A defect class belongs to the component its name starts with: `cotter_pin_missing`
    to `cotter_pin`. One that belongs to no component is listed by itself where it was
    found, so that no defect is left out.
    """
    keys = sorted({component for group in groups for image in group["images"]
                   for component in image["component_detections"]})
    components = [key for key in keys if key not in severity["classes"]]
    found = {issue["component"] for group in groups for issue in group["issues"]}
    alone = [key for key in keys if key in found and key.rsplit("_", 1)[0] not in components]
    return components, alone


def component_conditions(group, components, alone, severity):
    """One row per component for a group: how often it is seen, and its condition.

    A component is counted once for every image it appears in. A defect class is shown
    on the row of its component, as "5 missing". A component that is not on the group's
    images has no condition (None).
    """
    seen = dict.fromkeys(components, 0)
    for image in group["images"]:
        for component, found in image["component_detections"].items():
            if component in seen:
                seen[component] += len(found)
    defects = {}        # defect class: number of issues
    for issue in group["issues"]:
        defects[issue["component"]] = defects.get(issue["component"], 0) + 1

    rows = []
    for component in components:
        notes = [f"{count} {defect.removeprefix(component + '_').replace('_', ' ')}"
                 for defect, count in defects.items()
                 if defect.rsplit("_", 1)[0] == component]
        condition = DEFECT if notes else NORMAL if seen[component] else None
        rows.append({"component": display_name(component), "seen": seen[component],
                     "condition": condition, "notes": notes})
    for defect in alone:
        name = severity["issue_names"].get(defect, severity["classes"][defect])
        count = defects.get(defect, 0)
        rows.append({"component": name, "seen": 0,
                     "condition": DEFECT if count else None,
                     "notes": [str(count)] if count else []})
    return rows


# -------------------------------------------------------------------------------- wording


def summary_paragraphs(tower_name, groups, issues):
    images = sum(len(group["images"]) for group in groups)
    of_phases = sum(len(group["images"]) for group in groups if group["phase"])
    paragraphs = [f"{images} images of {tower_name} were inspected: {of_phases} of the "
                  f"circuit phases and {images - of_phases} of the earth peaks."]
    if issues:
        by_name = {}
        for issue in issues:
            name = f"{issue['name']} ({issue['severity']})"
            by_name[name] = by_name.get(name, 0) + 1
        where = ", ".join(f"{group['title']} ({len(group['issues'])})"
                          for group in groups if group["issues"])
        found = "1 issue was found" if len(issues) == 1 else f"{len(issues)} issues were found"
        paragraphs.append(f"{found}: " + "; ".join(f"{count} × {name}"
                                                   for name, count in by_name.items())
                          + f". They are on {where}.")
    else:
        paragraphs.append("No issues were found.")
    return paragraphs


def conclusion_paragraphs(groups, issues, severity):
    inspected = [group for group in groups if group["images"]]
    if not issues:
        places = ("circuit phase or earth peak" if len(inspected) == 1
                  else "circuit phases and earth peaks")
        return [f"No issue was found on the {len(inspected)} {places} inspected."]
    with_issues = [group for group in inspected if group["issues"]]
    found = "1 issue was found" if len(issues) == 1 else f"{len(issues)} issues were found"
    paragraphs = [f"{found}, on {len(with_issues)} of the {len(inspected)} circuit phases "
                  f"and earth peaks inspected. The most severe is {most_severe(issues)}."]
    clean = [group["title"] for group in inspected if not group["issues"]]
    if clean:
        paragraphs.append("No issue was found on " + ", ".join(clean) + ".")
    if {issue["remedy"] for issue in issues} == {severity["default_remedy"]}:
        paragraphs.append("Remedy action for the issues below: "
                          f"{severity['default_remedy']}.")
    return paragraphs


# ---------------------------------------------------------------------------------- pages


def image_page(photo_path, image, issues, assets, stem):
    """Draw the photo and the close-ups of one image; returns what its page shows."""
    photo = Image.open(photo_path).convert("RGB")
    found = {component: [detection["bbox"] for detection in detections]
             for component, detections in image["component_detections"].items() if detections}
    issue_classes = {issue["component"] for issue in issues}

    marks = []
    for component, boxes in found.items():
        colour = drawing.BOX_COLOURS.get(component, drawing.OTHER_BOX_COLOUR)
        if component in issue_classes:
            marks += [{"label": f"Issue {issue['number']} · {issue['name']}", "colour": colour,
                       "boxes": [issue["box"]], "issue": True}
                      for issue in issues if issue["component"] == component]
        else:
            name = display_name(component)
            marks.append({"label": f"{name} × {len(boxes)}" if len(boxes) > 1 else name,
                          "colour": colour, "boxes": boxes, "issue": False})
    drawing.draw_photo(photo, marks, assets / f"{stem}.jpg")

    # One close-up per component: the defects first, then the components seen most.
    close_ups = []
    order = sorted(found, key=lambda c: (c not in issue_classes, -len(found[c]), c))
    for component in order[:MAX_CLOSE_UPS]:
        boxes = found[component]
        mine = [issue for issue in issues if issue["component"] == component]
        level = most_severe(mine) if mine else None
        name = f"{stem}_{component}.jpg"
        drawing.close_up(photo, max(boxes, key=lambda box: box[2] * box[3]), assets / name,
                         outlined=boxes if mine else (),
                         outline_colour=drawing.SEVERITY_COLOURS.get(level))
        close_ups.append({"name": mine[0]["name"] if mine else display_name(component),
                          "path": f"assets/{name}", "count": len(boxes), "severity": level})
    return {"photo": f"assets/{stem}.jpg", "close_ups": close_ups,
            "identified": bool(found)}


def build_report(document, photos, report_dir, work_dir):
    """Write the report's pages as HTML, with their pictures, into `work_dir`.

    `photos` maps every image path of the document to the file to open for it. Returns
    (the HTML file, the number of pages, the number of issues). Raises ValueError when
    the severity files are wrong, or when a photo of the report has no file.
    """
    severity = load_severity(report_dir)
    tower = document["tower"]
    tower_name = voltage_label(tower["tower_name"])

    groups = report_groups(tower)
    issues = find_issues(groups, severity)
    set_flags(groups, severity)
    components, alone = report_components(groups, severity)

    needed = [tower["tower_detection"]["image_path"]] + [
        image["image_path"] for group in groups for image in group["images"]]
    missing = sorted(path for path in needed if path not in photos)
    if missing:
        raise ValueError(f"no file for {len(missing)} image(s) of the report: "
                         + ", ".join(Path(path).name for path in missing))

    work_dir = Path(work_dir)
    shutil.rmtree(work_dir, ignore_errors=True)         # a fresh build: no stale pictures
    assets = work_dir / "assets"
    assets.mkdir(parents=True)
    logos = []
    for logo in sorted((Path(report_dir) / "logos").glob("*.png")):
        shutil.copyfile(logo, assets / f"logo_{logo.name}")
        logos.append(f"assets/logo_{logo.name}")

    # The tower diagram, and one per group that shows its part of the tower.
    frame = photos[tower["tower_detection"]["image_path"]]
    circuits = [(label(circuit["circuit_id"]), circuit["circuit_detection"]["bbox"])
                for circuit in tower["circuits"]]
    markers = [{"key": group["key"], "point": found, "letter": group["letter"],
                "colour": group["colour"], "badge": group["badge"]}
               for group in groups for found in group["points"]]
    whole = drawing.tower_window(tower["tower_detection"]["bbox"],
                                 [marker["point"] for marker in markers])
    drawing.draw_tower(frame, circuits, markers, whole, assets / "tower.jpg")
    for number, group in enumerate(groups, start=1):
        window = (drawing.circuit_strip(group["circuit_box"]) if group["circuit_box"]
                  else drawing.tower_top_strip(tower["tower_detection"]["bbox"],
                                               group["points"][0] if group["points"] else None))
        group["strip"] = f"assets/strip_{number}.jpg"
        drawing.draw_tower(frame, circuits, markers, window, work_dir / group["strip"],
                           highlight=group["key"], marker_size=drawing.STRIP_MARKER)

    pages = [{"kind": "cover"}, {"kind": "tower"}, {"kind": "summary"}, {"kind": "legend"},
             {"kind": "index", "first": True, "rows": issues[:INDEX_ROWS_FIRST_PAGE]}]
    for start in range(INDEX_ROWS_FIRST_PAGE, len(issues), INDEX_ROWS_PER_PAGE):
        pages.append({"kind": "index", "first": False,
                      "rows": issues[start:start + INDEX_ROWS_PER_PAGE]})

    conditions = {group["key"]: component_conditions(group, components, alone, severity)
                  for group in groups}
    for number, group in enumerate(groups, start=1):
        distances = [image["distance_to_tower_m"] for image in group["images"]
                     if image["distance_to_tower_m"] is not None]
        nearest, farthest = (f"{min(distances):.1f}", f"{max(distances):.1f}") if distances \
            else ("", "")
        group_page = {
            "kind": "group", "group": group, "rows": [],
            "conditions": [row for row in conditions[group["key"]] if row["condition"]],
            "distances": (f"{nearest} m" if nearest == farthest
                          else f"{nearest}–{farthest} m") if distances else ""}
        pages.append(group_page)
        group["page"] = len(pages)

        for position, image in enumerate(group["images"], start=1):
            mine = [issue for issue in group["issues"] if issue["image"] is image]
            page = image_page(photos[image["image_path"]], image, mine, assets,
                              f"photo_{number}_{position}")
            pages.append(page | {
                "kind": "image", "group": group, "label": f"{number}.{position}",
                "position": position, "file": Path(image["image_path"]).name,
                "captured": captured_text(image),
                "distance": distance_text(image["distance_to_tower_m"]),
                "issues": mine})
            for issue in mine:
                issue["page"] = len(pages)
            group_page["rows"].append(pages[-1] | {"page": len(pages)})
    pages += [{"kind": "findings"}, {"kind": "conclusion"}]

    # The whole tower, component by component. One that is on none of the report's images
    # is left out of both tables.
    seen, findings = [], []
    for index, row in enumerate(conditions[groups[0]["key"]]):
        rows = [conditions[group["key"]][index] for group in groups]
        count = sum(row["seen"] for row in rows)
        if count:
            seen.append({"component": row["component"], "count": count})
        if any(row["condition"] for row in rows):
            findings.append({"component": row["component"],
                             "cells": [FOUND_A_DEFECT[row["condition"]] for row in rows]})
    findings_header = []
    for group in groups:
        over = group["column"]["over"]
        if findings_header and findings_header[-1]["over"] == over:
            findings_header[-1]["span"] += 1
        else:
            findings_header.append({"over": over, "span": 1})
    defects = {}
    for issue in issues:
        key = (issue["name"], issue["severity"])
        defects[key] = defects.get(key, 0) + 1

    page_number = {kind: next(n for n, page in enumerate(pages, 1) if page["kind"] == kind)
                   for kind in ("legend", "index")}
    environment = Environment(loader=FileSystemLoader(Path(__file__).parent),
                              undefined=StrictUndefined, autoescape=True)
    html = environment.get_template(TEMPLATE).render(
        pages=pages, total=len(pages), logos=logos, groups=groups, issues=issues,
        legend_page=page_number["legend"], index_page=page_number["index"],
        tower_name=tower_name, tower_id=tower["tower_id"],
        from_to=tower.get("from_to") or NOT_AVAILABLE,
        location=location_text(tower["tower_location"]),
        altitude=tower["tower_location"].get("altitude_m"),
        circuit_names=[name for name, _ in circuits],
        earth_peak_count=len(tower["earth_peaks"]),
        image_count=sum(len(group["images"]) for group in groups),
        inspection_date=inspection_date(tower, groups),
        report_date=dt.date.today().strftime(DATE_FORMAT),
        summary=summary_paragraphs(tower_name, groups, issues),
        defects=[{"name": name, "severity": level, "count": count}
                 for (name, level), count in defects.items()],
        components_seen=seen, findings=findings, findings_header=findings_header,
        conclusion=conclusion_paragraphs(groups, issues, severity),
        flag_rule=flag_rule(severity),
        can_be_unflagged=bool(severity["badge_cleared_by"]),
        default_remedy=severity["default_remedy"],
        legend=[{"severity": level,
                 "entries": [entry for entry, of in severity["table"].items() if of == level]}
                for level in SEVERITIES],
        severities=SEVERITIES, symbols=SEVERITY_SYMBOLS,
        severity_colours=drawing.SEVERITY_COLOURS, condition_colours=CONDITION_COLOURS,
        counted=counted, most_severe=most_severe)
    html_path = work_dir / "inspection_report.html"
    html_path.write_text(html)
    return html_path, len(pages), len(issues)


# ------------------------------------------------------------------------------------ PDF


def print_pdf(html_path, pdf_path, chrome_path):
    """Print the HTML pages to a PDF with headless Chrome, and name the report as the
    PDF's creator where Chrome leaves its own name.

    Raises FileNotFoundError when there is no Chrome at `chrome_path`, and RuntimeError
    when Chrome wrote no PDF.
    """
    if not chrome_path or not Path(chrome_path).exists():
        raise FileNotFoundError(
            f"no Chrome at {chrome_path or '(not set)'}: the inspection report is printed "
            "with headless Chrome or Chromium; set CHROME_PATH to its program")
    pdf_path = Path(pdf_path)
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pdf_path.unlink(missing_ok=True)
    printed = subprocess.run(
        [str(chrome_path), "--headless=new", "--disable-gpu", "--no-sandbox",
         "--no-pdf-header-footer", f"--print-to-pdf={pdf_path.resolve()}",
         Path(html_path).resolve().as_uri()],
        capture_output=True, text=True, timeout=900)
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        raise RuntimeError(f"Chrome wrote no PDF: {printed.stderr.strip()[-500:]}")

    writer = PdfWriter(clone_from=PdfReader(pdf_path))
    writer.add_metadata({"/Creator": PDF_CREATOR, "/Producer": PDF_CREATOR})
    rewritten = pdf_path.with_suffix(".rewritten.pdf")
    with open(rewritten, "wb") as stream:
        writer.write(stream)
    rewritten.replace(pdf_path)


def create_report(document, photos, report_dir, work_dir, pdf_path, chrome_path):
    """The inspection report of one inspection document, as a PDF at `pdf_path`.

    The pages and their pictures are built in `work_dir`. Returns the number of pages
    and of issues.
    """
    html_path, pages, issues = build_report(document, photos, report_dir, work_dir)
    print_pdf(html_path, pdf_path, chrome_path)
    return {"pages": pages, "issues": issues}
