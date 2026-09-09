"""Request and response models for the API."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class InspectionStarted(BaseModel):
    id: int
    workflow_id: str
    status: str


class InspectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    video_path: str
    source_geojson_path: str
    workflow_id: str | None
    run_id: str | None
    status: str
    device: str | None

    fps: float | None
    width: int | None
    height: int | None
    frame_count: int | None

    frames_processed: int | None
    frames_with_tower: int | None
    tower_detections: int | None
    circuit_detections: int | None

    telemetry_frames: int | None
    telemetry_fixes: int | None
    first_lat: float | None
    first_lon: float | None
    first_alt: float | None
    last_lat: float | None
    last_lon: float | None
    last_alt: float | None
    track_length_m: float | None
    source_distance_start_m: float | None
    source_distance_end_m: float | None
    distinct_positions: int | None
    telemetry_hz: float | None

    output_video_path: str | None
    error: str | None
    created_at: datetime
    completed_at: datetime | None


class FrameDetectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    frame_index: int
    camera_lat: float | None
    camera_lon: float | None
    camera_alt: float | None
    course_deg: float | None
    speed_ms: float | None
    course_solved: bool | None
    source_distance_m: float | None
    source_bearing_deg: float | None
    source_relative_deg: float | None
    tower_count: int
    circuit_count: int
    tower_boxes: list
    circuit_boxes: list
    phase_keypoints: list


class FramePage(BaseModel):
    inspection_id: int
    total: int
    offset: int
    limit: int
    frames: list[FrameDetectionRead]
