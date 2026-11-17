"""Arguments passed between the workflows and their activities.

Kept free of heavy imports so a workflow can import it without pulling in torch or cv2.

An inspection is started from a dataset: a folder of media recorded at one tower. It is
known everywhere by its inspection ID (`inspection_id`), such as
`TOWER_2-400KV-SITE_B-KAMALANGA`. The dataset is copied to the local input directory, and
each of its media files then gets a run of its own, known by `media_id`.

A run inspects one media file, an image or a video. `media_type` says which, with the
values of `Inspection.config.MEDIA_IMAGE` and `MEDIA_VIDEO`; it follows from the directory
of the dataset the file is in. `max_frames` only applies to a video.

Telemetry is read from the media itself: a video's metadata track, or the metadata a
camera still carries. Media without any, such as a clip cut from a recording or a frame
saved from one, can have its telemetry in a JSON file beside it (`telemetry_path`), which
is read when the media carries none.
"""

from dataclasses import dataclass
from typing import Any

# The registered workflow names. Kept here so the API can start a run without importing
# the workflow modules, which would pull torch into the API process.
DATASET_WORKFLOW = "InspectionDatasetWorkflow"
INSPECTION_WORKFLOW = "InspectionWorkflow"
TOWER_WORKFLOW = "TowerDetectionWorkflow"
PHASE_WORKFLOW = "PhaseDetectionWorkflow"
COMPONENT_WORKFLOW = "ComponentDetectionWorkflow"
EARTH_PEAK_WORKFLOW = "EarthPeakDetectionWorkflow"
REPORT_WORKFLOW = "InspectionReportWorkflow"


@dataclass
class DatasetRequest:
    inspection_id: str
    source_path: str                    # the folder the dataset is ingested from
    max_frames: int | None = None


@dataclass
class DatasetResult:
    inspection_id: str
    local_path: str
    media_total: int                    # every media file of the dataset, thermal included
    media_processed: int                # the files that went through their models
    result_path: str | None = None      # the inspection document; None when it was not built
    report_path: str | None = None      # the client's report (PDF); None when it was not made
    uploaded: list[str] | None = None   # the S3 paths the output was uploaded to
    run_files_uploaded: int = 0         # how many files of the runs went to S3


@dataclass
class MediaRequest:
    media_id: int
    media_path: str
    media_type: str
    max_frames: int | None = None
    telemetry_path: str | None = None   # the telemetry file beside the media, where there is one
    detect_earth_peaks: bool = False    # images of the tower, when the backend has it enabled
    circuit_phase_agent: bool = False   # the same: the vision model's check of the circuits


@dataclass
class RunStarted:
    media_id: int
    workflow_id: str
    run_id: str


@dataclass
class TelemetryParams:
    media_id: int
    media_path: str
    media_type: str
    width: int
    height: int
    fps: float | None = None            # None for an image
    telemetry_path: str | None = None   # read when the media carries no telemetry


@dataclass
class TowerDetectionParams:
    media_id: int
    media_path: str
    media_type: str
    max_frames: int | None = None


@dataclass
class PhaseDetectionParams:
    media_id: int
    media_path: str
    media_type: str
    tower_detections_path: str
    max_frames: int | None = None
    openai_agent: bool = False          # the vision model checks the circuits afterwards


@dataclass
class CircuitPhasePersistParams:
    media_id: int
    result_path: str
    workflow_id: str
    run_id: str


@dataclass
class ComponentDetectionParams:
    media_id: int
    image_path: str
    telemetry_path: str | None = None   # read when the image carries no telemetry


@dataclass
class EarthPeakParams:
    media_id: int
    image_path: str
    tower_detections_path: str
    telemetry_path: str | None = None   # the run's telemetry cache; None without telemetry


@dataclass
class EarthPeakPersistParams:
    media_id: int
    earth_peaks_path: str
    workflow_id: str
    run_id: str


@dataclass
class ComponentPersistParams:
    media_id: int
    components_path: str
    telemetry_path: str | None = None   # None when the image carries no telemetry


@dataclass
class MergeParams:
    media_id: int
    media_path: str
    tower_detections_path: str
    phase_detections_path: str
    telemetry_path: str | None = None   # None for media without telemetry


@dataclass
class AnnotationParams:
    media_id: int
    video_path: str
    detections_path: str
    max_frames: int | None = None


@dataclass
class PersistParams:
    media_id: int
    media_type: str
    detections_path: str
    telemetry_summary: dict[str, Any]
    detection_summary: dict[str, Any]


@dataclass
class MediaResult:
    media_id: int
    output_path: str | None             # the annotated video; None for an image
    frames_processed: int
    frames_persisted: int
