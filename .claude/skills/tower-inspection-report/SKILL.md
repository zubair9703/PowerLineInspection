---
name: tower-inspection-report
description: Create the client inspection report PDF for a transmission tower from its inspection.json and the defect severity table. Use when asked to create, rebuild, or check a tower inspection report, or to change how a defect class maps to a severity.
---

# Tower Inspection Report

Turns one `inspection.json` into a PDF report for the client. The report should look and read like the
sample in `references/sample_inspection_report.pdf`.

## Reference files

| File | What it is |
|---|---|
| `references/sample_inspection_report.pdf` | A finished report (400 kV Tower 1, Site B). Use it as the model for layout and wording. |
| `references/defect_severity.json` | The severity table. Maps a defect to Critical, Major or Minor. |
| `references/logos/` | The logos shown in every page header. |

## Where it is in the backend

| Part | Where |
|---|---|
| Report code | `Inspection/Inspection_Report/`: `report.py`, `drawing.py` and the page template `report.html.j2` |
| Activity and workflow | `Activities/report_activities.py`, `Workflows/report_workflow.py`: the last workflow of an inspection |
| Severity table, class mapping, logos | `input/report/` |
| The finished PDF | `output/<inspection id>/<tower id>_inspection_report.pdf`, uploaded with `Inspections.json` |

## Inputs

| Input | Where | Notes |
|---|---|---|
| Inspection result | `output/<inspection id>/Inspections.json` | One tower per file. |
| Severity table | `input/report/defect_severity.json` | See "How severity is mapped". |
| Defect class mapping | `input/report/defect_classes.yaml` | Maps a detection class to a row of the severity table. |
| Photos | the `image_path` values inside the JSON | An S3 path or a file name; the report opens the local copy under `input/<inspection id>/`. |
| Logos | `input/report/logos/` | PNG files, shown in every page header in name order. |

## What the report reads from inspection.json

```text
inspection_id
tower
├── tower_id, tower_name
├── from_to               the stretch of line the tower stands on; "not available" when null
├── tower_location        latitude, longitude, altitude_m
├── tower_detection       bbox, image_path (the frame used for the tower diagram), telemetry.captured_at
├── summary               not read: components are counted on the report's own images,
│                         so that the tower body is left out
├── circuits[]            two, or more: a side of the tower can carry two
│   ├── circuit_id, circuit_detection.bbox
│   ├── images_shared_with  the other circuits on the same side, which list the same images
│   └── phases.R / .Y / .B
│       ├── keypoint      x, y on the tower frame
│       └── images[]
├── earth_peaks[]         earth_peak_id, side, keypoint, images[]
├── tower_body            not shown in the report
└── unassigned_images     not shown in the report
```

Each image carries `image_path`, `distance_to_tower_m`, `telemetry.captured_at` and
`component_detections`. That last field is a map from component class to a list of detections. Each
detection has `detection_id`, `bbox` as `[x, y, width, height]` in pixels, `status` and `confidence`.

The report never changes the JSON. A missing value is shown as "not available" or "—", never guessed.

## How severity is mapped

Two files work together:

1. `input/report/defect_classes.yaml` — `classes` maps a detection class to an entry of the
   severity table, for example `cotter_pin_missing: "Cotter pin missing"`.
2. `input/report/defect_severity.json` — a list of `{"defects": "<entry>", "severity": "<level>"}`.
   The level must be `Critical`, `Major` or `Minor`.

A detection becomes an **issue** when its class is listed under `classes`. Its severity is the level of
that entry. Classes that are not listed are ordinary components: they are counted, but have no severity.

To report a new defect class:

1. Make sure the entry exists in the severity table, with its severity.
2. Add the class under `classes` in the YAML, pointing at that entry.
3. Optionally add a display name under `issue_names`.

A class whose name ends in `_missing`, `_damaged`, `_broken`, `_corroded`, `_fault`, `_loose` or
`_detached` must be mapped. If it is not, the report stops with an error rather than hide a defect.

`references/defect_severity.json` and `references/logos/` are copies of the ones in
`input/report/`, which the backend reads. Keep them the same.

## Concepts

- **Group** — one circuit phase (Circuit SW, Phase R) or one earth peak. Each group gets a summary page
  followed by one page per image. Two circuits on one side of the tower list the same images in the JSON
  (`images_shared_with`); they are one group per phase between them, titled "Circuit E and Circuit E 2 -
  Phase R", with a marker for each circuit on the tower diagram. Each image is shown once.
- **Issue** — a detection of a mapped defect class. Issues are numbered from 1, most severe first, and the
  number is drawn on the photo next to the defect.
- **Component condition** — `DEFECT` (a defect of that component was found) or `NORMAL` (seen, no defect
  found). A component that is not in a group's images is left out of that group's page, and one that is in
  none of the report's images is left out of the summary and the findings. In the findings table, a
  component that one group has and another does not keeps its row, with the cell of the group
  without it left empty. A defect
  class is shown on the row of its component: `cotter_pin_missing` appears as "Cotter pin · 5 missing".
- **Times seen** — a component is counted once for every image it appears in. These are not counts of
  parts on the tower.
- **Phase flag** — the badge on the tower diagram. The YAML sets the rule: `flag_when_more_than` (flag a
  phase with more issues than this) and `badge_cleared_by` (a missing cotter pin does not flag a phase
  where a cotter pin is seen). A phase that is not flagged can still have issues in the index.
- **Remedy action** — `remedy_by_severity` and `default_remedy` in the YAML. The default is stated once,
  in the conclusion.
- **Tower diagram** — the tower frame with circuit boxes, R/Y/B markers and badges, drawn from the bboxes
  and keypoints in the JSON.
- **Rendering** — Pillow draws the images, Jinja2 fills an HTML template, headless Chrome prints the HTML
  to PDF, and pypdf sets the PDF title and creator.

Page order: cover, tower structure, summary, severity legend, issue index, then each group with its
images, findings of the tower, conclusion.

## Wording rules

The report is read by line engineers, not by the people who built the detector.

- No detector terms: no "detections", "confidence", "model", "class".
- No internal identifiers: no inspection id, image id, detection id or video frame. The tower id appears on
  the cover only. Photo file names stay, so a photo can be found.
- Names without underscores ("Circuit SW"), voltage as "400 kV", distances as "22.2 m", dates as
  "28 Mar 2026".
- Say only what the data supports. Do not add counts, coordinates, times or severities that are not in
  the JSON or the severity table.

## Check the result

- The page count and the issue count match the inspection data.
- The cover, tower page, issue index, one image page with a defect and the conclusion look like the
  sample report.
- None of the terms or identifiers ruled out above appear in the text.

Do not describe a report as checked if the pages were not opened.

## Known limits

- Repeat sightings are not merged. One missing pin seen in five photos is five issues.
- `NORMAL` means no mapped defect was found. Most component classes have `status: not_assessed` in the
  JSON, and the report does not show that.
- Confidence values are never shown.
