"""Detection overlays: tower and circuit boxes, phase keypoints, and the legend.

Both models predict a single class with id 0, so Ultralytics would colour them
identically. Drawing by hand keeps the two stages visually distinct and lets each phase
keypoint carry its own colour and label.

References:
- OpenCV drawing functions -- `rectangle`, `putText`, `getTextSize`, `circle` and the
  LINE_AA flag: https://docs.opencv.org/4.x/d6/d6e/group__imgproc__draw.html
- Ultralytics plots by class id, so two single-class models would both draw as class 0:
  https://docs.ultralytics.com/modes/predict/
- Phase colours follow the IEC 60446 / BS 7671 red-yellow-blue convention for the three
  line conductors of a three-phase circuit.
"""

import cv2

# BGR colours.
TOWER_COLOR = (255, 255, 0)    # cyan
CIRCUIT_COLOR = (255, 0, 255)  # magenta
PHASE_COLORS = [(0, 0, 255), (0, 255, 255), (255, 0, 0)]  # R red, Y yellow, B blue
PHASE_NAMES = ["R", "Y", "B"]


def draw_label(img, text, x, y, color):
    """Filled caption anchored at (x, y), clamped to stay inside the frame."""
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
    y = max(y, th + 6)
    x = max(0, min(x, img.shape[1] - tw - 7))
    cv2.rectangle(img, (x, y - th - 6), (x + tw + 6, y), color, -1)
    cv2.putText(img, text, (x + 3, y - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2, cv2.LINE_AA)


def draw_boxes(img, boxes, color, name, thickness=2):
    for x1, y1, x2, y2 in boxes:
        p1, p2 = (int(x1), int(y1)), (int(x2), int(y2))
        cv2.rectangle(img, p1, p2, color, thickness)
        draw_label(img, name, p1[0], p1[1], color)


def draw_phases(img, keypoints, kpt_conf):
    """keypoints: (n, 3, 3) array of (x, y, score) per circuit."""
    for kpts in keypoints:
        visible = [(int(x), int(y)) if s >= kpt_conf else None for x, y, s in kpts]
        for i, p in enumerate(visible):
            if p is None:
                continue
            color = PHASE_COLORS[i % len(PHASE_COLORS)]
            cv2.circle(img, p, 6, color, -1)
            cv2.circle(img, p, 6, (255, 255, 255), 1, cv2.LINE_AA)
            cv2.putText(img, PHASE_NAMES[i % len(PHASE_NAMES)], (p[0] + 9, p[1] - 9),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA)


def rounded_rect(img, p1, p2, color, radius, thickness=-1):
    """cv2 has no rounded rectangle; compose one from edges and corner arcs."""
    (x1, y1), (x2, y2), r = p1, p2, radius
    if thickness < 0:
        cv2.rectangle(img, (x1 + r, y1), (x2 - r, y2), color, -1)
        cv2.rectangle(img, (x1, y1 + r), (x2, y2 - r), color, -1)
        for c in ((x1 + r, y1 + r), (x2 - r, y1 + r), (x1 + r, y2 - r), (x2 - r, y2 - r)):
            cv2.circle(img, c, r, color, -1, cv2.LINE_AA)
        return
    cv2.line(img, (x1 + r, y1), (x2 - r, y1), color, thickness, cv2.LINE_AA)
    cv2.line(img, (x1 + r, y2), (x2 - r, y2), color, thickness, cv2.LINE_AA)
    cv2.line(img, (x1, y1 + r), (x1, y2 - r), color, thickness, cv2.LINE_AA)
    cv2.line(img, (x2, y1 + r), (x2, y2 - r), color, thickness, cv2.LINE_AA)
    for c, angle in (((x1 + r, y1 + r), 180), ((x2 - r, y1 + r), 270),
                     ((x2 - r, y2 - r), 0), ((x1 + r, y2 - r), 90)):
        cv2.ellipse(img, c, (r, r), angle, 0, 90, color, thickness, cv2.LINE_AA)


def draw_legend(img):
    """Colour key for both stages -- swatches match how each thing is drawn.

    No per-frame counters are burned in; sizes scale with frame height so the
    panel reads the same at 1080p and 4K.
    """
    rows = [("tower", TOWER_COLOR, "box"), ("circuit", CIRCUIT_COLOR, "box")]
    rows += [(f"phase {n}", c, "dot") for n, c in zip(PHASE_NAMES, PHASE_COLORS)]

    s = img.shape[0] / 1080
    font = cv2.FONT_HERSHEY_DUPLEX
    fs, ts = 0.55 * s, 0.42 * s          # row / title font scale
    ft = max(1, round(s))
    pad, row_h, sw, gap = int(16 * s), int(30 * s), int(30 * s), int(12 * s)

    title = "DETECTIONS"
    text_w = max([cv2.getTextSize(t, font, fs, ft)[0][0] for t, _, _ in rows]
                 + [cv2.getTextSize(title, font, ts, ft)[0][0]])
    x1, y1 = int(20 * s), int(20 * s)
    x2 = x1 + pad * 2 + sw + gap + text_w
    y2 = y1 + pad + int(26 * s) + row_h * len(rows)
    radius = int(12 * s)

    panel = img.copy()
    rounded_rect(panel, (x1, y1), (x2, y2), (24, 22, 20), radius)
    cv2.addWeighted(panel, 0.62, img, 0.38, 0, img)
    rounded_rect(img, (x1, y1), (x2, y2), (90, 88, 86), radius, max(1, int(round(1.5 * s))))

    ty = y1 + pad + int(10 * s)
    cv2.putText(img, title, (x1 + pad, ty), font, ts, (170, 170, 170), ft, cv2.LINE_AA)
    cv2.line(img, (x1 + pad, ty + int(9 * s)), (x2 - pad, ty + int(9 * s)),
             (70, 68, 66), max(1, int(round(s))), cv2.LINE_AA)

    for i, (label, color, kind) in enumerate(rows):
        cy = ty + int(30 * s) + row_h * i
        cx = x1 + pad + sw // 2
        if kind == "box":
            half_w, half_h = sw // 2, int(8 * s)
            cv2.rectangle(img, (cx - half_w, cy - half_h), (cx + half_w, cy + half_h),
                          color, max(2, int(round(2 * s))))
        else:
            cv2.circle(img, (cx, cy), int(6 * s), color, -1, cv2.LINE_AA)
            cv2.circle(img, (cx, cy), int(6 * s), (255, 255, 255), max(1, int(round(s))),
                       cv2.LINE_AA)
        cv2.putText(img, label, (x1 + pad + sw + gap, cy + int(6 * s)), font, fs,
                    (240, 240, 240), ft, cv2.LINE_AA)


def _mix(c1, c2, t):
    """Blend two BGR tuples."""
    return tuple(c1[k] * (1 - t) + c2[k] * t for k in range(3))
