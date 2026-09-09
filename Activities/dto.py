"""Arguments passed between the workflows and their activities.

Kept free of heavy imports so a workflow can import it without pulling in torch or cv2.
"""

from dataclasses import dataclass
from typing import Any

# The registered workflow names. Kept here so the API can start a run without importing
# the workflow modules, which would pull torch into the API process.
INSPECTION_WORKFLOW = "InspectionWorkflow"
TOWER_WORKFLOW = "TowerDetectionWorkflow"
PHASE_WORKFLOW = "PhaseDetectionWorkflow"


@dataclass
class InspectionRequest:
    inspection_id: int
    video_path: str
    source_geojson_path: str
    max_frames: int | None = None
    device: str | None = None


@dataclass
class RunStarted:
    inspection_id: int
    workflow_id: str
    run_id: str
    device: str


@dataclass
class TelemetryParams:
    inspection_id: int
    video_path: str
    source_geojson_path: str
    fps: float


@dataclass
class TowerDetectionParams:
    inspection_id: int
    video_path: str
    device: str
    max_frames: int | None = None


@dataclass
class PhaseDetectionParams:
    inspection_id: int
    video_path: str
    tower_detections_path: str
    device: str
    max_frames: int | None = None


@dataclass
class AnnotationParams:
    inspection_id: int
    video_path: str
    source_geojson_path: str
    track_path: str
    tower_detections_path: str
    phase_detections_path: str
    fps: float
    max_frames: int | None = None


@dataclass
class PersistParams:
    inspection_id: int
    detections_path: str
    telemetry_summary: dict[str, Any]
    detection_summary: dict[str, Any]


@dataclass
class InspectionResult:
    inspection_id: int
    output_video_path: str
    frames_processed: int
    frames_persisted: int
