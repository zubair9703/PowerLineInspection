---
name: telemetry-extraction
description: Extract, synchronize, normalize, validate, and preserve telemetry and geospatial metadata from drone images and videos. Use whenever processing drone media or preparing metadata for downstream geospatial analysis.
---

# Telemetry Extraction

## Objective

Extract all available telemetry and geospatial metadata from drone images and videos. Preserve the original metadata and create a normalized, machine-readable telemetry record for every image and video frame.

## Supported Metadata

Extract the following wherever available.

### 1. Camera Metadata
- Camera make and model
- Image dimensions and resolution
- Focal length
- Sensor information, if available
- Exposure settings
- Image timestamp
- Camera orientation

### 2. Gimbal Metadata
- Gimbal yaw
- Gimbal pitch
- Gimbal roll
- Gimbal orientation mode
- Gimbal stabilization status, if available

### 3. Flight Telemetry
- Aircraft yaw / heading
- Aircraft pitch
- Aircraft roll
- Flight altitude
- Relative altitude
- Absolute altitude
- Ground speed
- Vertical speed
- Flight direction
- GPS coordinates
- GPS accuracy, if available

### 4. Rangefinder Metadata
- Rangefinder distance
- Distance measurement source
- Measurement timestamp
- Measurement validity/status

### 5. Additional Metadata
- GPS latitude and longitude
- GPS altitude
- Coordinate reference system, if known
- Flight timestamp
- Frame timestamp
- Camera-to-aircraft orientation relationship
- Drone manufacturer and model
- Battery information, if available
- Other available sensor telemetry

## Extraction Sources

Inspect all available metadata sources rather than relying only on EXIF.

Possible sources include:

- EXIF metadata
- XMP metadata
- DJI-specific metadata
- Video embedded metadata
- Video subtitle telemetry tracks (SRT)
- Manufacturer-specific flight logs
- Embedded sensor streams
- External telemetry files, when supplied

Use appropriate libraries and tools based on the actual media format.

## Processing Workflow

1. Identify the media type and format.
2. Inspect available metadata streams.
3. Extract all available telemetry.
4. Preserve original/raw metadata.
5. Normalize extracted values into a consistent schema.
6. For videos, synchronize telemetry with individual video frames using timestamps.
7. Associate each frame with the closest valid telemetry sample or interpolate between valid samples when appropriate.
8. Validate coordinate ranges, timestamps, orientations and measurement values.
9. Record missing, invalid or unavailable fields explicitly.
10. Make the normalized metadata available to downstream inspection modules.

## Output Structure

Use a consistent metadata schema.

```json
{
  "media_id": "uuid",
  "media_type": "image",
  "timestamp": null,
  "camera": {
    "make": null,
    "model": null,
    "focal_length": null,
    "width": null,
    "height": null
  },
  "gps": {
    "latitude": null,
    "longitude": null,
    "altitude": null
  },
  "flight": {
    "heading": null,
    "pitch": null,
    "roll": null,
    "altitude": null,
    "relative_altitude": null,
    "ground_speed": null,
    "vertical_speed": null
  },
  "gimbal": {
    "yaw": null,
    "pitch": null,
    "roll": null
  },
  "rangefinder": {
    "distance": null,
    "unit": "m",
    "valid": null
  },
  "metadata_source": [],
  "raw_metadata_reference": null,
  "validation_status": null
}
```

For videos, maintain a separate telemetry record for each frame, including:

- Frame number
- Frame timestamp
- Associated telemetry sample
- Interpolation status
- Telemetry validity

## Important Rules

- Never assume missing telemetry values.
- Never replace unavailable values with zero.
- Preserve original units and record normalized units.
- Clearly distinguish aircraft orientation from gimbal orientation.
- Do not confuse relative altitude with absolute altitude.
- Maintain timestamp accuracy when synchronizing video frames.
- Do not interpolate across large telemetry gaps or invalid samples.
- Preserve raw metadata for traceability.
- Record the source of every extracted telemetry field.
- Support different drone manufacturers and metadata formats without hardcoding a single vendor.
- Keep extraction logic independent of FastAPI and Temporal.

## Code Quality

- Prefer simple, reusable functions.
- Do not create unnecessary classes, functions or abstractions.
- Keep parsing, normalization and validation logically separated.
- Use meaningful variable names and clear type annotations.
- Handle unsupported formats and corrupted metadata gracefully.
- Do not silently discard metadata extraction errors.

## Expected Result

A normalized telemetry dataset linked to the original media and, for videos, synchronized with individual frames. This dataset must be usable by downstream geolocation, keypoint detection and quadrant assignment modules.
