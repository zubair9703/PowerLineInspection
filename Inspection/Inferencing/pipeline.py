"""The passes over one clip: tower detection, phase detection, annotation.

Each model gets a pass of its own so it can be run as a separate activity. A pass
decodes the clip itself and streams its per-frame results to a JSONL file rather than
accumulating them in memory -- a full clip is ~1900 records. Frames are keyed by index,
so the later passes line their results up with the earlier ones.

References:
- OpenCV videoio -- VideoCapture, VideoWriter and the CAP_PROP_* properties read in
  `probe_video`: https://docs.opencv.org/4.x/dd/de7/group__videoio.html
- `mp4v` is the MPEG-4 Part 2 FourCC handed to `VideoWriter_fourcc`; the codes are
  registered at https://fourcc.org/codecs.php
- JSON Lines, the one-record-per-line format each pass streams to: https://jsonlines.org/
"""

import json

import cv2

from ..Detection_Visualisation.draw import (CIRCUIT_COLOR, TOWER_COLOR, draw_boxes,
                                            draw_legend, draw_phases)
from ..Detection_Visualisation.hud import draw_compass, draw_source_pointer
from .detector import detect_circuits, detect_towers

PROGRESS_EVERY = 50  # frames


def probe_video(video_path):
    """Frame rate, dimensions and frame count, without decoding anything."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"cannot open {video_path}")
    try:
        return {
            "fps": cap.get(cv2.CAP_PROP_FPS) or 30.0,
            "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            "frame_count": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
        }
    finally:
        cap.release()


def _read_frames(video_path, max_frames):
    """Yield (frame_index, frame) for the frames one pass covers."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"cannot open {video_path}")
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


def _round_boxes(boxes):
    """Boxes rounded to the precision the pixels actually carry."""
    return [[round(float(v), 1) for v in box] for box in boxes]


def _round_keypoints(keypoints):
    return [[[round(float(x), 1), round(float(y), 1), round(float(s), 3)] for x, y, s in kpts]
            for kpts in keypoints]


def run_tower_detection(video_path, model, device, config, detections_path, on_progress=None):
    """Stage 1: tower boxes for every frame, streamed to `detections_path`.

    `on_progress(frames_done, frames_target)` is called every 50 frames so the caller can
    heartbeat; this function itself knows nothing about Temporal.
    """
    target = _frame_target(probe_video(video_path), config.max_frames)
    n_frames = tower_hits = frames_with_tower = 0

    with open(detections_path, "w") as detections:
        for frame_idx, frame in _read_frames(video_path, config.max_frames):
            boxes = detect_towers(model, frame, device, config.tower_conf)
            detections.write(json.dumps({"frame_index": frame_idx,
                                         "tower_boxes": _round_boxes(boxes)}) + "\n")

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


def run_phase_detection(video_path, model, device, config, tower_detections_path,
                        detections_path, on_progress=None):
    """Stage 2: circuits and their phase keypoints, keyed off the stage-1 tower boxes.

    A frame the tower pass did not reach is treated as having no towers, which is what
    the gating and the cascade both already handle.
    """
    towers = read_detections(tower_detections_path)
    target = _frame_target(probe_video(video_path), config.max_frames)
    n_frames = circuit_hits = 0

    with open(detections_path, "w") as detections:
        for frame_idx, frame in _read_frames(video_path, config.max_frames):
            tower_boxes = towers.get(frame_idx, {}).get("tower_boxes", [])
            boxes, _, kpts = detect_circuits(model, frame, tower_boxes, device, config)
            detections.write(json.dumps({
                "frame_index": frame_idx,
                "circuit_boxes": _round_boxes(boxes),
                "phase_keypoints": _round_keypoints(kpts)}) + "\n")

            circuit_hits += len(boxes)
            n_frames += 1
            if on_progress and n_frames % PROGRESS_EVERY == 0:
                on_progress(n_frames, target)

    return {
        "frames_processed": n_frames,
        "circuit_detections": circuit_hits,
        "detections_path": str(detections_path),
    }


def _frame_record(frame_idx, pose, tower_boxes, circuit_boxes, keypoints):
    """One frame's detections from both models, with the camera pose they were seen from."""
    record = {
        "frame_index": frame_idx,
        "tower_count": len(tower_boxes),
        "circuit_count": len(circuit_boxes),
        "tower_boxes": tower_boxes,
        "circuit_boxes": circuit_boxes,
        "phase_keypoints": keypoints,
    }
    if pose is not None:
        record.update({
            "camera_lat": pose.lat,
            "camera_lon": pose.lon,
            "camera_alt": pose.alt,
            "speed_ms": round(pose.speed_ms, 3),
            "course_solved": pose.solved,
            "source_distance_m": round(pose.src_dist_m, 2),
            "source_bearing_deg": round(pose.src_bearing, 3),
        })
        if pose.has_course:
            record["course_deg"] = round(pose.yaw, 3)
            record["source_relative_deg"] = round(pose.src_rel, 3)
    return record


def run_annotation(video_path, camera_track, tower_detections_path, phase_detections_path,
                   output_video_path, detections_path, config, marker_icon, on_progress=None):
    """Draw both stages and the geo HUD onto every frame, and merge their results.

    This is the only pass that writes video, and `detections_path` is what the
    persistence step reads: one record per frame carrying the camera pose alongside the
    geometry from both models.
    """
    towers = read_detections(tower_detections_path)
    phases = read_detections(phase_detections_path)

    info = probe_video(video_path)
    target = _frame_target(info, config.max_frames)

    writer = cv2.VideoWriter(str(output_video_path), cv2.VideoWriter_fourcc(*"mp4v"),
                             info["fps"], (info["width"], info["height"]))
    if not writer.isOpened():
        raise RuntimeError(f"cannot open writer for {output_video_path}")

    n_frames = 0
    try:
        with open(detections_path, "w") as detections:
            for frame_idx, frame in _read_frames(video_path, config.max_frames):
                tower_boxes = towers.get(frame_idx, {}).get("tower_boxes", [])
                phase = phases.get(frame_idx, {})
                circuit_boxes = phase.get("circuit_boxes", [])
                keypoints = phase.get("phase_keypoints", [])
                pose = camera_track.pose(frame_idx) if config.show_geo_hud else None

                draw_boxes(frame, tower_boxes, TOWER_COLOR, "tower", thickness=3)
                draw_boxes(frame, circuit_boxes, CIRCUIT_COLOR, "circuit")
                draw_phases(frame, keypoints, config.kpt_conf)
                draw_legend(frame)

                if pose is not None and pose.has_course:
                    draw_compass(frame, pose)
                    draw_source_pointer(frame, pose, marker_icon)

                writer.write(frame)
                record = _frame_record(frame_idx, pose, tower_boxes, circuit_boxes, keypoints)
                detections.write(json.dumps(record) + "\n")

                n_frames += 1
                if on_progress and n_frames % PROGRESS_EVERY == 0:
                    on_progress(n_frames, target)
    finally:
        writer.release()

    return {
        "frames_processed": n_frames,
        "output_video_path": str(output_video_path),
        "detections_path": str(detections_path),
    }
