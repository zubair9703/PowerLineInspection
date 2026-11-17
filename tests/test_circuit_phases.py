"""The vision model's circuits and phase points, run against the scripted stand-in for
the vision model that the component tests use. Nothing here calls OpenAI."""

import json
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest

from Inspection.Circuit_Phase_Detection.circuit_phases import (AI_ONLY, ML_AI,
                                                               detect_circuit_phases,
                                                               to_phase_frame)
from Inspection.Component_Detection.knowledge import read_knowledge
from Inspection.Component_Detection.openai_agent import ComponentError
from Inspection.config import PipelineConfig
from test_component_detection import FakeClient

# A 400x200 image shown to the model as a 200x100 overview: view pixels are half size.
CONFIG = PipelineConfig(openai_longest_edge=200, openai_max_turns=3, openai_max_view_requests=1,
                        openai_transport_retries=0)

# What the phase model wrote for the image: one circuit, in original-image pixels.
PHASE_FRAME = {"frame_index": 0, "circuit_boxes": [[40, 20, 120, 180]],
               "circuit_confidences": [0.88], "circuit_ids": [None],
               "phase_keypoints": [[[60, 40, 0.9], [60, 100, 0.8], [60, 160, 0.7]]]}


def circuit(box, r, y, b):
    """A circuit as the model submits it, in overview pixels."""
    return {"bbox_xyxy": box, "review_flags": [],
            "phase_r": {"x": r[0], "y": r[1]}, "phase_y": {"x": y[0], "y": y[1]},
            "phase_b": {"x": b[0], "y": b[1]}}


def submit(*circuits, findings=("checked",)):
    return "submit_circuits", {"circuits": list(circuits), "findings": list(findings)}


LOOK = ("get_view", {"parent_view_id": "overview", "region_xyxy": None, "reason": "look"})


@pytest.fixture
def image_path(tmp_path):
    path = tmp_path / "tower 1.jpg"
    cv2.imwrite(str(path), np.zeros((200, 400, 3), np.uint8))
    return path


@pytest.fixture(scope="module")
def knowledge():
    """The circuit and phase knowledge pack the backend ships."""
    return read_knowledge(Path(__file__).parent.parent / "input/knowledge/circuit_phase")


def first_payload(client):
    """The JSON payload of the first user message the model was sent."""
    return json.loads(client.requests[0]["input"][1]["content"][0]["text"])


def test_ai_only_returns_the_vision_models_circuits(image_path, knowledge):
    client = FakeClient(submit(circuit([20, 10, 60, 90], (30, 20), (30, 50), (30, 80))))

    result = detect_circuit_phases(image_path, None, None, knowledge, CONFIG, client)

    assert (result["image_id"], result["inference_mode"]) == ("tower-1", AI_ONLY)
    assert result["ml_output"] is None
    # Overview pixels are converted back to original-image pixels, and no score is invented.
    assert result["openai_output"] == {"message": "checked", "detections": [{
        "class_id": 0, "class_name": "Circuit", "bbox": [40, 20, 120, 180],
        "phase_keypoints": {"R": {"x": 60, "y": 40}, "Y": {"x": 60, "y": 100},
                            "B": {"x": 60, "y": 160}}}]}
    payload = first_payload(client)
    assert "detector" not in payload and payload["tower_box_xyxy"] is None
    # The model sees the target and the reference gallery, and submits with its own tool.
    assert payload["attachment_roles"] == ["target", "reference_examples"]
    assert len(client.requests[0]["input"][1]["content"]) == 3      # text and two pictures
    assert [tool["name"] for tool in client.requests[0]["tools"]] == ["get_view",
                                                                      "submit_circuits"]
    assert result["openai_usage"]["input_tokens"] == 1000


def test_the_phase_models_circuits_are_passed_on_and_kept_apart(image_path, knowledge):
    corrected = circuit([20, 10, 70, 90], (30, 20), (32, 50), (34, 80))
    client = FakeClient(submit(corrected))

    result = detect_circuit_phases(image_path, [10, 0, 300, 200], PHASE_FRAME, knowledge,
                                   CONFIG, client)

    # The model's circuit goes to the vision model in overview pixels, with its scores.
    payload = first_payload(client)
    assert payload["tower_box_xyxy"] == [5, 0, 150, 100]
    assert payload["detector"]["circuits"] == [{
        "number": 1, "score": 0.88, "bbox_xyxy": [20, 10, 60, 90],
        "phase_points": {"R": {"x": 30, "y": 20, "score": 0.9},
                         "Y": {"x": 30, "y": 50, "score": 0.8},
                         "B": {"x": 30, "y": 80, "score": 0.7}}}]
    # Its own output is kept as it was; the vision model's circuits are the final ones.
    assert result["inference_mode"] == ML_AI
    assert result["ml_output"]["detections"][0]["bbox"] == [40, 20, 120, 180]
    assert result["ml_output"]["detections"][0]["confidence"] == 0.88
    [final] = result["openai_output"]["detections"]
    assert final["bbox"] == [40, 20, 140, 180] and "confidence" not in final
    assert final["phase_keypoints"]["B"] == {"x": 68, "y": 160}


def test_a_circuit_outside_the_picture_is_sent_back_to_the_model(image_path, knowledge):
    outside = circuit([20, 10, 60, 90], (30, 20), (30, 50), (500, 80))     # B is off the image
    good = circuit([20, 10, 60, 90], (30, 20), (30, 50), (30, 80))
    client = FakeClient(submit(outside), submit(good))

    result = detect_circuit_phases(image_path, None, None, knowledge, CONFIG, client)

    assert len(client.requests) == 2
    assert json.loads(client.requests[1]["input"][0]["output"]) == {
        "status": "error", "code": "invalid_circuit"}
    assert len(result["openai_output"]["detections"]) == 1


def test_no_circuit_is_a_result_and_no_submission_is_not(image_path, knowledge):
    result = detect_circuit_phases(image_path, None, None, knowledge, CONFIG,
                                   FakeClient(submit(findings=("no circuit in view",))))
    assert result["openai_output"] == {"message": "no circuit in view", "detections": []}

    # On its last turn the model has to submit; one that never submits valid circuits fails.
    client = FakeClient(LOOK, LOOK, submit(circuit([0, 0, 0, 0], (1, 1), (1, 1), (1, 1))))
    with pytest.raises(ComponentError, match="no valid annotations"):
        detect_circuit_phases(image_path, None, None, knowledge, CONFIG, client)
    assert client.requests[2]["tool_choice"] == {"type": "function", "name": "submit_circuits"}


def test_the_final_circuits_take_the_form_of_the_phase_models_record():
    circuits = [{"class_id": 0, "class_name": "Circuit", "bbox": [40, 20, 140, 180],
                 "phase_keypoints": {"R": {"x": 60, "y": 40}, "Y": {"x": 64, "y": 100},
                                     "B": {"x": 68, "y": 160}}}]
    assert to_phase_frame(circuits) == {
        "frame_index": 0, "circuit_boxes": [[40, 20, 140, 180]], "circuit_confidences": None,
        "phase_keypoints": [[[60, 40, 1.0], [64, 100, 1.0], [68, 160, 1.0]]],
        "circuit_ids": None}


def test_a_knowledge_pack_without_its_gallery_is_refused_when_it_is_read(tmp_path):
    pack = Path(__file__).parent.parent / "input/knowledge/circuit_phase"
    for name in ("ontology.json", "context.json", "new-classes.json"):
        shutil.copyfile(pack / name, tmp_path / name)

    with pytest.raises(ValueError, match="is missing reference-gallery.png"):
        read_knowledge(tmp_path)
