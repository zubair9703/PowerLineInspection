"""Georeferenced HUD: a true-north compass rose and a pin marking the source.

The compass is a plan view -- the needle sits at -yaw, so it keeps pointing at true north
while the camera turns. The source rides the frame border, tilted so its point aims along
the bearing to the source: placing it on the source's exact pixel would need a focal
length and a gimbal tilt, neither of which is a location.

References:
- Leaflet's default marker icon is 25x41 with `iconAnchor` at (12, 41) -- the bottom-centre
  point of the teardrop, which is the anchor `draw_marker` reproduces:
  https://leafletjs.com/reference.html#icon
- folium ships that Leaflet marker as its default icon, and is where the marker asset and
  the #2A81CB blue come from: https://python-visualization.github.io/folium/
- OpenCV drawing and geometry used here -- `ellipse2Poly`, `fillPoly`, `warpAffine`,
  `GaussianBlur`, `dilate`, `addWeighted`: https://docs.opencv.org/4.x/
- `cv2.fillPoly` has no antialiased fill, so the silhouette is rasterised at 4x and averaged
  down with INTER_AREA -- area sampling, the standard supersampling antialias.
"""

import math
from pathlib import Path

import cv2
import numpy as np

from .draw import _mix, rounded_rect

NORTH_COLOR = (60, 60, 235)      # red needle half
HUD_COLOR = (235, 235, 235)
SOURCE_COLOR = (60, 200, 255)    # amber, used by the fallback pin
MARKER_COLOR = (203, 129, 42)    # Leaflet marker blue #2A81CB, for the caption chip

_MARKER = {}


def _rot(angle_deg, length):
    """Screen offset for a bearing measured clockwise from straight up."""
    a = math.radians(angle_deg)
    return math.sin(a) * length, -math.cos(a) * length


def draw_compass(img, pose):
    """True-north rose: red needle to N, ring ticks, cardinal letters."""
    s = img.shape[0] / 1080
    r = int(62 * s)
    cx, cy = img.shape[1] - int(30 * s) - r, int(30 * s) + r

    disc = img.copy()
    cv2.circle(disc, (cx, cy), r, (24, 22, 20), -1, cv2.LINE_AA)
    cv2.addWeighted(disc, 0.62, img, 0.38, 0, img)
    cv2.circle(img, (cx, cy), r, (150, 148, 146), max(1, int(round(1.5 * s))), cv2.LINE_AA)

    for b in range(0, 360, 30):
        ang = b - pose.yaw
        x1, y1 = _rot(ang, r - int(4 * s))
        x2, y2 = _rot(ang, r - int(11 * s) if b % 90 else r - int(16 * s))
        cv2.line(img, (int(cx + x1), int(cy + y1)), (int(cx + x2), int(cy + y2)),
                 (170, 168, 166), max(1, int(round(s))), cv2.LINE_AA)

    for letter, b in (("N", 0), ("E", 90), ("S", 180), ("W", 270)):
        lx, ly = _rot(b - pose.yaw, r - int(28 * s))
        (tw, th), _ = cv2.getTextSize(letter, cv2.FONT_HERSHEY_DUPLEX, 0.5 * s, 1)
        cv2.putText(img, letter, (int(cx + lx - tw / 2), int(cy + ly + th / 2)),
                    cv2.FONT_HERSHEY_DUPLEX, 0.5 * s,
                    NORTH_COLOR if letter == "N" else (200, 198, 196),
                    max(1, int(round(s))), cv2.LINE_AA)

    # needle: filled triangle to north, hollow tail to south
    nx, ny = _rot(-pose.yaw, r - int(30 * s))
    sx, sy = _rot(180 - pose.yaw, r - int(34 * s))
    px, py = _rot(90 - pose.yaw, int(9 * s))
    tip = (int(cx + nx), int(cy + ny))
    tail = (int(cx + sx), int(cy + sy))
    left = (int(cx - px), int(cy - py))
    right = (int(cx + px), int(cy + py))
    cv2.fillPoly(img, [np.array([tip, left, right], np.int32)], NORTH_COLOR, cv2.LINE_AA)
    cv2.fillPoly(img, [np.array([tail, left, right], np.int32)], (210, 210, 210), cv2.LINE_AA)
    cv2.circle(img, (cx, cy), int(4 * s), (245, 245, 245), -1, cv2.LINE_AA)

    label = f"TRK {pose.yaw:03.0f}" + ("" if pose.solved else " (held)")
    (tw, _), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_DUPLEX, 0.45 * s, 1)
    cv2.putText(img, label, (int(cx - tw / 2), cy + r + int(24 * s)),
                cv2.FONT_HERSHEY_DUPLEX, 0.45 * s,
                HUD_COLOR if pose.solved else (150, 150, 150), max(1, int(round(s))), cv2.LINE_AA)


def draw_pill(img, text, center, color, scale, text_color=(20, 20, 20)):
    """Rounded caption chip, centred on `center`, clamped inside the frame."""
    font, fs = cv2.FONT_HERSHEY_DUPLEX, 0.5 * scale
    ft = max(1, int(round(scale)))
    (tw, th), _ = cv2.getTextSize(text, font, fs, ft)
    pad_x, pad_y = int(11 * scale), int(7 * scale)
    w, h = tw + pad_x * 2, th + pad_y * 2
    x = int(min(max(center[0] - w / 2, 4), img.shape[1] - w - 4))
    y = int(min(max(center[1] - h / 2, 4), img.shape[0] - h - 4))

    shade = img.copy()
    rounded_rect(shade, (x, y + max(1, int(2 * scale))), (x + w, y + h + max(1, int(2 * scale))),
                 (15, 15, 15), h // 2)
    cv2.addWeighted(shade, 0.35, img, 0.65, 0, img)
    rounded_rect(img, (x, y), (x + w, y + h), color, h // 2)
    rounded_rect(img, (x, y), (x + w, y + h), _mix(color, (0, 0, 0), 0.45), h // 2,
                 max(1, int(round(scale))))
    cv2.putText(img, text, (x + pad_x, y + h - pad_y), font, fs, text_color, ft, cv2.LINE_AA)


def draw_pin(img, tip, scale, color, label=None, angle=180.0):
    """Map-style teardrop pin: its point sits on (tip) and aims at `angle`.

    `angle` is a screen bearing, degrees clockwise from straight up, so the pin doubles as a
    direction indicator instead of always hanging point-down. The body is built once in local
    coordinates, rotated, then rendered through a 4x supersampled alpha mask so the silhouette
    stays smooth at any rotation -- `fillPoly` alone leaves visible stair-steps on the bowl.
    """
    r = max(9, int(19 * scale))
    reach = r * 2.6
    # tangent from the tip to the head circle, so bowl and stem meet smoothly
    span = math.degrees(math.acos(r / reach))
    local = cv2.ellipse2Poly((0, -int(reach)), (r, r), 0,
                             int(90 + span), int(450 - span), 3).astype(np.float32)
    local = np.vstack([local, [[0.0, 0.0]]])

    phi = math.radians(angle - 180.0)
    rot = np.array([[math.cos(phi), -math.sin(phi)],
                    [math.sin(phi), math.cos(phi)]], np.float32)
    origin = np.array(tip, np.float32)
    body = local @ rot.T + origin
    head = np.array([0.0, -reach], np.float32) @ rot.T + origin
    axis = (head - origin) / max(np.linalg.norm(head - origin), 1e-6)   # tip -> head

    pad = int(10 * scale) + 6
    x0 = max(int(body[:, 0].min()) - pad, 0)
    y0 = max(int(body[:, 1].min()) - pad, 0)
    x1 = min(int(body[:, 0].max()) + pad, img.shape[1])
    y1 = min(int(body[:, 1].max()) + pad, img.shape[0])
    if x1 - x0 < 3 or y1 - y0 < 3:
        return
    roi = img[y0:y1, x0:x1].astype(np.float32)
    hh, ww = roi.shape[:2]

    SS = 4                                    # supersample the silhouette, then average down
    big = np.zeros((hh * SS, ww * SS), np.uint8)
    cv2.fillPoly(big, [np.rint((body - (x0, y0)) * SS).astype(np.int32)], 255)
    alpha = cv2.resize(big, (ww, hh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0

    # soft drop shadow, offset a little "below" the pin
    shadow = cv2.GaussianBlur(alpha, (0, 0), 3.0 * scale + 1.4)
    shift = np.float32([[1, 0, 1.5 * scale], [0, 1, 2.5 * scale]])
    shadow = cv2.warpAffine(shadow, shift, (ww, hh), flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    roi *= (1 - np.clip(shadow * 0.38, 0, 1)[..., None])

    # body: gradient along the pin's own axis, light at the bowl, deep at the point
    yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    t = np.clip(((xx - tip[0]) * axis[0] + (yy - tip[1]) * axis[1]) / reach, 0.0, 1.0)[..., None]
    light = np.array(_mix(color, (255, 255, 255), 0.52), np.float32)
    deep = np.array(_mix(color, (0, 0, 0), 0.38), np.float32)
    fill = deep + (light - deep) * t

    # white rim rather than a black outline: it lifts the pin off dark terrain
    grown = cv2.dilate(alpha, np.ones((3, 3), np.uint8),
                       iterations=max(2, int(round(2 * scale))))
    rim = cv2.GaussianBlur(np.clip(grown - alpha, 0, 1), (0, 0), 0.7)[..., None] * 0.92

    a = alpha[..., None]
    roi = roi * (1 - rim) + np.float32([250, 250, 250]) * rim
    roi = roi * (1 - a) + fill * a

    # specular sheen on the upper part of the bowl
    sheen = np.zeros((hh, ww), np.float32)
    centre = head - (x0, y0) - axis * (r * 0.25)
    cv2.ellipse(sheen, (int(centre[0]), int(centre[1])),
                (max(2, int(r * 0.62)), max(1, int(r * 0.40))),
                -angle + 35, 0, 360, 1.0, -1, cv2.LINE_AA)
    sheen = cv2.GaussianBlur(sheen, (0, 0), 1.7 * scale + 0.9) * alpha * 0.45
    roi = roi * (1 - sheen[..., None]) + np.float32([255, 255, 255]) * sheen[..., None]

    # the hole, punched through the same supersampled path so it stays perfectly round
    hole_big = np.zeros_like(big)
    cv2.circle(hole_big, tuple(np.rint((head - (x0, y0)) * SS).astype(int)),
               int(r * 0.42 * SS), 255, -1)
    hole = cv2.resize(hole_big, (ww, hh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    shade = np.clip(cv2.dilate(hole, np.ones((3, 3), np.uint8),
                               iterations=max(1, int(round(scale)))) - hole, 0, 1)
    shade = cv2.GaussianBlur(shade, (0, 0), 0.8)[..., None] * 0.65
    roi = roi * (1 - shade) + np.array(_mix(color, (0, 0, 0), 0.5), np.float32) * shade
    h_a = hole[..., None]
    roi = roi * (1 - h_a) + np.float32([252, 252, 252]) * h_a

    img[y0:y1, x0:x1] = np.clip(roi, 0, 255).astype(np.uint8)

    if label:
        # push the chip clear of the bowl by half its own extent along the pin's axis
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_DUPLEX, 0.5 * scale,
                                      max(1, int(round(scale))))
        pill_w, pill_h = tw + 22 * scale, th + 14 * scale
        gap = r * 1.05 + (abs(axis[0]) * pill_w + abs(axis[1]) * pill_h) / 2
        anchor = head + axis * gap
        draw_pill(img, label, (anchor[0], anchor[1]), color, scale)


def _edge_point(img, direction, inset):
    """Where a ray from the frame centre leaves the frame, pulled in by `inset`."""
    h, w = img.shape[:2]
    dx, dy = direction
    cx, cy = w / 2, h / 2
    half_w, half_h = w / 2 - inset, h / 2 - inset
    t = min(half_w / abs(dx) if abs(dx) > 1e-6 else 1e9,
            half_h / abs(dy) if abs(dy) > 1e-6 else 1e9)
    return int(cx + dx * t), int(cy + dy * t)


def load_marker(path):
    """The folium/Leaflet marker as BGRA, or None if the asset is missing."""
    key = str(path)
    if key not in _MARKER:
        _MARKER[key] = (cv2.imread(key, cv2.IMREAD_UNCHANGED)
                        if Path(path).exists() else None)
        if _MARKER[key] is None:
            print(f"{path} not found -- falling back to the drawn pin")
    return _MARKER[key]


def draw_marker(img, tip, scale, marker_icon, label=None, angle=180.0):
    """Stamp the folium marker with its point on `tip`, rotated to aim at `angle`.

    Leaflet anchors its marker at the bottom centre of the icon, which is the point of the
    teardrop -- exactly the anchor this HUD wants. `angle` is a screen bearing (clockwise
    from straight up); 180 leaves the marker hanging point-down as it does on a map.
    """
    icon = load_marker(marker_icon)
    if icon is None:
        draw_pin(img, (int(tip[0]), int(tip[1])), scale, SOURCE_COLOR, label, angle)
        return

    ih, iw = icon.shape[:2]
    target_h = 76.0 * scale
    k = target_h / ih
    phi = math.radians(angle - 180.0)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    rot = np.float32([[k * cos_p, -k * sin_p], [k * sin_p, k * cos_p]])
    anchor = np.float32([iw / 2.0, ih])                    # the point of the teardrop

    corners = np.float32([[0, 0], [iw, 0], [iw, ih], [0, ih]]) - anchor
    corners = corners @ rot.T + np.float32(tip)
    pad = int(8 * scale) + 6
    x0 = max(int(corners[:, 0].min()) - pad, 0)
    y0 = max(int(corners[:, 1].min()) - pad, 0)
    x1 = min(int(corners[:, 0].max()) + pad, img.shape[1])
    y1 = min(int(corners[:, 1].max()) + pad, img.shape[0])
    if x1 - x0 < 3 or y1 - y0 < 3:
        return

    shift = np.float32(tip) - np.float32([x0, y0]) - rot @ anchor
    M = np.hstack([rot, shift.reshape(2, 1)])
    warped = cv2.warpAffine(icon, M, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))

    roi = img[y0:y1, x0:x1].astype(np.float32)
    alpha = warped[..., 3].astype(np.float32) / 255.0

    # Leaflet ships a separate shadow bitmap; a blurred silhouette works at any rotation.
    shadow = cv2.GaussianBlur(alpha, (0, 0), 2.6 * scale + 1.2)
    shadow = cv2.warpAffine(shadow, np.float32([[1, 0, 1.5 * scale], [0, 1, 2.5 * scale]]),
                            (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    roi *= (1 - np.clip(shadow * 0.42, 0, 1)[..., None])

    a = alpha[..., None]
    roi = roi * (1 - a) + warped[..., :3].astype(np.float32) * a
    img[y0:y1, x0:x1] = np.clip(roi, 0, 255).astype(np.uint8)

    if label:
        # the body sits behind the point, so the chip goes further back still
        back = -np.float32([math.sin(math.radians(angle)), -math.cos(math.radians(angle))])
        head = np.float32(tip) + back * (target_h * 0.72)   # the marker's disc
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_DUPLEX, 0.5 * scale,
                                      max(1, int(round(scale))))
        pill_w, pill_h = tw + 22 * scale, th + 14 * scale
        gap = target_h * 0.22 + (abs(back[0]) * pill_w + abs(back[1]) * pill_h) / 2
        anchor_pt = head + back * gap
        draw_pill(img, label, (anchor_pt[0], anchor_pt[1]), MARKER_COLOR, scale,
                  text_color=(255, 255, 255))


def draw_source_pointer(img, pose, marker_icon):
    """Pin riding the frame border, its point aimed along the bearing to the source.

    Placement is by bearing alone, in plan view (up = where the camera looks). Pinning the
    source to its exact pixel would need a focal length and a gimbal tilt; neither is a
    location, and the source is often past the frame edge in every frame anyway.
    """
    s = img.shape[0] / 1080
    dx, dy = _rot(pose.src_rel, 1.0)
    ex, ey = _edge_point(img, (dx, dy), int(90 * s))
    draw_marker(img, (ex, ey), s, marker_icon, "SOURCE", angle=pose.src_rel)


def draw_geo_panel(img, pose):
    """Bottom-left readout: where the camera is, where the source is, how the heading was got."""
    s = img.shape[0] / 1080
    alt = f"{pose.alt:.0f} m" if pose.alt is not None else "alt n/a"
    side = "left" if pose.src_rel < 0 else "right"
    lines = [
        f"CAM  {pose.lat:.6f}, {pose.lon:.6f}   {alt}",
        f"SRC  {pose.src_dist_m / 1000:.2f} km   bearing {pose.src_bearing:05.1f} deg",
        f"     {abs(pose.src_rel):.0f} deg {side} of view" if abs(pose.src_rel) > 1 else
        "     dead ahead",
        f"TRK  {pose.yaw:05.1f} deg   ground speed {pose.speed_ms:.1f} m/s"
        + ("" if pose.solved else "   (held, hovering)"),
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
