"""Earth-peak detection, run against a scripted stand-in for the vision model.

Nothing here calls OpenAI: the fake client answers with the tool call it was given.
"""

import json
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from Inspection.Earth_Peak_Detection.earth_peaks import (EarthPeakError, assign_directions,
                                                         detect_earth_peaks)
from Inspection.config import PipelineConfig

# A 400x200 image shown to the model as 200x100: target pixels are half size.
CONFIG = PipelineConfig(openai_longest_edge=200, openai_transport_retries=0)


def fake_client(points, findings=("two peaks seen",)):
    """Stands in for the OpenAI client: one call, answered with the given points."""
    requests = []

    def create(**request):
        requests.append(request)
        call = SimpleNamespace(type="function_call", name="submit_earth_peaks", call_id="call_1",
                               arguments=json.dumps({"points": points,
                                                     "findings": list(findings)}))
        usage = SimpleNamespace(input_tokens=1200, output_tokens=40,
                                input_tokens_details=SimpleNamespace(cached_tokens=0))
        return SimpleNamespace(id="response_1", output=[call], usage=usage)

    return SimpleNamespace(responses=SimpleNamespace(create=create), requests=requests)


@pytest.fixture
def knowledge(tmp_path):
    gallery = tmp_path / "reference-gallery.png"
    cv2.imwrite(str(gallery), np.zeros((20, 20, 3), np.uint8))
    return {"folder": tmp_path,
            "ontology": {"name": "peaks", "classes": [{"id": 0, "name": "Earth Peak"}]},
            "references": {"selection": "whole_tower_frames_only", "examples": [],
                           "gallery_path": gallery.name},
            "new_classes": []}


@pytest.fixture
def image_path(tmp_path):
    path = tmp_path / "tower frame.jpg"
    cv2.imwrite(str(path), np.zeros((200, 400, 3), np.uint8))
    return path


def test_points_come_back_in_pixels_of_the_original_image(image_path, knowledge):
    client = fake_client([{"x": 50, "y": 10}, {"x": 150, "y": 12}])
    result = detect_earth_peaks(image_path, [100, 20, 300, 180], knowledge, CONFIG, client)

    assert result["image_id"] == "tower-frame"
    assert result["points"] == [{"x": 100.0, "y": 20.0}, {"x": 300.0, "y": 24.0}]
    assert result["openai_message"] == "two peaks seen"
    assert result["openai_usage"]["input_tokens"] == 1200

    # The model is sent the tower box in the pixels of the picture it sees, and must submit.
    [request] = client.requests
    payload = json.loads(request["input"][1]["content"][0]["text"])
    assert payload["tower_box_xyxy"] == [50.0, 10.0, 150.0, 90.0]
    assert (payload["target_width"], payload["target_height"]) == (200, 100)
    assert request["tool_choice"]["name"] == "submit_earth_peaks"
    assert len(request["input"][1]["content"]) == 3         # the text, the image, the gallery


def test_no_peak_is_a_result_and_a_point_outside_the_image_is_an_error(image_path, knowledge):
    assert detect_earth_peaks(image_path, None, knowledge, CONFIG,
                              fake_client([]))["points"] == []
    with pytest.raises(EarthPeakError, match="outside the image"):
        detect_earth_peaks(image_path, None, knowledge, CONFIG,
                           fake_client([{"x": 250, "y": 10}]))


def test_a_single_peak_has_no_side_and_two_are_named_by_compass_side():
    [apex] = assign_directions([{"x": 500.0, "y": 20.0}], 296.4)
    assert (apex["earth_peak_id"], apex["direction"]) == ("EarthPeak", None)

    left, right = assign_directions([{"x": 1013.0, "y": 180.0}, {"x": 820.0, "y": 170.0}], 296.4)
    assert (left["earth_peak_id"], left["picture_side"], left["bearing_deg"]) == \
        ("EarthPeak_SW", "left", 206.4)
    assert (right["earth_peak_id"], right["x"]) == ("EarthPeak_NE", 1013.0)

    # Without a camera yaw the picture side is all that is known.
    left, right = assign_directions([{"x": 820.0, "y": 170.0}, {"x": 1013.0, "y": 180.0}], None)
    assert (left["earth_peak_id"], left["direction"], right["earth_peak_id"]) == \
        ("EarthPeak_left", None, "EarthPeak_right")
    assert assign_directions([], 296.4) == []
