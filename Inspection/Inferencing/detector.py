"""Two-stage detection for one frame.

Stage 1 finds towers. Stage 2 finds circuits and their three phase keypoints, keyed off
the stage-1 boxes in one of two modes: a full-frame pose pass gated to the tower boxes,
or a cascade of one pass per tower crop.

References:
- Ultralytics pose task -- `result.keypoints.data` is (n, k, 3) of (x, y, score), the layout
  `unpack` assumes: https://docs.ultralytics.com/tasks/pose/
- Ultralytics predict mode -- the `conf`, `device` and `verbose` arguments, and the
  `boxes.xyxy` / `boxes.conf` result fields: https://docs.ultralytics.com/modes/predict/
- Running a second model over the first model's crops is the usual two-stage cascade:
  propose regions, then classify or refine within each. Girshick et al., "Rich feature
  hierarchies for accurate object detection and semantic segmentation", CVPR 2014:
  https://arxiv.org/abs/1311.2524
"""

import numpy as np

EMPTY = (np.zeros((0, 4), np.float32), np.zeros(0, np.float32), np.zeros((0, 3, 3), np.float32))


def unpack(result):
    boxes = result.boxes.xyxy.cpu().numpy()
    confs = result.boxes.conf.cpu().numpy()
    kpts = (result.keypoints.data.cpu().numpy()
            if result.keypoints is not None else np.zeros((len(boxes), 3, 3), np.float32))
    return boxes, confs, kpts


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


def detect_towers(model, frame, device, conf):
    """Stage 1: tower boxes for one frame."""
    return model.predict(frame, device=device, conf=conf, verbose=False)[0].boxes.xyxy.cpu().numpy()


def detect_circuits(model, frame, tower_boxes, device, config):
    """Stage 2: circuits + phase keypoints for one frame, in frame coordinates."""
    h, w = frame.shape[:2]

    if not config.phases_on_tower_crops:
        boxes, confs, kpts = unpack(
            model.predict(frame, device=device, conf=config.phase_conf, verbose=False)[0]
        )
        if config.gate_circuits_by_tower:
            keep = centers_inside(boxes, tower_boxes)
            boxes, confs, kpts = boxes[keep], confs[keep], kpts[keep]
        return boxes, confs, kpts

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
        boxes, confs, kpts = unpack(
            model.predict(crop, device=device, conf=config.phase_conf, verbose=False)[0]
        )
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
    return np.concatenate(all_boxes), np.concatenate(all_confs), np.concatenate(all_kpts)
