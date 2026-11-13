"""Georeferenced HUD: a true-north compass rose.

The compass is a plan view -- the needle sits at -yaw, so it keeps pointing at true north
while the camera turns. Yaw is the gimbal yaw from the frame's telemetry.

References:
- OpenCV drawing used here -- `circle`, `line`, `fillPoly`, `putText`, `addWeighted`:
  https://docs.opencv.org/4.x/
"""

import math

import cv2
import numpy as np

from .draw import rounded_rect

NORTH_COLOR = (60, 60, 235)      # red needle half
HUD_COLOR = (235, 235, 235)


def _rot(angle_deg, length):
    """Screen offset for a bearing measured clockwise from straight up."""
    a = math.radians(angle_deg)
    return math.sin(a) * length, -math.cos(a) * length


def draw_compass(img, yaw):
    """True-north rose for a camera heading of `yaw` degrees: red needle to N, ring
    ticks, cardinal letters."""
    s = img.shape[0] / 1080
    r = int(62 * s)
    cx, cy = img.shape[1] - int(30 * s) - r, int(30 * s) + r

    disc = img.copy()
    cv2.circle(disc, (cx, cy), r, (24, 22, 20), -1, cv2.LINE_AA)
    cv2.addWeighted(disc, 0.62, img, 0.38, 0, img)
    cv2.circle(img, (cx, cy), r, (150, 148, 146), max(1, int(round(1.5 * s))), cv2.LINE_AA)

    for b in range(0, 360, 30):
        ang = b - yaw
        x1, y1 = _rot(ang, r - int(4 * s))
        x2, y2 = _rot(ang, r - int(11 * s) if b % 90 else r - int(16 * s))
        cv2.line(img, (int(cx + x1), int(cy + y1)), (int(cx + x2), int(cy + y2)),
                 (170, 168, 166), max(1, int(round(s))), cv2.LINE_AA)

    for letter, b in (("N", 0), ("E", 90), ("S", 180), ("W", 270)):
        lx, ly = _rot(b - yaw, r - int(28 * s))
        (tw, th), _ = cv2.getTextSize(letter, cv2.FONT_HERSHEY_DUPLEX, 0.5 * s, 1)
        cv2.putText(img, letter, (int(cx + lx - tw / 2), int(cy + ly + th / 2)),
                    cv2.FONT_HERSHEY_DUPLEX, 0.5 * s,
                    NORTH_COLOR if letter == "N" else (200, 198, 196),
                    max(1, int(round(s))), cv2.LINE_AA)

    # needle: filled triangle to north, hollow tail to south
    nx, ny = _rot(-yaw, r - int(30 * s))
    sx, sy = _rot(180 - yaw, r - int(34 * s))
    px, py = _rot(90 - yaw, int(9 * s))
    tip = (int(cx + nx), int(cy + ny))
    tail = (int(cx + sx), int(cy + sy))
    left = (int(cx - px), int(cy - py))
    right = (int(cx + px), int(cy + py))
    cv2.fillPoly(img, [np.array([tip, left, right], np.int32)], NORTH_COLOR, cv2.LINE_AA)
    cv2.fillPoly(img, [np.array([tail, left, right], np.int32)], (210, 210, 210), cv2.LINE_AA)
    cv2.circle(img, (cx, cy), int(4 * s), (245, 245, 245), -1, cv2.LINE_AA)

    label = f"HDG {yaw:03.0f}"
    (tw, _), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_DUPLEX, 0.45 * s, 1)
    cv2.putText(img, label, (int(cx - tw / 2), cy + r + int(24 * s)),
                cv2.FONT_HERSHEY_DUPLEX, 0.45 * s,
                HUD_COLOR, max(1, int(round(s))), cv2.LINE_AA)


def draw_geo_panel(img, pose):
    """Bottom-left readout: where the camera is and which way it looks."""
    s = img.shape[0] / 1080
    alt = f"{pose.alt:.0f} m" if pose.alt is not None else "alt n/a"
    speed = f"{pose.speed_ms:.1f} m/s" if pose.speed_ms is not None else "n/a"
    lines = [
        f"CAM  {pose.lat:.6f}, {pose.lon:.6f}   {alt}",
        f"HDG  {pose.yaw:05.1f} deg   ground speed {speed}",
    ]
    font, fs = cv2.FONT_HERSHEY_DUPLEX, 0.46 * s
    ft = max(1, int(round(s)))
    pad, row_h = int(14 * s), int(24 * s)
    tw = max(cv2.getTextSize(t, font, fs, ft)[0][0] for t in lines)
    x1 = int(20 * s)
    y2 = img.shape[0] - int(20 * s)
    y1 = y2 - (pad * 2 + row_h * len(lines))
    x2 = x1 + pad * 2 + tw

    panel = img.copy()
    rounded_rect(panel, (x1, y1), (x2, y2), (24, 22, 20), int(12 * s))
    cv2.addWeighted(panel, 0.62, img, 0.38, 0, img)
    rounded_rect(img, (x1, y1), (x2, y2), (90, 88, 86), int(12 * s), max(1, int(round(1.5 * s))))
    for i, text in enumerate(lines):
        cv2.putText(img, text, (x1 + pad, y1 + pad + row_h * (i + 1) - int(7 * s)),
                    font, fs, HUD_COLOR, ft, cv2.LINE_AA)
