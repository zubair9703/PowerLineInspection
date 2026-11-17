"""Request and response models for the API."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class InspectionCreate(BaseModel):
    # A field the request does not have, such as the region of earlier versions, is
    # refused rather than ignored: the region now comes from the path alone.
    model_config = ConfigDict(extra="forbid")

    # The dataset, named <voltage>_Tower_<id>_Site_<name>, inside the folder of its region:
    # an S3 path (s3://bucket/.../<region>/<dataset>) or a folder on the server
    # (.../<region>/<dataset>).
    source_path: str
    max_frames: int | None = None       # videos only; the whole clip by default
    # Optional: the stretch of line the tower stands on, from where to where, in any
    # wording. It is kept with the inspection and shown in its document and its report.
    from_to: str | None = Field(default=None, max_length=255)


class InspectionStarted(BaseModel):
    inspection_id: str
    workflow_id: str
    status: str


class MediaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    inspection_id: str | None
    category: str | None
    spectrum: str | None
    media_path: str
    media_type: str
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

    output_path: str | None
    error: str | None
    created_at: datetime
    completed_at: datetime | None


class InspectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    inspection_id: str
    source_path: str
    local_path: str | None
    from_to: str | None
    result_path: str | None
    report_path: str | None
    workflow_id: str | None
    status: str
    error: str | None
    created_at: datetime
    completed_at: datetime | None


class InspectionDetail(InspectionRead):
    media: list[MediaRead]


class FrameDetectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    frame_index: int
    tower_count: int
    circuit_count: int
    tower_boxes: list
    tower_confidences: list | None
    tower_ids: list | None
    circuit_boxes: list
    circuit_confidences: list | None
    circuit_ids: list | None
    phase_keypoints: list
    circuit_assignments: list | None


class ComponentDetectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    media_id: int
    inspection_id: str | None
    image_id: str
    inference_mode: str
    ml_detections: list | None
    openai_detections: list
    component_count: int
    openai_message: str
    openai_model: str | None
    openai_input_tokens: int | None
    openai_cached_input_tokens: int | None
    openai_output_tokens: int | None
    created_at: datetime


class CircuitPhaseDetectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    media_id: int
    inspection_id: str | None
    image_id: str
    inference_mode: str
    ml_detections: list | None
    openai_detections: list
    circuit_count: int
    openai_message: str
    openai_model: str | None
    openai_input_tokens: int | None
    openai_cached_input_tokens: int | None
    openai_output_tokens: int | None
    workflow_id: str | None
    run_id: str | None
    created_at: datetime


class EarthPeakDetectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    media_id: int
    inspection_id: str | None
    image_id: str
    earth_peaks: list
    earth_peak_count: int
    camera_yaw_deg: float | None
    openai_message: str
    openai_model: str | None
    openai_input_tokens: int | None
    openai_cached_input_tokens: int | None
    openai_output_tokens: int | None
    workflow_id: str | None
    run_id: str | None
    created_at: datetime


class ImageTelemetryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    media_id: int
    inspection_id: str | None
    captured_at: datetime | None
    validation_status: str
    latitude: float | None
    longitude: float | None
    altitude: float | None
    relative_altitude: float | None
    flight_heading: float | None
    flight_pitch: float | None
    flight_roll: float | None
    gimbal_yaw: float | None
    gimbal_pitch: float | None
    gimbal_roll: float | None
    rangefinder_distance: float | None
    rangefinder_valid: bool | None
    target_latitude: float | None
    target_longitude: float | None
    target_altitude: float | None
    focal_length: float | None
    record: dict
    created_at: datetime


class VideoTelemetrySummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    media_id: int
    inspection_id: str | None
    telemetry_frames: int | None
    telemetry_fixes: int | None
    first_lat: float | None
    first_lon: float | None
    first_alt: float | None
    last_lat: float | None
    last_lon: float | None
    last_alt: float | None
    track_length_m: float | None
    distinct_positions: int | None
    telemetry_hz: float | None


class VideoTelemetryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    frame_index: int
    timestamp_s: float | None
    validation_status: str | None
    latitude: float | None
    longitude: float | None
    altitude: float | None
    relative_altitude: float | None
    flight_heading: float | None
    flight_pitch: float | None
    flight_roll: float | None
    gimbal_yaw: float | None
    gimbal_pitch: float | None
    gimbal_roll: float | None
    ground_speed: float | None
    vertical_speed: float | None
    focal_length: float | None
    record: dict | None


class VideoTelemetryPage(BaseModel):
    media_id: int
    inspection_id: str | None
    total: int
    offset: int
    limit: int
    frames: list[VideoTelemetryRead]


class FramePage(BaseModel):
    media_id: int
    inspection_id: str | None
    total: int
    offset: int
    limit: int
    frames: list[FrameDetectionRead]
