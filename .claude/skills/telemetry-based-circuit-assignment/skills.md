---
name: telemetry-circuit-assignment
description: Assign geographic or structure-relative quadrants to circuit, conductor, and electrical phase detections using keypoint model outputs and drone telemetry. Use when interpreting RYB phase detections, circuit orientation, bounding boxes, and spatial positioning.
---

# Telemetry-Based Circuit Assignment

## Objective

Determine the spatial quadrant of detected electrical circuits and phases using:

1. Object detection bounding boxes.
2. Keypoint detection outputs.
3. Extracted drone telemetry.
4. Camera and gimbal orientations.
5. GPS and altitude information.
6. Rangefinder measurements, when available.

The objective is to associate every relevant detection with its correct spatial quadrant.

## Inputs

### 1. Detection Results

Accept detection and keypoint model outputs.

Expected information:

- Image/frame ID
- Bounding box coordinates
- Class name
- Confidence score
- Keypoint coordinates
- Keypoint confidence
- Keypoint visibility

Support YOLO pose outputs, including circuit and R/Y/B phase keypoints.

### 2. Telemetry Dataset

Use the telemetry extraction skill output.

Required information, where available:

- GPS latitude and longitude
- Aircraft heading, pitch and roll
- Gimbal yaw, pitch and roll
- Flight altitude
- Relative altitude
- Rangefinder distance
- Frame timestamp

### 3. Spatial Reference

Establish the reference coordinate system before assigning quadrants.

Possible references:

- Geographic north (N)
- Geographic south (S)
- Geographic east (E)
- Geographic west (W)
- Northeast (NE)
- Northwest (NW)
- Southeast (SE)
- Southwest (SW)

For structure-relative assignments, establish the circuit/pole reference origin and its orientation.

Do not assume that the image's top, bottom, left or right corresponds to a geographic direction.

## Processing Workflow

### Step 1: Match Detection with Telemetry

- Match every image/frame detection with its corresponding telemetry record.
- Use frame timestamps for video synchronization.
- Reject invalid or excessively stale telemetry samples.
- Maintain the association between media, frame, detection and telemetry.

### Step 2: Identify Keypoints

Extract the available circuit and phase keypoints.

For example:

- Circuit reference keypoint
- R-phase keypoint
- Y-phase keypoint
- B-phase keypoint

Use actual model keypoint definitions and ontology. Do not assume keypoint indices without checking the model configuration.

### Step 3: Establish Camera Orientation

Determine camera orientation using:

- Aircraft orientation
- Gimbal orientation
- Camera-to-aircraft mounting convention

Calculate the camera-to-world rotation using the correct rotation order and coordinate convention.

Account for:

- Camera intrinsic parameters
- Camera optical axis
- Gimbal rotation
- Aircraft rotation
- Coordinate reference system

Do not use aircraft heading alone as camera heading.

### Step 4: Spatial Position Estimation

Transform keypoint image coordinates into spatial directions using camera calibration and telemetry.

Where sufficient information exists, use:

- Camera intrinsic matrix
- Camera-to-world rotation
- Camera GPS position
- Camera altitude
- Rangefinder distance
- Ground or target-plane geometry

Use an appropriate ray-intersection or spatial projection method.

A rangefinder measurement must only be used according to its actual measurement direction and sensor characteristics.

If depth, target-plane geometry or reference orientation is unavailable, do not fabricate absolute spatial coordinates.

### Step 5: Quadrant Assignment

Determine the quadrant for each relevant bounding box using its associated keypoints and spatial reference.

Support two assignment modes:

**Geographic mode**

Assign quadrants relative to geographic north:

N, S, E, W, NE, NW, SE, SW.

**Structure-relative mode**

Assign quadrants relative to the circuit/pole reference orientation.

Use the configured mapping between structure-relative directions and geographic directions when available.

For phase detection, preserve the relationship between:

- Circuit
- Phase (R/Y/B)
- Keypoint
- Bounding box
- Assigned quadrant

Do not infer the phase identity from the quadrant. Phase identity must come from the model or configured domain rules.

### Step 6: Validation

Validate:

- Detection-to-telemetry association
- Keypoint confidence
- Camera orientation availability
- Spatial reference availability
- Rangefinder validity
- Projection validity
- Quadrant consistency

If the available information is insufficient, return `UNKNOWN` or `AMBIGUOUS` rather than forcing an assignment.

## Expected Output

Enrich detection results with spatial information.

```json
{
  "frame_id": "frame_001",
  "detections": [
    {
      "detection_id": "det_001",
      "class_name": "phase_R",
      "bbox": [100, 150, 250, 300],
      "confidence": 0.95,
      "keypoints": [
        {
          "name": "R",
          "x": 175,
          "y": 180,
          "confidence": 0.98
        }
      ],
      "spatial_assignment": {
        "quadrant": "NE",
        "assignment_mode": "geographic",
        "latitude": null,
        "longitude": null,
        "confidence": null,
        "status": "UNKNOWN",
        "reason": "Spatial projection not validated"
      }
    }
  ]
}
```

The example illustrates the output contract, not a valid spatial assignment. Never populate geographic coordinates or quadrant confidence without supporting calculations.

## Important Rules

- Use telemetry as the source of camera and aircraft orientation.
- Use keypoint coordinates to establish the spatial position of detected phases.
- Never assign quadrants using image pixel positions alone.
- Never assume aircraft heading equals camera heading.
- Account for gimbal yaw, pitch and roll.
- Respect the coordinate reference system and rotation conventions.
- Use calibrated camera intrinsics when performing geometric projection.
- Use valid rangefinder measurements only.
- Keep geographic and structure-relative quadrant assignments distinct.
- Preserve R/Y/B phase identity independently of quadrant identity.
- Do not force assignments when telemetry or spatial references are insufficient.
- Record the method and evidence behind every assignment.

## Code Quality

- Keep geometric transformations separate from detection processing.
- Reuse existing telemetry extraction and camera calibration functionality.
- Avoid unnecessary classes, functions and abstractions.
- Use explicit coordinate-system and angle conventions.
- Keep functions readable and independently testable.
- Do not duplicate telemetry parsing or normalization logic.

## Expected Result

A detection dataset enriched with spatial quadrant assignments, preserving the relationship between circuit, phase, bounding box, keypoints and drone telemetry.

The assignment must be traceable, reproducible and geometrically defensible.
