---
description: Assign transmission-tower inspection images to circuit
  phases, earth peaks, and directional tower-body views using DJI image
  telemetry, tower reference geometry, altitude, and existing component
  detections. Generate the final Inspections.json within the existing
  Temporal workflow.
name: inspection-image-assignment
---

# Inspection Image Assignment and Inspections.json Generation

## 1. Objective

Generate the final `Inspections.json` by assigning inspection images to:

1.  A circuit and phase (`R`, `Y`, or `B`);
2.  An earth peak associated with a compass side; or
3.  The tower body, grouped by viewing direction (`N`, `NE`, `E`, `SE`,
    `S`, `SW`, `W`, `NW`).

Use image telemetry as the primary source of spatial and
camera-orientation evidence. Use the selected tower reference image,
tower/circuit/phase geometry, altitude information, and already
available component detections to make and validate assignments.

This skill starts after tower, circuit/phase, and component detections
required by the assignment process are available. Do not repeat
component inference when valid detections already exist.

The output must preserve image identity, original image metadata,
telemetry, source detections, and the hierarchical inspection schema.

## 2. Scope and assumptions

### In scope

-   Reading the established tower reference imagery and its associated
    DJI telemetry.
-   Reading inspection images and their corresponding DJI XMP/EXIF
    telemetry.
-   Determining circuit identity from GPS position and camera/flight
    orientation.
-   Determining phase identity for same-line and triangular phase
    configurations.
-   Using altitude and projected geometry to discriminate phases.
-   Assigning images to earth peaks using spatial position, camera
    orientation, altitude, and earthing-wire evidence.
-   Assigning remaining valid tower-body images to compass directions.
-   Retaining genuinely unresolved images in an unassigned collection
    with explicit reasons.
-   Assembling and validating `Inspections.json`.
-   Integrating these responsibilities into the repository's existing
    Temporal workflow.

### Out of scope

-   Re-running component detection that has already completed.
-   Replacing the existing tower, circuit, phase, or component detection
    models.
-   Treating every rejected image as a tower-body image.
-   Inventing missing telemetry, camera calibration, phase heights,
    earth-peak locations, or compass directions.
-   Introducing a new Temporal service, top-level workflow, task queue,
    or worker solely for this capability.
-   Changing the existing deployment architecture or unrelated
    inspection stages.

### Input organization

Use the repository's established input contract. Where the current
folder convention applies:

``` text
<inspection_input>/
├── Tower_image/
│   ├── RGB/
│   └── Thermal/
└── Images/
    ├── RGB/
    └── Thermal/
```

-   `Tower_image` supplies the tower-level reference image and the
    telemetry associated with that image.
-   `Images` supplies the inspection stills and their corresponding
    telemetry.
-   Keep RGB and Thermal assets distinguishable. Apply the existing
    inspection geometry and component-detection schema to RGB images
    unless a separate, defined RGB-to-Thermal registration contract
    exists.
-   Match each telemetry record to its actual image identity. Never
    associate telemetry by directory order or approximate filename
    sorting.
-   Preserve original image paths and dimensions.

## 3. Required evidence

For each inspection image, use the available fields from its associated
telemetry record:

-   Capture timestamp;
-   Drone GPS latitude and longitude;
-   Absolute altitude and relative altitude;
-   Gimbal yaw, pitch, and roll;
-   Flight yaw, pitch, and roll;
-   Rangefinder distance, where available;
-   Rangefinder target latitude and longitude, where available;
-   Rangefinder target absolute altitude, where available; and
-   Metadata source.

Use the selected tower reference image's corresponding telemetry and
detections to establish the reference coordinate frame.

Keep the following evidence conceptually separate:

-   **Drone position:** where the aircraft was when the image was
    captured.
-   **Camera orientation:** the direction in which the camera was
    pointing.
-   **Camera aim/target:** the point or tower level being observed.
-   **Component projection:** the estimated 3D position of an individual
    detected component.
-   **Reference geometry:** tower, circuit, phase, and earth-peak
    keypoints in the selected tower reference image.

Do not substitute flight yaw for gimbal yaw. Gimbal orientation
describes the camera's pointing direction; flight orientation describes
the aircraft's attitude and heading. Use flight orientation as
corroborating evidence and as an input to the established camera-pose
convention, not as an unqualified replacement for camera orientation.

When a required value is missing or invalid, preserve the absence and do
not fabricate a value. An image that cannot be assigned reliably must
remain unresolved with a reason.

## 4. Establish the tower reference frame

Use the selected `Tower_image` reference and its own telemetry to
establish a consistent tower-relative frame.

The reference must provide, as available:

-   Tower identity and location;
-   Tower detection and image dimensions;
-   Circuit detections;
-   R/Y/B phase keypoints for each circuit;
-   Earth-peak keypoints or the reference coordinates on which manual
    earth-peak annotations are made; and
-   The telemetry associated with the selected reference image.

Use the selected reference image's camera/gimbal orientation to
establish the viewing axis and map picture-left and picture-right to
compass directions.

For a reference gimbal yaw `ψ`:

-   Picture-left bearing = `ψ - 90°`.
-   Picture-right bearing = `ψ + 90°`.

Normalize bearings to `[0°, 360°)` and map them to the nearest compass
direction. Retain the reference image identity and the complete
picture-side-to-compass mapping.

Do not hardcode `Circuit_SW`, `Circuit_NE`, or any other compass-named
circuit. Derive circuit-side names for each tower from the selected
reference orientation and the detected circuit positions.

Use one reference coordinate space consistently. If the reference image
changes, its tower/circuit/phase detections and compass mapping must
change with it. Manual earth-peak keypoints created on an older
reference image must be revalidated or re-annotated.

## 5. Determine the circuit configuration

Determine the phase configuration independently for each circuit using
the circuit/phase keypoints and the tower reference geometry.

The supported configurations are:

### 5.1 Phases arranged in the same line

Treat a circuit as a same-line configuration when its three phase
positions form the established near-linear arrangement in the tower
reference geometry.

For each inspection image:

1.  Use drone GPS position relative to the tower and the selected
    reference viewing axis to determine the observed circuit side.
2.  Use gimbal yaw and pitch to verify that the camera is directed
    toward the tower and the candidate circuit.
3.  Use flight yaw, pitch, and roll as corroborating
    aircraft-orientation evidence.
4.  Use a valid rangefinder target and its position, when available, to
    strengthen the circuit-side decision.
5.  Map the resulting picture side to the compass-named circuit using
    the selected reference mapping.
6.  Determine the camera aim altitude using the valid rangefinder target
    altitude, or the established image-centre camera-ray fallback.
7.  Compare the aim altitude with the estimated R/Y/B phase elevations.
8.  Assign the image to the nearest eligible phase, subject to the
    phase-envelope and tower-aim checks in Section 7.

For this configuration, altitude is the principal discriminator between
vertically arranged phases. Do not use image pixel height alone as a
substitute for physical altitude.

### 5.2 Single circuit with triangular phase configuration

Treat a circuit as triangular when its three phase positions form a
triangular arrangement in the tower reference geometry rather than a
single line.

For each inspection image:

1.  Identify the circuit using drone GPS, rangefinder target position
    when valid, gimbal orientation, and flight orientation relative to
    the selected tower reference frame.
2.  Determine the camera's world-facing direction from gimbal yaw and
    pitch, with flight orientation used as a consistency check.
3.  Use the detected R/Y/B phase keypoints and the camera projection
    geometry to establish the world-space direction/bearing of each
    phase position.
4.  Compare the inspection camera's aim direction and target position
    with the projected phase directions to identify the phase direction
    being observed.
5.  Use altitude to discriminate phases where phase positions overlap in
    the camera view, where more than one phase lies along a similar
    viewing direction, or where direction alone is insufficient.
6.  Assign the image only when the circuit, phase direction, and
    altitude evidence are mutually consistent.

The phase direction must be derived from the reference keypoints and
telemetry-aware camera geometry. Do not assume that image-left always
means one fixed phase, and do not hardcode a triangular phase-to-compass
mapping.

If the existing calibration or telemetry is insufficient to project a
phase direction into the world frame, do not manufacture a direction.
Retain the image as unresolved for review.

### 5.3 Configuration ambiguity

If the reference keypoints do not clearly distinguish a same-line from a
triangular arrangement, mark the circuit configuration as unresolved. Do
not force either method onto ambiguous geometry.

Keep circuit identification and phase identification as separate
decisions. A confident circuit-side assignment does not automatically
establish a phase assignment.

## 6. Camera aim and spatial reasoning

Use the repository's established camera-ray and geospatial projection
methodology.

Where camera intrinsics or equivalent focal-length information are
available:

1.  Use the original image dimensions and detection/keypoint pixel
    coordinates.
2.  Construct the camera ray using the calibrated camera model and the
    associated gimbal pose.
3.  Transform the ray into the tower/reference coordinate frame.
4.  Intersect with the valid rangefinder target or calculate the
    established closest approach to the tower's vertical axis.
5.  Derive the camera aim point's horizontal position and absolute
    altitude.

Prefer a valid rangefinder target that is demonstrably on the tower. Use
the established image-centre ray/closest-approach method only as the
documented fallback.

Keep the camera aim altitude separate from the projected altitude of
individual component detections:

-   Camera aim altitude is used to decide which tower level or phase the
    image observes.
-   Projected component altitude is used only where the method
    explicitly requires component-level evidence, such as phase-height
    estimation.

A GPS-derived distance must not be labelled as a rangefinder
measurement. Preserve the measurement source and any fallback used.

## 7. Height-based phase discrimination

Estimate the physical elevations of the R, Y, and B phases from the
available projected hardware observations and the reference phase
ordering.

Use the established phase-height method:

-   Eligible component categories: `corona_ring` and `insulator`.
-   Use only valid rangefinder-based projections for phase-height
    estimation.
-   Exclude detections projected by closest-approach fallback from
    phase-height estimation.
-   Exclude conductor, earthing wire, jumper cable, vibration damper,
    and arcing horn from phase-height estimation.
-   Apply the established neighbourhood-support clustering method and
    configured project thresholds.
-   Require adequate observation support and separation between accepted
    elevation levels.
-   Select the three supported phase elevations and order them by
    physical altitude.
-   Map the ordered elevations to R/Y/B using the phase ordering
    established from the selected tower reference keypoints.

Do not replace the repository's established clustering method or
thresholds with a different clustering algorithm without an explicit
methodology change.

If three adequately supported phase levels cannot be established, do not
invent a missing phase elevation. Phase assignment must remain
unresolved or use an explicitly approved project fallback.

### 7.1 Assign by camera aim altitude

Compare the image's camera aim altitude with the three phase elevations.

-   Assign to the nearest eligible phase when the camera aim point is
    within the tower's configured horizontal association radius and
    inside the outer phase envelope.
-   If the aim altitude is more than the configured upper allowance
    above the highest phase, classify it as an above-top-phase candidate
    for earth-peak evaluation.
-   If the aim altitude is more than the configured lower allowance
    below the lowest phase, classify it as a tower-body candidate,
    subject to the tower-aim and direction checks.
-   Do not interpret the outer-envelope allowance as a requirement that
    the aim altitude be within that same distance of the selected
    phase's individual elevation.

Use the thresholds already established in the repository. Do not
silently introduce new numerical thresholds.

## 8. Assign images to earth peaks

Earth peaks are tower-level structures, not phases of a circuit. Store
them under the tower's `earth_peaks` collection.

### 8.1 Candidate selection

Start with images classified as above the highest phase level and aimed
at the tower.

Use existing component detections as supporting evidence. An image is
eligible for earth-peak assignment when its precomputed `earthing_wire`
detections provide the required evidence under the existing inspection
rules.

Do not rerun component inference. Do not treat every above-phase image
as an earth-peak image if the required earthing-wire evidence is absent.

### 8.2 Assign the earth-peak side

For each eligible image:

1.  Prefer the valid rangefinder target position to determine its
    lateral side relative to the selected tower reference axis.
2.  If the rangefinder target cannot establish the side, use drone GPS
    position relative to the same reference axis.
3.  Use gimbal orientation to verify that the camera is observing the
    corresponding earth-peak region.
4.  Use flight orientation as a consistency check.
5.  Convert the determined picture side to the compass side using the
    selected reference mapping.
6.  Use altitude and the earth-peak reference/keypoint geometry to
    verify that the image is consistent with the intended earth-peak
    location.

Do not assign an earth-peak side when the side evidence is ambiguous or
contradictory.

### 8.3 Earth-peak keypoint and location

Use the established earth-peak keypoint method and schema:

-   Earth-peak keypoints are manually annotated on the selected tower
    reference image when no model provides them.
-   Preserve `x`, `y`, null confidence where applicable, annotation
    source, and reference image identity.
-   Do not derive a pixel keypoint from GPS or rangefinder coordinates.
-   Calculate the representative earth-peak location from the valid
    rangefinder target latitude, longitude, and absolute altitude
    measurements of the images assigned to that side.
-   Use the established component-wise median and record the number of
    valid contributing measurements.
-   Do not substitute drone GPS altitude for a missing rangefinder
    target altitude.

An earth-peak image must be removed from other image collections after
assignment. Preserve the candidate's rejection or non-selection reason
in the stage audit data.

## 9. Assign remaining images to the tower body

After circuit-phase and earth-peak assignment, evaluate the remaining
images for tower-body assignment.

Only assign an image to the tower body when the telemetry and geometry
establish that:

-   The camera is aimed at the tower;
-   The aim point intersects or is consistent with the tower's
    structural body region;
-   The aim altitude is below the lowest phase level or otherwise within
    the established tower-body vertical extent; and
-   A viewing direction can be determined with sufficient confidence.

Do not move images into the tower body merely because they remain
unassigned. Images aimed away from the tower, with missing camera pose,
ambiguous side, invalid projection, or contradictory telemetry must
remain in `unassigned_images` with an explicit reason.

### 9.1 Determine tower-body viewing direction

Use the drone GPS position relative to the tower location to calculate
the camera's observation side/bearing around the tower.

Use gimbal yaw and pitch to confirm that the camera is directed toward
the tower body. Use flight yaw and attitude as corroborating evidence.
Where a valid rangefinder target exists, use its target position and
altitude to verify that the camera is observing the tower body rather
than the ground or a nearby object.

Map the observation bearing to the nearest of the eight compass sectors:

-   `N` --- North
-   `NE` --- North-East
-   `E` --- East
-   `SE` --- South-East
-   `S` --- South
-   `SW` --- South-West
-   `W` --- West
-   `NW` --- North-West

Use one documented angular-sector convention consistently, including the
wraparound at North. Apply the same convention to all images in the
inspection.

The direction identifies the side/viewing direction from which the tower
body is observed. It must not be inferred from image filename, directory
order, or image pixel orientation alone.

If the camera is too far off-axis, the drone position is ambiguous
relative to the tower, or gimbal orientation does not support the
proposed view, keep the image unassigned.

### 9.2 Body image assignment

Assign each valid tower-body image to exactly one direction group.
Preserve the original image record and all precomputed component
detections.

Do not split one image across multiple directions. Do not duplicate an
image in the body and phase/earth-peak collections.

## 10. Final `Inspections.json` hierarchy

Preserve the existing inspection and tower fields. The final structure
must support the following hierarchy:

``` text
Inspections.json
└── inspection_id
    └── tower
        ├── tower_id
        ├── tower_name
        ├── tower_location
        ├── tower_detection
        ├── summary
        ├── circuits[]
        │   ├── circuit_id
        │   ├── circuit_detection
        │   └── phases
        │       ├── R
        │       │   ├── keypoint
        │       │   └── images[]
        │       ├── Y
        │       │   ├── keypoint
        │       │   └── images[]
        │       └── B
        │           ├── keypoint
        │           └── images[]
        ├── earth_peaks[]
        │   ├── earth_peak_id
        │   ├── side
        │   ├── keypoint
        │   ├── location
        │   └── images[]
        ├── tower_body
        │   └── directions
        │       ├── N
        │       ├── NE
        │       ├── E
        │       ├── SE
        │       ├── S
        │       ├── SW
        │       ├── W
        │       └── NW
        │           └── images[]
        └── unassigned_images[]
```

The `tower_body` section is an explicit extension to the uploaded
inspection schema, which currently has `circuits`, `earth_peaks`, and
`unassigned_images` but no tower-body direction collection.

Use a consistent representation for each direction. Recommended shape:

``` json
{
  "tower_body": {
    "directions": {
      "N":  { "images": [] },
      "NE": { "images": [] },
      "E":  { "images": [] },
      "SE": { "images": [] },
      "S":  { "images": [] },
      "SW": { "images": [] },
      "W":  { "images": [] },
      "NW": { "images": [] }
    }
  }
}
```

Each image entry must preserve the established image-level fields,
including where available:

-   `image_id`
-   `image_path`
-   `image_url`
-   `image_width`
-   `image_height`
-   `distance_to_tower_m`
-   `telemetry`
-   `source`
-   `component_detections`

Keep all seven component categories in each image record, including
empty arrays. Preserve nullability and the original coordinate
convention.

Keep every detected circuit and all three phase keys even when a phase
has no assigned images. Keep earth peaks as tower-level records and do
not nest them under circuits.

## 11. Assignment order and exclusivity

Apply assignments in a controlled order:

1.  Validate image identity and telemetry association.
2.  Resolve the tower reference frame and compass mapping.
3.  Determine each circuit's phase configuration.
4.  Estimate and validate phase elevations.
5.  Assign images to circuit and phase.
6.  Select and assign eligible earth-peak images.
7.  Assign remaining valid tower-aimed images to tower-body directions.
8.  Retain unresolved images in `unassigned_images`.
9.  Recompute summary counts and validate the complete JSON.

An image may belong to only one final collection:

-   One circuit phase; or
-   One earth peak; or
-   One tower-body direction; or
-   `unassigned_images`.

Never duplicate or silently discard an image. When an image is
reassigned, remove it from its previous collection before adding it to
the new one.

## 12. Traceability and validation

Retain assignment evidence in stage-level diagnostic/audit artifacts
according to the repository's existing artifact conventions. For each
image, preserve or make traceable:

-   Source image identity and path;
-   Telemetry source and capture timestamp;
-   GPS position and altitude used;
-   Gimbal and flight orientation used;
-   Rangefinder target and measurement source, if available;
-   Selected tower reference identity;
-   Circuit configuration used;
-   Circuit-side decision and evidence;
-   Phase-direction and altitude decision;
-   Earth-peak or tower-body direction decision;
-   Final assignment; and
-   Rejection or ambiguity reason, when applicable.

Validate the final JSON for:

-   Required inspection and tower identity fields;
-   Consistency between tower metadata and inspection identity;
-   Selected tower reference image identity, dimensions, detections, and
    telemetry;
-   Unique circuit IDs and valid circuit-side compass mapping;
-   All R/Y/B phase structures for every circuit;
-   Valid phase keypoints and phase-height references;
-   Earth-peak side, keypoint, location, and image records;
-   Presence of all eight tower-body direction groups;
-   Valid image paths and dimensions;
-   All seven component categories in every image record;
-   Valid component bounding boxes in original image coordinates;
-   Unique image IDs and detection IDs;
-   No image appearing in more than one final collection;
-   No valid tower-body image omitted from both body groups and the
    unresolved collection;
-   No invalid or ambiguous image forced into a phase, earth peak, or
    body direction;
-   Summary counts derived from the final assignments and detections;
    and
-   Successful JSON serialization.

Structural validation does not prove visual or geographic correctness.
Preserve the evidence required for independent review of assignments.

## 13. Temporal workflow integration

This capability is part of the repository's existing Temporal
application. Extend the existing inspection workflow path.

### 13.1 Preserve the production deployment

Before implementation, inspect the actual repository and identify:

-   The existing inspection workflow and its request boundary;
-   Registered activities and task queues;
-   Worker roles, concurrency limits, and resource constraints;
-   Existing retry, timeout, heartbeat, and cancellation conventions;
-   Existing local/shared storage and artifact conventions;
-   Existing schema and validation models; and
-   Existing logging and observability patterns.

Preserve the current deployment architecture, workflow ID conventions,
task queues, worker topology, concurrency limits, activity registration,
deployment settings, and observability conventions.

Do not create a new Temporal service, namespace, top-level workflow,
child workflow, task queue, or worker solely for image assignment.
Extend the existing workflow and existing worker pools unless a concrete
resource-isolation or failure-semantics requirement justifies a change.

Do not introduce an API-first architecture or a new storage service. Use
the repository's established ingress and storage mechanisms.

### 13.2 Workflow and activity responsibilities

Keep Temporal workflow code deterministic. Workflow code must not read
image files, parse XMP/EXIF, load models, perform geospatial
calculations, or write output files.

Map the following logical responsibilities into the existing workflow
and activities. These are responsibility boundaries, not a requirement
to create one activity per row.

  -----------------------------------------------------------------------
  Logical responsibility              Work performed
  ----------------------------------- -----------------------------------
  Validate assignment inputs          Validate image inventory,
                                      telemetry-to-image joins, tower
                                      metadata, and available detections.

  Resolve tower reference             Select/confirm the tower reference
                                      image and load its associated
                                      telemetry and geometry.

  Establish circuit geometry          Determine circuit sides, phase
                                      keypoints, and same-line/triangular
                                      configuration.

  Estimate phase elevations           Reuse available component
                                      detections and apply the
                                      established projection and
                                      height-discrimination method.

  Assign circuit phases               Evaluate each still's GPS, gimbal,
                                      flight, rangefinder, direction, and
                                      aim altitude evidence.

  Assign earth peaks                  Select eligible above-phase images,
                                      determine side, and calculate
                                      locations using valid rangefinder
                                      observations.

  Assign tower body                   Classify remaining valid
                                      tower-aimed images into
                                      compass-direction groups.

  Assemble and validate               Build `Inspections.json`, enforce
                                      exclusivity, calculate summaries,
                                      and validate the schema.

  Persist artifacts                   Store final JSON and stage
                                      diagnostics using the existing
                                      artifact/storage convention.
  -----------------------------------------------------------------------

Prefer extending existing activities where that is consistent with the
repository's implementation. Do not create unnecessary orchestration
layers.

### 13.3 Temporal data handling

-   Pass compact, serializable typed payloads or repository-standard
    models between workflows and activities.
-   Pass stable image/artifact references rather than image bytes, open
    file handles, model instances, or large detection collections in
    workflow history.
-   Ensure activities executing on different workers can access the
    referenced files through the established shared/local storage
    arrangement.
-   Keep large intermediate results and diagnostics in the existing
    artifact store and pass references through Temporal.
-   Make activities idempotent where practical. Repeated execution must
    not duplicate image assignments or IDs.
-   Use the repository's established retry, timeout, heartbeat, and
    failure-handling policies.
-   Do not change worker concurrency or task-queue routing without
    evidence that the image-assignment workload requires it.

## 14. Methodological invariants

-   GPS establishes the drone's position; gimbal orientation establishes
    camera pointing direction; flight orientation is corroborating
    aircraft-pose evidence.
-   Circuit assignment and phase assignment are distinct decisions.
-   Same-line phase discrimination relies primarily on camera aim
    altitude relative to the phase elevations.
-   Triangular phase discrimination uses projected phase direction and
    altitude together.
-   Earth peaks are tower-level structures and are not circuit phases.
-   Tower-body direction is derived from the tower-relative observation
    bearing and checked against camera orientation.
-   Only valid tower-aimed images can be assigned to tower body.
-   Precomputed component detections are reused; component inference is
    not repeated.
-   Missing or contradictory evidence produces an explicit unresolved
    assignment, not a guessed label.
-   Every input image is accounted for exactly once in the final
    assignment collections.
-   The existing Temporal deployment and schema conventions are
    preserved unless a justified, explicit change is approved.
