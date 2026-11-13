"""The pictures sent to the vision model, and the coordinates that tie them to the image.

A view is the whole image or a crop of it, shrunk to a size limit and encoded as PNG. Its
transform records which part of the original it shows, so a box given in view pixels can
be converted back to original-image pixels and the other way round.

References:
- OpenCV `resize` with INTER_AREA, the interpolation meant for shrinking, and `imencode`:
  https://docs.opencv.org/4.x/da/d54/group__imgproc__transform.html
"""

import math

import cv2


def check_box(box):
    """A box as a list, if it is four finite numbers enclosing a positive area."""
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        raise ValueError("a box needs exactly four coordinates")
    if any(type(value) not in (int, float) or not math.isfinite(value) for value in box):
        raise ValueError("box coordinates must be finite numbers")
    if box[2] <= box[0] or box[3] <= box[1]:
        raise ValueError("a box must have positive width and height")
    return list(box)


def box_is_inside(box, width, height):
    """True for a valid box that lies inside a width x height picture."""
    try:
        x_min, y_min, x_max, y_max = check_box(box)
    except ValueError:
        return False
    return x_min >= 0 and y_min >= 0 and x_max <= width and y_max <= height


def make_view(image, view_id, longest_edge, crop=None):
    """{"view_id", "png", "transform"} for the whole image, or for `crop` (x1, y1, x2, y2).

    The picture is shrunk, never enlarged, until its longest side fits `longest_edge`.
    """
    height, width = image.shape[:2]
    left, top, right, bottom = check_box([round(v) for v in crop or (0, 0, width, height)])
    picture = image[top:bottom, left:right]

    scale = min(1.0, longest_edge / max(picture.shape[:2]))
    if scale < 1.0:
        size = (max(1, round(picture.shape[1] * scale)), max(1, round(picture.shape[0] * scale)))
        picture = cv2.resize(picture, size, interpolation=cv2.INTER_AREA)

    encoded, png = cv2.imencode(".png", picture)
    if not encoded:
        raise ValueError(f"view {view_id} could not be encoded")
    return {
        "view_id": view_id,
        "png": png.tobytes(),
        "transform": {
            "original_width": width,
            "original_height": height,
            "crop_xyxy": [float(left), float(top), float(right), float(bottom)],
            "visible_width": picture.shape[1],
            "visible_height": picture.shape[0],
        },
    }


def to_original(box, transform):
    """A box in view pixels, as original-image pixels. It is never clipped."""
    if not box_is_inside(box, transform["visible_width"], transform["visible_height"]):
        raise ValueError("the box is not a valid box inside the view")
    x_min, y_min, x_max, y_max = box
    left, top, right, bottom = transform["crop_xyxy"]
    scale_x = (right - left) / transform["visible_width"]
    scale_y = (bottom - top) / transform["visible_height"]
    return [left + x_min * scale_x, top + y_min * scale_y,
            left + x_max * scale_x, top + y_max * scale_y]


def to_view(box, transform):
    """A box in original-image pixels, as view pixels: the reverse of `to_original`."""
    x_min, y_min, x_max, y_max = box
    left, top, right, bottom = transform["crop_xyxy"]
    scale_x = transform["visible_width"] / (right - left)
    scale_y = transform["visible_height"] / (bottom - top)
    return [(x_min - left) * scale_x, (y_min - top) * scale_y,
            (x_max - left) * scale_x, (y_max - top) * scale_y]
