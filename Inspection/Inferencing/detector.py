"""Two-stage detection for one frame.

Stage 1 finds towers. Stage 2 finds circuits and their three phase keypoints, keyed off
the stage-1 boxes in one of two modes: a full-frame pose pass gated to the tower boxes,
or a cascade of one pass per tower crop.

Full-frame passes are tracked with BoT-SORT, so a tower or circuit keeps one track id
from frame to frame. Each model holds its own tracker; `reset_tracker` clears it before a
new clip. Tracking returns only the detections it has confirmed as tracks, so a new
object first appears one frame late. The cascade is not tracked: its crops move with the
tower, so their coordinates mean nothing to a tracker.

References:
- Ultralytics pose task -- `result.keypoints.data` is (n, k, 3) of (x, y, score), the layout
  `unpack` assumes: https://docs.ultralytics.com/tasks/pose/
- Ultralytics predict mode -- the `conf`, `device` and `verbose` arguments, and the
  `boxes.xyxy` / `boxes.conf` result fields: https://docs.ultralytics.com/modes/predict/
- Ultralytics track mode -- `tracker`, `persist` and the `boxes.id` result field:
  https://docs.ultralytics.com/modes/track/
- Aharon, Orfaig and Bobrovsky, "BoT-SORT: Robust Associations Multi-Pedestrian
  Tracking", 2022 -- Kalman-filter tracking with camera-motion compensation:
  https://arxiv.org/abs/2206.14651
- Running a second model over the first model's crops is the usual two-stage cascade:
  propose regions, then classify or refine within each. Girshick et al., "Rich feature
  hierarchies for accurate object detection and semantic segmentation", CVPR 2014:
  https://arxiv.org/abs/1311.2524
"""

import numpy as np

EMPTY = (np.zeros((0, 4), np.float32), np.zeros(0, np.float32),
         np.zeros((0, 3, 3), np.float32), [])


def reset_tracker(model):
    """Forget the tracks of the previous clip, so ids start again from 1."""
    for tracker in getattr(model.predictor, "trackers", []):
        tracker.reset()


def _infer(model, frame, device, conf, tracker):
    """One pass of a model over a frame, tracked when a tracker is named."""
    if tracker is None:
        return model.predict(frame, device=device, conf=conf, verbose=False)[0]
    return model.track(frame, device=device, conf=conf, tracker=tracker, persist=True,
                       verbose=False)[0]


def _track_ids(result):
    """One track id per box, None where the box is not part of a track."""
    if result.boxes.id is None:
        return [None] * len(result.boxes)
    return [int(track_id) for track_id in result.boxes.id.tolist()]


def unpack(result):
    boxes = result.boxes.xyxy.cpu().numpy()
    confs = result.boxes.conf.cpu().numpy()
    kpts = (result.keypoints.data.cpu().numpy()
            if result.keypoints is not None else np.zeros((len(boxes), 3, 3), np.float32))
    return boxes, confs, kpts, _track_ids(result)


def centers_inside(boxes, tower_boxes):
    """Boolean mask: box centre lies inside at least one tower box."""
    if len(boxes) == 0:
        return np.zeros(0, dtype=bool)
    if len(tower_boxes) == 0:
        return np.zeros(len(boxes), dtype=bool)
    cx = (boxes[:, 0] + boxes[:, 2]) / 2
    cy = (boxes[:, 1] + boxes[:, 3]) / 2
    t = np.asarray(tower_boxes)
    hit = ((cx[:, None] >= t[None, :, 0]) & (cx[:, None] <= t[None, :, 2])
           & (cy[:, None] >= t[None, :, 1]) & (cy[:, None] <= t[None, :, 3]))
    return hit.any(axis=1)


def detect_towers(model, frame, device, config):
    """Stage 1: (tower boxes, their scores, their track ids) for one frame."""
    result = _infer(model, frame, device, config.tower_conf, config.tracker)
    return (result.boxes.xyxy.cpu().numpy(), result.boxes.conf.cpu().numpy(),
            _track_ids(result))


def detect_circuits(model, frame, tower_boxes, device, config):
    """Stage 2: circuit boxes, scores, phase keypoints and track ids, in frame coordinates."""
    h, w = frame.shape[:2]

    if not config.phases_on_tower_crops:
        boxes, confs, kpts, ids = unpack(
            _infer(model, frame, device, config.phase_conf, config.tracker))
        if config.gate_circuits_by_tower:
            keep = centers_inside(boxes, tower_boxes)
            boxes, confs, kpts = boxes[keep], confs[keep], kpts[keep]
            ids = [track_id for track_id, kept in zip(ids, keep) if kept]
        return boxes, confs, kpts, ids

    # Cascade: one pose pass per tower crop, results shifted back to the full frame.
    all_boxes, all_confs, all_kpts = [], [], []
    for x1, y1, x2, y2 in tower_boxes:
        x1 = max(0, int(x1) - config.crop_pad)
        y1 = max(0, int(y1) - config.crop_pad)
        x2 = min(w, int(x2) + config.crop_pad)
        y2 = min(h, int(y2) + config.crop_pad)
        crop = frame[y1:y2, x1:x2]
        if crop.size == 0:
            continue
        boxes, confs, kpts, _ = unpack(
            _infer(model, crop, device, config.phase_conf, None))
        if len(boxes) == 0:
            continue
        boxes[:, [0, 2]] += x1
        boxes[:, [1, 3]] += y1
        kpts[..., 0] += x1
        kpts[..., 1] += y1
        all_boxes.append(boxes)
        all_confs.append(confs)
        all_kpts.append(kpts)

    if not all_boxes:
        return EMPTY
    boxes = np.concatenate(all_boxes)
    return boxes, np.concatenate(all_confs), np.concatenate(all_kpts), [None] * len(boxes)
