"""The passes over one media file: tower detection, phase detection, merge, annotation.

The media is an image or a video; an image is handled as a single frame with index 0.
Each model gets a pass of its own so it can be run as a separate activity. A pass
decodes the media itself and streams its per-frame results to a JSONL file rather than
accumulating them in memory -- a full clip is ~1900 records. Frames are keyed by index,
so the later passes line their results up with the earlier ones. The merge pass joins
the models' results without decoding anything; the annotation pass draws them and only
applies to a video.

References:
- OpenCV videoio -- VideoCapture, VideoWriter and the CAP_PROP_* properties read in
  `probe_media`: https://docs.opencv.org/4.x/dd/de7/group__videoio.html
- `mp4v` is the MPEG-4 Part 2 FourCC handed to `VideoWriter_fourcc`; the codes are
  registered at https://fourcc.org/codecs.php
- JSON Lines, the one-record-per-line format each pass streams to: https://jsonlines.org/
"""

import json

import cv2

from ..Detection_Visualisation.draw import (CIRCUIT_COLOR, TOWER_COLOR, draw_boxes,
                                            draw_legend, draw_phases)
from ..Detection_Visualisation.hud import draw_compass
from ..config import MEDIA_IMAGE, MEDIA_VIDEO
from ..Geolocation_Meta_Data_Extraction.circuit_assignment import (assign_circuits,
                                                                    consolidate_tracks)
from .detector import detect_circuits, detect_towers, reset_tracker

PROGRESS_EVERY = 50  # frames


def _read_image(image_path):
    image = cv2.imread(str(image_path))
    if image is None:
        raise RuntimeError(f"cannot read {image_path}")
    return image


def probe_media(media_path, media_type):
    """Frame rate, dimensions and frame count. An image is one frame with no frame rate."""
    if media_type == MEDIA_IMAGE:
        height, width = _read_image(media_path).shape[:2]
        return {"fps": None, "width": width, "height": height, "frame_count": 1}

    cap = cv2.VideoCapture(str(media_path))
    if not cap.isOpened():
        raise RuntimeError(f"cannot open {media_path}")
    try:
        return {
            "fps": cap.get(cv2.CAP_PROP_FPS) or 30.0,
            "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            "frame_count": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
        }
    finally:
        cap.release()


def _read_frames(media_path, media_type, max_frames):
    """Yield (frame_index, frame) for the frames one pass covers."""
    if media_type == MEDIA_IMAGE:
        yield 0, _read_image(media_path)
        return

    cap = cv2.VideoCapture(str(media_path))
    if not cap.isOpened():
        raise RuntimeError(f"cannot open {media_path}")
    try:
        n_frames = 0
        while max_frames is None or n_frames < max_frames:
            frame_idx = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
            ok, frame = cap.read()
            if not ok:
                break
            yield frame_idx, frame
            n_frames += 1
    finally:
        cap.release()


def _frame_target(info, max_frames):
    """How many frames the pass will cover, for progress reporting."""
    return info["frame_count"] if max_frames is None else min(info["frame_count"], max_frames)


def read_detections(detections_path):
    """A pass's JSONL keyed by frame index, so another pass can look a frame up."""
    with open(detections_path) as handle:
        return {record["frame_index"]: record
                for record in (json.loads(line) for line in handle if line.strip())}


def _label(name, track_id, sector=None):
    """A box caption: the name, then the track id and compass sector where known."""
    parts = [name, None if track_id is None else f"#{track_id}", sector]
    return " ".join(part for part in parts if part)


def _round_boxes(boxes):
    """Boxes rounded to the precision the pixels actually carry."""
    return [[round(float(v), 1) for v in box] for box in boxes]


def _round_scores(scores):
    return [round(float(score), 3) for score in scores]


def _round_keypoints(keypoints):
    return [[[round(float(x), 1), round(float(y), 1), round(float(s), 3)] for x, y, s in kpts]
            for kpts in keypoints]


def run_tower_detection(media_path, media_type, model, device, config, detections_path,
                        on_progress=None):
    """Stage 1: tower boxes and track ids for every frame, streamed to `detections_path`.

    `on_progress(frames_done, frames_target)` is called every 50 frames so the caller can
    heartbeat; this function itself knows nothing about Temporal.
    """
    target = _frame_target(probe_media(media_path, media_type), config.max_frames)
    n_frames = tower_hits = frames_with_tower = 0
    reset_tracker(model)

    with open(detections_path, "w") as detections:
        for frame_idx, frame in _read_frames(media_path, media_type, config.max_frames):
            boxes, confs, ids = detect_towers(model, frame, device, config)
            detections.write(json.dumps({"frame_index": frame_idx,
                                         "tower_boxes": _round_boxes(boxes),
                                         "tower_confidences": _round_scores(confs),
                                         "tower_ids": ids}) + "\n")

            tower_hits += len(boxes)
            frames_with_tower += int(len(boxes) > 0)
            n_frames += 1
            if on_progress and n_frames % PROGRESS_EVERY == 0:
                on_progress(n_frames, target)

    return {
        "frames_processed": n_frames,
        "frames_with_tower": frames_with_tower,
        "tower_detections": tower_hits,
        "detections_path": str(detections_path),
    }


def run_phase_detection(media_path, media_type, model, device, config,
                        tower_detections_path, detections_path, on_progress=None):
    """Stage 2: circuits and their phase keypoints, keyed off the stage-1 tower boxes.

    A frame the tower pass did not reach is treated as having no towers, which is what
    the gating and the cascade both already handle.
    """
    towers = read_detections(tower_detections_path)
    target = _frame_target(probe_media(media_path, media_type), config.max_frames)
    n_frames = circuit_hits = 0
    reset_tracker(model)

    with open(detections_path, "w") as detections:
        for frame_idx, frame in _read_frames(media_path, media_type, config.max_frames):
            tower_boxes = towers.get(frame_idx, {}).get("tower_boxes", [])
            boxes, confs, kpts, ids = detect_circuits(model, frame, tower_boxes, device, config)
            detections.write(json.dumps({
                "frame_index": frame_idx,
                "circuit_boxes": _round_boxes(boxes),
                "circuit_confidences": _round_scores(confs),
                "phase_keypoints": _round_keypoints(kpts),
                "circuit_ids": ids}) + "\n")

            circuit_hits += len(boxes)
            n_frames += 1
            if on_progress and n_frames % PROGRESS_EVERY == 0:
                on_progress(n_frames, target)

    return {
        "frames_processed": n_frames,
        "circuit_detections": circuit_hits,
        "detections_path": str(detections_path),
    }


def _circuit_assignments(towers, phases, camera_track, config):
    """{frame index: one assignment per circuit}, each track's agreed sector applied.

    Worked out for the whole media at once, because a track's sector depends on all of
    its frames. Without a camera track no frame has telemetry, and no circuit a sector.
    """
    assignments = {
        frame_idx: assign_circuits(
            towers.get(frame_idx, {}), phase,
            camera_track.record(frame_idx) if camera_track else None, config)
        for frame_idx, phase in phases.items()}
    consolidate_tracks(assignments.values(), config)
    return assignments


def _frame_record(frame_idx, pose, tower, phase, assignments):
    """One frame's detections from both models, with the telemetry they were seen from."""
    tower_boxes, circuit_boxes = tower.get("tower_boxes", []), phase.get("circuit_boxes", [])
    record = {
        "frame_index": frame_idx,
        "tower_count": len(tower_boxes),
        "circuit_count": len(circuit_boxes),
        "tower_boxes": tower_boxes,
        "tower_confidences": tower.get("tower_confidences"),
        "tower_ids": tower.get("tower_ids"),
        "circuit_boxes": circuit_boxes,
        "circuit_confidences": phase.get("circuit_confidences"),
        "circuit_ids": phase.get("circuit_ids"),
        "phase_keypoints": phase.get("phase_keypoints", []),
        "circuit_assignments": assignments,
    }
    if pose is not None:
        record.update({
            "telemetry": pose.record,
            "camera_lat": pose.lat,
            "camera_lon": pose.lon,
            "camera_alt": pose.alt,
            "speed_ms": pose.speed_ms,
            "heading_deg": pose.yaw,
        })
    return record


def run_merge(tower_detections_path, phase_detections_path, camera_track, detections_path,
              config):
    """Join both models' results into one record per frame, written to `detections_path`.

    Each circuit is given the compass sector of its tower it sits in, worked out from the
    telemetry and agreed across the frames of its track. `camera_track` is None for media
    without telemetry: the records then carry no camera pose and the circuits no sector.

    `detections_path` is what the persistence step stores and, for a video, what the
    annotation pass draws.
    Nothing is decoded here, so it costs the same for an image and a video.
    """
    towers = read_detections(tower_detections_path)
    phases = read_detections(phase_detections_path)
    assignments = _circuit_assignments(towers, phases, camera_track, config)

    frame_indices = sorted(set(towers) | set(phases))
    with open(detections_path, "w") as detections:
        for frame_idx in frame_indices:
            pose = camera_track.pose(frame_idx) if camera_track else None
            record = _frame_record(frame_idx, pose, towers.get(frame_idx, {}),
                                   phases.get(frame_idx, {}), assignments.get(frame_idx, []))
            detections.write(json.dumps(record) + "\n")

    return {"frames_processed": len(frame_indices), "detections_path": str(detections_path)}


def _draw_detections(frame, record, config):
    """Draw one frame's merged record onto it: boxes, phase points, legend and compass.

    Labels show the track id and, for a circuit, its compass sector, where known.
    """
    tower_boxes = record.get("tower_boxes", [])
    tower_ids = record.get("tower_ids") or [None] * len(tower_boxes)
    for box, track_id in zip(tower_boxes, tower_ids):
        draw_boxes(frame, [box], TOWER_COLOR, _label("tower", track_id), thickness=3)
    for box, circuit in zip(record.get("circuit_boxes", []),
                            record.get("circuit_assignments", [])):
        draw_boxes(frame, [box], CIRCUIT_COLOR,
                   _label("circuit", circuit["circuit_id"], circuit["quadrant"]))
    draw_phases(frame, record.get("phase_keypoints", []), config.kpt_conf)
    draw_legend(frame)

    heading = record.get("heading_deg")
    if config.show_geo_hud and heading is not None:
        draw_compass(frame, heading)


def run_annotation(video_path, detections_path, output_video_path, config, on_progress=None):
    """Draw the merged detections and the geo HUD onto every frame of a video.

    This is the only pass that writes video, and it only reads what `run_merge` wrote.
    """
    records = read_detections(detections_path)
    info = probe_media(video_path, MEDIA_VIDEO)
    target = _frame_target(info, config.max_frames)

    writer = cv2.VideoWriter(str(output_video_path), cv2.VideoWriter_fourcc(*"mp4v"),
                             info["fps"], (info["width"], info["height"]))
    if not writer.isOpened():
        raise RuntimeError(f"cannot open writer for {output_video_path}")

    n_frames = 0
    try:
        for frame_idx, frame in _read_frames(video_path, MEDIA_VIDEO, config.max_frames):
            _draw_detections(frame, records.get(frame_idx, {}), config)
            writer.write(frame)
            n_frames += 1
            if on_progress and n_frames % PROGRESS_EVERY == 0:
                on_progress(n_frames, target)
    finally:
        writer.release()

    return {"frames_processed": n_frames, "output_path": str(output_video_path)}

