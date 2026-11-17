"""Inspection API routes.

An inspection is started from a dataset, under `/inspections`, and is known everywhere by
its inspection ID, such as `TOWER_2-400KV-SITE_B-KAMALANGA`. The results of each of its
media files are read under `/media`, by the file's media id; every one of them carries
the inspection ID as well.
"""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query

import settings
from Activities.dto import DATASET_WORKFLOW, DatasetRequest
from Database.Services import DuplicateInspection, InspectionService, MediaService
from Inspection.Input_Ingestion.inspection_id import normalize_inspection_id, parse_dataset_name

from .dependencies import get_session, get_temporal_client
from .schemas import (CircuitPhaseDetectionRead, ComponentDetectionRead,
                      EarthPeakDetectionRead, FrameDetectionRead, FramePage,
                      ImageTelemetryRead, InspectionCreate, InspectionDetail, InspectionRead,
                      InspectionStarted, MediaRead, VideoTelemetryPage, VideoTelemetryRead,
                      VideoTelemetrySummaryRead)

inspections = APIRouter(prefix="/inspections", tags=["inspections"])
media = APIRouter(prefix="/media", tags=["media"])


@inspections.post("", response_model=InspectionStarted, status_code=201)
async def start_inspection(body: InspectionCreate, session=Depends(get_session)):
    """Start the inspection of a dataset.

    The dataset is named by its S3 path, s3://bucket/.../<region>/<dataset>, or by a
    folder on the server, .../<region>/<dataset>. Everything the inspection ID needs is
    read from that path: the dataset folder's name gives the tower, voltage and site, and
    the folder it is stored in is its region. Nothing is downloaded or inferred here: the
    workflow brings the dataset in, checks it against the input contract and runs its
    media, and reports what it finds on the inspection.

    `from_to` is optional: the stretch of line the tower stands on. It is stored with the
    inspection as it was given, and appears in the inspection document and the report.
    """
    if body.source_path.startswith("s3://"):
        source = body.source_path.rstrip("/")
        bucket, *folders = source.removeprefix("s3://").split("/")
    else:
        path = Path(body.source_path)
        source = str(path if path.is_absolute() else settings.ROOT / path)
        folders = Path(source).parts[1:]            # without the root
    if len(folders) < 2:
        raise HTTPException(
            status_code=422,
            detail=f"{body.source_path} has no region folder: the dataset has to be "
                   "inside the folder of its region, as .../<region>/<dataset>")
    region, name = folders[-2], folders[-1]
    try:
        tower, voltage, site = parse_dataset_name(name)
        inspection_id = normalize_inspection_id(tower, voltage, site, region)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    service = InspectionService(session)
    try:
        from_to = (body.from_to or "").strip() or None       # blank counts as not given
        inspection = service.start_inspection(inspection_id, source, from_to)
    except DuplicateInspection as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    workflow_id = f"inspection-{inspection_id}"
    client = await get_temporal_client()
    await client.start_workflow(
        DATASET_WORKFLOW,
        DatasetRequest(inspection_id=inspection_id, source_path=source,
                       max_frames=body.max_frames),
        id=workflow_id,
        task_queue=settings.TEMPORAL_TASK_QUEUE)

    service.attach_workflow(inspection_id, workflow_id)
    return InspectionStarted(inspection_id=inspection_id, workflow_id=workflow_id,
                             status=inspection.status)


@inspections.get("", response_model=list[InspectionRead])
def list_inspections(limit: int = Query(50, le=200), offset: int = 0,
                     session=Depends(get_session)):
    return InspectionService(session).list_inspections(limit, offset)


@inspections.get("/{inspection_id}", response_model=InspectionDetail)
def get_inspection(inspection_id: str, session=Depends(get_session)):
    """An inspection and the run of each of its media files."""
    inspection = InspectionService(session).get_inspection(inspection_id)
    if inspection is None:
        raise HTTPException(status_code=404, detail="inspection not found")
    return InspectionDetail.model_validate(inspection)


@media.get("", response_model=list[MediaRead])
def list_media(limit: int = Query(50, le=200), offset: int = 0,
               session=Depends(get_session)):
    return MediaService(session).list_media(limit, offset)


@media.get("/{media_id}", response_model=MediaRead)
def get_media(media_id: int, session=Depends(get_session)):
    """One media file of an inspection, and its run."""
    row = MediaService(session).get_media(media_id)
    if row is None:
        raise HTTPException(status_code=404, detail="media not found")
    return row


@media.get("/{media_id}/frames", response_model=FramePage)
def get_frames(media_id: int, limit: int = Query(200, le=1000), offset: int = 0,
               session=Depends(get_session)):
    service = MediaService(session)
    row = service.get_media(media_id)
    if row is None:
        raise HTTPException(status_code=404, detail="media not found")
    frames = service.get_frames(media_id, limit, offset)
    return FramePage(media_id=media_id, inspection_id=row.inspection_id,
                     total=service.count_frames(media_id),
                     offset=offset, limit=limit,
                     frames=[FrameDetectionRead.model_validate(f) for f in frames])


@media.get("/{media_id}/components", response_model=ComponentDetectionRead)
def get_components(media_id: int, session=Depends(get_session)):
    """The component detection of an image run."""
    detection = MediaService(session).get_component_detection(media_id)
    if detection is None:
        raise HTTPException(status_code=404,
                            detail="no component detection for this media")
    return detection


@media.get("/{media_id}/circuit-phases", response_model=CircuitPhaseDetectionRead)
def get_circuit_phases(media_id: int, session=Depends(get_session)):
    """The circuits and phase points the vision model gave for an image of the tower,
    beside the ones the circuit and phase model proposed."""
    detection = MediaService(session).get_circuit_phase_detection(media_id)
    if detection is None:
        raise HTTPException(status_code=404,
                            detail="no circuit and phase detection for this media")
    return detection


@media.get("/{media_id}/earth-peaks", response_model=EarthPeakDetectionRead)
def get_earth_peaks(media_id: int, session=Depends(get_session)):
    """The earth peaks located on an image of the tower."""
    detection = MediaService(session).get_earth_peak_detection(media_id)
    if detection is None:
        raise HTTPException(status_code=404,
                            detail="no earth-peak detection for this media")
    return detection


@media.get("/{media_id}/image-telemetry", response_model=ImageTelemetryRead)
def get_image_telemetry(media_id: int, session=Depends(get_session)):
    """The telemetry of the still or zoomed image of a run."""
    telemetry = MediaService(session).get_image_telemetry(media_id)
    if telemetry is None:
        raise HTTPException(status_code=404, detail="no image telemetry for this media")
    return telemetry


@media.get("/{media_id}/video-telemetry", response_model=VideoTelemetryPage)
def get_video_telemetry(media_id: int, limit: int = Query(200, le=1000), offset: int = 0,
                        session=Depends(get_session)):
    """The per-frame telemetry of a video run, a page at a time."""
    service = MediaService(session)
    row = service.get_media(media_id)
    if row is None:
        raise HTTPException(status_code=404, detail="media not found")
    frames = service.get_video_telemetry(media_id, limit, offset)
    return VideoTelemetryPage(media_id=media_id, inspection_id=row.inspection_id,
                              total=service.count_video_telemetry(media_id),
                              offset=offset, limit=limit,
                              frames=[VideoTelemetryRead.model_validate(f) for f in frames])


@media.get("/{media_id}/video-telemetry/summary",
            response_model=VideoTelemetrySummaryRead)
def get_video_telemetry_summary(media_id: int, session=Depends(get_session)):
    """The summary of a video run's flight track."""
    summary = MediaService(session).get_telemetry_summary(media_id)
    if summary is None:
        raise HTTPException(status_code=404,
                            detail="no telemetry summary for this media")
    return summary
