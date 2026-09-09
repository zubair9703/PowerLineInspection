"""Inspection API routes."""

from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

import settings
from Activities.dto import INSPECTION_WORKFLOW, InspectionRequest
from Database.Services import InspectionService
from Inspection.Geolocation_Meta_Data_Extraction.geodesy import read_source

from .dependencies import get_session, get_temporal_client
from .schemas import (FrameDetectionRead, FramePage, InspectionRead, InspectionStarted)

router = APIRouter(prefix="/inspections", tags=["inspections"])

VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi", ".m4v"}
SOURCE_SUFFIXES = {".geojson", ".json"}
CHUNK = 1024 * 1024


async def _save_upload(upload, suffixes, kind):
    """Stream an upload to disk.

    Read in chunks rather than all at once: the clips run to hundreds of megabytes, and
    holding one in memory to write it back out again serves no purpose.
    """
    name = Path(upload.filename or "").name          # ignore any directory the client sent
    if Path(name).suffix.lower() not in suffixes:
        raise HTTPException(status_code=415,
                            detail=f"unsupported {kind} type: {name or '(no filename)'}")

    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    target = settings.UPLOAD_DIR / f"{uuid4().hex}_{name}"
    with open(target, "wb") as out:
        while chunk := await upload.read(CHUNK):
            out.write(chunk)

    if target.stat().st_size == 0:
        target.unlink()
        raise HTTPException(status_code=400, detail=f"uploaded {kind} is empty")
    return target


def _existing_video(video_path):
    """A path already on the server, taken as relative to the video directory."""
    path = Path(video_path)
    if not path.is_absolute():
        path = settings.VIDEO_DIR / path
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"video not found: {path}")
    return path


async def _resolve_source(upload, source_path):
    """The source location: uploaded, named on the server, or the configured default.

    Whichever it is, it is parsed here. A source that is not a GeoJSON point costs the
    whole clip to discover otherwise, and only once the workflow is already running.
    """
    if upload is not None:
        path = await _save_upload(upload, SOURCE_SUFFIXES, "source location")
    else:
        path = Path(source_path or settings.SOURCE_GEOJSON)
        if not path.exists():
            raise HTTPException(status_code=404, detail=f"source location not found: {path}")

    try:
        read_source(path)
    except Exception as exc:
        if upload is not None:
            path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail=f"source location is not a GeoJSON point feature: {exc}") from exc
    return path


@router.post("", response_model=InspectionStarted, status_code=201)
async def start_inspection(file: UploadFile | None = File(None),
                           source_location: UploadFile | None = File(None),
                           video_path: str | None = Form(None),
                           source_geojson_path: str | None = Form(None),
                           max_frames: int | None = Form(None),
                           device: str | None = Form(None),
                           session=Depends(get_session)):
    """Start an inspection from an uploaded video and source location.

    Either half may instead name a file already on the server; the source location falls
    back to the configured default when neither is given.
    """
    if (file is None) == (video_path is None):
        raise HTTPException(
            status_code=400,
            detail="provide either a video file or a video_path, not both and not neither")
    if source_location is not None and source_geojson_path is not None:
        raise HTTPException(
            status_code=400,
            detail="provide either a source_location file or a source_geojson_path, not both")

    # The source is small and is parsed up front, so a bad one fails before a large
    # video is written to disk.
    source = await _resolve_source(source_location, source_geojson_path)
    try:
        video = (await _save_upload(file, VIDEO_SUFFIXES, "video") if file is not None
                 else _existing_video(video_path))
    except HTTPException:
        if source_location is not None:
            source.unlink(missing_ok=True)   # do not leave the upload behind
        raise

    service = InspectionService(session)
    inspection = service.create_inspection(str(video), str(source))
    session.flush()

    workflow_id = f"inspection-{inspection.id}"
    client = await get_temporal_client()
    await client.start_workflow(
        INSPECTION_WORKFLOW,
        InspectionRequest(inspection_id=inspection.id,
                          video_path=str(video),
                          source_geojson_path=str(source),
                          max_frames=max_frames,
                          device=device),
        id=workflow_id,
        task_queue=settings.TEMPORAL_TASK_QUEUE)

    service.attach_workflow(inspection.id, workflow_id)
    return InspectionStarted(id=inspection.id, workflow_id=workflow_id,
                             status=inspection.status)


@router.get("", response_model=list[InspectionRead])
def list_inspections(limit: int = Query(50, le=200), offset: int = 0,
                     session=Depends(get_session)):
    return InspectionService(session).list_inspections(limit, offset)


@router.get("/{inspection_id}", response_model=InspectionRead)
def get_inspection(inspection_id: int, session=Depends(get_session)):
    inspection = InspectionService(session).get_inspection(inspection_id)
    if inspection is None:
        raise HTTPException(status_code=404, detail="inspection not found")
    return inspection


@router.get("/{inspection_id}/frames", response_model=FramePage)
def get_frames(inspection_id: int, limit: int = Query(200, le=1000), offset: int = 0,
               session=Depends(get_session)):
    service = InspectionService(session)
    if service.get_inspection(inspection_id) is None:
        raise HTTPException(status_code=404, detail="inspection not found")
    frames = service.get_frames(inspection_id, limit, offset)
    return FramePage(inspection_id=inspection_id,
                     total=service.count_frames(inspection_id),
                     offset=offset, limit=limit,
                     frames=[FrameDetectionRead.model_validate(f) for f in frames])
