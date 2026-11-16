"""The pictures of the inspection report, drawn with Pillow.

Three kinds of picture:

- the tower diagram: the image of the tower with its circuit boxes, a marker on every
  phase and earth peak, and a badge on each marker showing its condition;
- the photo: one inspection image with a box around every component seen on it;
- the close-up: a part of a photo around one component.

Boxes are [x, y, width, height] in the pixels of the image they belong to.
"""

from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

SEVERITY_COLOURS = {"Critical": "#d63a2f", "Major": "#ef7d22", "Minor": "#e9b81c"}
OK, NOT_INSPECTED = "ok", "not inspected"       # the two badges that are not a severity
BADGE_COLOURS = SEVERITY_COLOURS | {OK: "#2e9d57", NOT_INSPECTED: "#8a8f98"}
PHASE_COLOURS = {"R": "#dc322f", "Y": "#ecb300", "B": "#2663dc"}
EARTH_PEAK_COLOUR = "#00aac8"
CIRCUIT_COLOUR = "#2663dc"
DIMMED = "#969696"                              # the other markers when one is highlighted

# The colour of each component's boxes on a photo.
BOX_COLOURS = {
    "arcing_horn": (255, 165, 0), "conductor": (0, 191, 255), "corona_ring": (255, 0, 255),
    "cotter_pin": (255, 255, 255), "cotter_pin_missing": (214, 58, 47),
    "earthing_wire": (20, 20, 20), "insulator": (0, 255, 0), "jumper_cable": (255, 255, 0),
    "pg_clamp": (160, 82, 45), "vibration_damper": (255, 40, 40),
}
OTHER_BOX_COLOUR = (255, 255, 255)

DIAGRAM_HEIGHT = 1800       # every tower diagram is drawn this many pixels high
TOWER_MARGIN = 0.12         # around the tower, as a fraction of its height
STRIP_ASPECT = 46 / 102     # a strip's width over its height, as the pages show it
# A marker's radius as a fraction of the picture's width. A strip is shown much smaller
# than the whole tower, so its markers are drawn larger.
TOWER_MARKER, STRIP_MARKER = 0.022, 0.06
PHOTO_WIDTH = 1500
TAG_HEIGHT, TAG_GAP = 24, 8
CLOSE_UP_SIZE = (480, 360)
CLOSE_UP_MARGIN = 0.25      # around the component, as a fraction of its size
CLOSE_UP_MIN_WIDTH = 160    # photo pixels

FONTS = ("/System/Library/Fonts/Supplemental/Verdana Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")


@lru_cache
def _font(size):
    for path in FONTS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _badge(draw, x, y, r, state):
    """A round badge of radius `r` centred on (x, y): a cross, "!!" or "!" for a
    severity, a tick for no flag, a dash for not inspected."""
    line = max(3, round(r / 3.5))
    draw.ellipse((x - r, y - r, x + r, y + r), fill=BADGE_COLOURS[state], outline="white",
                 width=max(2, round(r / 4)))
    a = r * 0.45
    if state == "Critical":
        draw.line((x - a, y - a, x + a, y + a), fill="white", width=line)
        draw.line((x - a, y + a, x + a, y - a), fill="white", width=line)
    elif state in ("Major", "Minor"):
        draw.text((x, y), "!!" if state == "Major" else "!", fill="white",
                  font=_font(int(r * 1.3)), anchor="mm")
    elif state == OK:
        draw.line((x - a, y, x - a * 0.2, y + a * 0.7, x + a, y - a * 0.6), fill="white",
                  width=line, joint="curve")
    else:
        draw.line((x - a, y, x + a, y), fill="white", width=line)


def tower_window(tower_box, points):
    """(left, top, right, bottom) of the tower in its image, with a margin: the tower's
    box widened to hold the given points, such as the earth peaks."""
    x, y, w, h = tower_box
    xs = [x, x + w] + [point[0] for point in points]
    ys = [y, y + h] + [point[1] for point in points]
    margin = TOWER_MARGIN * h
    return min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin


def strip_window(centre, height):
    """A tall, narrow part of the tower image around `centre`: what the strip beside a
    phase's or an earth peak's pages shows."""
    width = height * STRIP_ASPECT
    return (centre[0] - width / 2, centre[1] - height / 2,
            centre[0] + width / 2, centre[1] + height / 2)


def circuit_strip(circuit_box):
    """The strip that shows one circuit, top to bottom."""
    x, y, w, h = circuit_box
    return strip_window((x + w / 2, y + h / 2), max(1.3 * h, 1.6 * w / STRIP_ASPECT))


def tower_top_strip(tower_box, point):
    """The strip that shows the top of the tower around an earth peak, or around the
    middle of the tower's top when the peak was not located."""
    x, y, w, h = tower_box
    return strip_window(point or (x + w / 2, y), 0.45 * h)


def _inside(window, width, height):
    """The window moved, and then cut, to lie inside an image of the given size."""
    left, top, right, bottom = window
    shift_x = max(0, -left) - max(0, right - width)
    shift_y = max(0, -top) - max(0, bottom - height)
    return (max(0, int(left + shift_x)), max(0, int(top + shift_y)),
            min(width, int(right + shift_x)), min(height, int(bottom + shift_y)))


def draw_tower(frame_path, circuits, markers, window, out_path, highlight=None,
               marker_size=TOWER_MARKER):
    """The tower diagram.

    `circuits` are (label, box) pairs. `markers` are dicts of `key`, `point` (x, y, or
    None when the place was not located), `letter`, `colour` and `badge`. `window` is the
    part of the image to show. With `highlight`, a marker's key, that marker is ringed
    and keeps its badge, and the others are greyed.
    """
    frame = Image.open(frame_path).convert("RGB")
    left, top, right, bottom = _inside(window, frame.width, frame.height)
    scale = DIAGRAM_HEIGHT / (bottom - top)
    canvas = frame.crop((left, top, right, bottom)).resize(
        (round((right - left) * scale), DIAGRAM_HEIGHT), Image.LANCZOS)
    draw = ImageDraw.Draw(canvas)

    def at(x, y):
        return (x - left) * scale, (y - top) * scale

    r = round(canvas.width * marker_size)
    font = _font(round(r * 0.7))
    for label, (x, y, w, h) in circuits:
        (x0, y0), (x1, y1) = at(x, y), at(x + w, y + h)
        draw.rectangle((x0, y0, x1, y1), outline=CIRCUIT_COLOUR, width=4)
        width = draw.textlength(label, font=font)
        draw.rectangle((x0, y1 + 6, x0 + width + 16, y1 + 6 + r * 1.1), fill=CIRCUIT_COLOUR)
        draw.text((x0 + 8, y1 + 6 + r * 0.55), label, fill="white", font=font, anchor="lm")

    for marker in markers:
        if marker["point"] is None:
            continue
        x, y = at(*marker["point"])
        shown = highlight in (None, marker["key"])
        if highlight == marker["key"]:      # a double ring, white then the marker's colour
            ring = r * 2.1
            draw.ellipse((x - ring, y - ring, x + ring, y + ring), outline="white", width=8)
            ring -= 4
            draw.ellipse((x - ring, y - ring, x + ring, y + ring), outline=marker["colour"],
                         width=4)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=marker["colour"] if shown else DIMMED,
                     outline="white", width=4)
        draw.text((x, y), marker["letter"], fill="white", font=font, anchor="mm")
        if shown:
            _badge(draw, x + r * 0.85, y - r * 0.85, r * 0.65, marker["badge"])
    canvas.save(out_path, quality=92)


def _overlaps(a, b):
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def draw_photo(photo, marks, out_path):
    """A photo with its marks.

    Each mark is a dict of `label`, `colour`, `boxes` and `issue`. All its boxes are
    drawn, and its label once: above its largest box, or, for an issue, beside its box
    and joined to it by a line. No label covers another, or the box of an issue.
    """
    scale = PHOTO_WIDTH / photo.width
    canvas = photo.resize((PHOTO_WIDTH, round(photo.height * scale)), Image.LANCZOS)
    draw = ImageDraw.Draw(canvas)
    marks = [mark | {"boxes": [[value * scale for value in box] for box in mark["boxes"]]}
             for mark in marks]

    taken = []          # the rectangles a label may not cover
    for mark in marks:
        for x, y, w, h in mark["boxes"]:
            draw.rectangle((x, y, x + w, y + h), outline=mark["colour"],
                           width=4 if mark["issue"] else 3)
            if mark["issue"]:
                taken.append((x - 3, y - 3, x + w + 3, y + h + 3))

    font = _font(17)
    for mark in sorted(marks, key=lambda mark: not mark["issue"]):      # issues first
        x, y, w, h = max(mark["boxes"], key=lambda box: box[2] * box[3])
        width = draw.textlength(mark["label"], font=font) + 10
        if mark["issue"]:
            fits_right = x + w + TAG_GAP + width <= canvas.width
            tag_x = x + w + TAG_GAP if fits_right else max(0, x - TAG_GAP - width)
            tag_y = max(0, y + h / 2 - TAG_HEIGHT / 2)
        else:
            tag_x = max(0, min(x, canvas.width - width))
            tag_y = max(0, y - TAG_HEIGHT - 2)
        while any(_overlaps((tag_x, tag_y, tag_x + width, tag_y + TAG_HEIGHT), other)
                  for other in taken):
            tag_y += TAG_HEIGHT + 2
        tag = (tag_x, tag_y, tag_x + width, tag_y + TAG_HEIGHT)
        taken.append(tag)
        if mark["issue"]:
            draw.line((x + w / 2, y + h / 2, tag_x + width / 2, tag_y + TAG_HEIGHT / 2),
                      fill=mark["colour"], width=2)
            draw.rectangle((x, y, x + w, y + h), outline=mark["colour"], width=4)
        draw.rectangle(tag, fill=(30, 34, 40))
        text_colour = mark["colour"] if sum(mark["colour"]) > 120 else (255, 255, 255)
        draw.text((tag_x + 5, tag_y + TAG_HEIGHT / 2), mark["label"], fill=text_colour,
                  font=font, anchor="lm")
    canvas.save(out_path, quality=80)


def close_up(photo, box, out_path, outlined=(), outline_colour=None):
    """The part of a photo around `box`, with the `outlined` boxes drawn on it."""
    x, y, w, h = box
    aspect = CLOSE_UP_SIZE[0] / CLOSE_UP_SIZE[1]
    grow = 1 + 2 * CLOSE_UP_MARGIN
    width = min(max(w * grow, h * grow * aspect, CLOSE_UP_MIN_WIDTH), photo.width)
    height = min(width / aspect, photo.height)
    left = min(max(0, x + w / 2 - width / 2), photo.width - width)
    top = min(max(0, y + h / 2 - height / 2), photo.height - height)
    crop = photo.crop((int(left), int(top), int(left + width), int(top + height)))
    crop = crop.resize(CLOSE_UP_SIZE, Image.LANCZOS)

    draw = ImageDraw.Draw(crop)
    scale_x, scale_y = CLOSE_UP_SIZE[0] / width, CLOSE_UP_SIZE[1] / height
    for bx, by, bw, bh in outlined:
        x0, y0 = (bx - left) * scale_x, (by - top) * scale_y
        draw.rectangle((x0, y0, x0 + bw * scale_x, y0 + bh * scale_y), outline=outline_colour,
                       width=3)
    crop.save(out_path, quality=90)
