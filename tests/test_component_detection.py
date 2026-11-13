"""Component detection, run against a scripted stand-in for the vision model.

Nothing here calls OpenAI: `FakeClient` answers each model call with the next tool call
of its script and records what it was sent.
"""

import json
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from Inspection.Component_Detection.pipeline import (AI_ONLY, ML_AI, run_component_detection,
                                                     validate_detections)
from Inspection.Component_Detection.openai_agent import ComponentError
from Inspection.config import PipelineConfig

ONTOLOGY = {"name": "test", "version": "1", "classes": [
    {"id": 0, "name": "Insulator", "aliases": ["insulator old"]},
    {"id": 1, "name": "Damper", "aliases": []}]}

# A 400x200 image shown to the model as a 200x100 overview: view pixels are half size.
CONFIG = PipelineConfig(openai_longest_edge=200, openai_max_turns=3, openai_max_view_requests=1,
                        openai_transport_retries=0)


class FakeClient:
    """Stands in for the OpenAI client: one scripted tool call per model call."""

    def __init__(self, *tool_calls):
        self.tool_calls = list(tool_calls)
        self.requests = []
        self.responses = SimpleNamespace(create=self._create)

    def _create(self, **request):
        self.requests.append(request)
        name, arguments = self.tool_calls.pop(0)
        if name == "written answer":            # the model replies in text, with no tool call
            call = SimpleNamespace(type="message", content=[
                SimpleNamespace(type="output_text", text=arguments)])
        else:
            call = SimpleNamespace(type="function_call", name=name,
                                   call_id=f"call_{len(self.requests)}",
                                   arguments=json.dumps(arguments))
        # As OpenAI reports it: a later call re-reads the conversation so far from cache.
        cached = 0 if len(self.requests) == 1 else 800
        usage = SimpleNamespace(input_tokens=1000, output_tokens=50,
                                input_tokens_details=SimpleNamespace(cached_tokens=cached))
        return SimpleNamespace(id=f"response_{len(self.requests)}", output=[call], usage=usage)


class FakeDetector:
    """Stands in for the ML detector. One box is good, one is of a class the ontology does
    not have, and one lies outside the image."""

    names = {0: "insulator old", 1: "Bird nest"}
    ckpt = {"train_args": {"imgsz": 640}}
    ckpt_path = "fake.pt"

    def predict(self, image, **options):
        boxes = SimpleNamespace(xyxy=np.array([[20, 20, 100, 80], [0, 0, 10, 10],
                                               [390, 190, 410, 210]], float),
                                cls=np.array([0, 1, 0]), conf=np.array([0.9, 0.8, 0.7]))
        return [SimpleNamespace(boxes=boxes)]


def submit(*annotations, findings=("checked",)):
    return "submit_annotations", {
        "annotations": [{"class_id": class_id, "bbox_xyxy": box, "review_flags": []}
                        for class_id, box in annotations],
        "findings": list(findings)}


@pytest.fixture
def image_path(tmp_path):
    path = tmp_path / "IMG 001.jpg"
    cv2.imwrite(str(path), np.zeros((200, 400, 3), np.uint8))
    return path


@pytest.fixture
def knowledge(tmp_path):
    return {"folder": tmp_path, "ontology": ONTOLOGY, "references": None, "new_classes": []}


def run(image_path, knowledge, client, model=None):
    return run_component_detection(image_path, knowledge, model, "cpu", CONFIG, client)


def first_payload(client):
    """The JSON payload of the first user message the model was sent."""
    return json.loads(client.requests[0]["input"][1]["content"][0]["text"])


def test_ai_only_returns_the_vision_models_detections(image_path, knowledge):
    client = FakeClient(submit((1, [10, 10, 50, 40])))

    result = run(image_path, knowledge, client)

    assert result["image_id"] == "IMG-001"
    assert result["inference_mode"] == AI_ONLY
    assert result["ml_output"] is None
    # Overview pixels are converted back to original-image pixels, and no score is invented.
    assert result["openai_output"] == {
        "message": "checked",
        "detections": [{"class_id": 1, "class_name": "Damper", "bbox": [20, 20, 100, 80]}]}
    assert "detector" not in first_payload(client)


def test_ml_ai_passes_detector_boxes_on_and_keeps_them_unchanged(image_path, knowledge):
    client = FakeClient(submit((0, [12, 10, 50, 40]), (1, [60, 20, 90, 60])))

    result = run(image_path, knowledge, client, FakeDetector())

    assert result["inference_mode"] == ML_AI
    # Only the valid box survives, under the ontology's own name for the detector's alias.
    assert result["ml_output"] == {"detections": [
        {"class_id": 0, "class_name": "Insulator", "bbox": [20, 20, 100, 80],
         "confidence": 0.9}]}
    detector = first_payload(client)["detector"]
    assert detector["detections"][0]["bbox_xyxy"] == [10, 10, 50, 40]     # overview pixels
    assert detector["not_covered_class_ids"] == [1]
    # The vision model's list is the final one: a corrected box and one the detector missed.
    assert [d["bbox"] for d in result["openai_output"]["detections"]] == [
        [24, 20, 100, 80], [120, 40, 180, 120]]


def test_no_components_found_is_a_valid_empty_result(image_path, knowledge):
    result = run(image_path, knowledge, FakeClient(submit()))

    assert result["openai_output"]["detections"] == []


def test_an_invalid_submission_is_refused_and_can_be_corrected(image_path, knowledge):
    outside_the_view = [10, 10, 500, 40]
    client = FakeClient(submit((0, outside_the_view)), submit((0, [10, 10, 50, 40])))

    result = run(image_path, knowledge, client)

    refusal = json.loads(client.requests[1]["input"][0]["output"])
    assert refusal == {"status": "error", "code": "invalid_box"}
    assert len(result["openai_output"]["detections"]) == 1
    # The tokens of both model calls are counted, the refused one included.
    usage = result["openai_usage"]
    assert (usage["input_tokens"], usage["cached_input_tokens"], usage["output_tokens"]) == (
        2000, 800, 100)
    assert [call["cached_tokens"] for call in usage["calls"]] == [0, 800]


def test_no_valid_submission_within_the_turns_is_an_error(image_path, knowledge):
    not_in_ontology = submit((99, [10, 10, 50, 40]))
    client = FakeClient(not_in_ontology, not_in_ontology, not_in_ontology)

    with pytest.raises(ComponentError, match="no valid annotations"):
        run(image_path, knowledge, client)
    # The last allowed turn forces the model to submit.
    assert client.requests[-1]["tool_choice"]["name"] == "submit_annotations"


def test_a_close_up_view_is_attached_after_its_tool_result(image_path, knowledge):
    get_view = ("get_view", {"parent_view_id": "overview", "region_xyxy": [0, 0, 100, 50],
                             "reason": "look closer"})
    client = FakeClient(get_view, get_view, submit())

    run(image_path, knowledge, client)

    tool_result, picture = client.requests[1]["input"]
    assert json.loads(tool_result["output"])["view_id"] == "view-0-0-200-100"
    assert picture["content"][1]["type"] == "input_image"
    # Asking for the same region again reuses the view instead of spending the budget.
    assert json.loads(client.requests[2]["input"][0]["output"])["status"] == "ok"


def test_a_failing_detector_leaves_the_image_to_the_vision_model(image_path, knowledge):
    class BrokenDetector(FakeDetector):
        def predict(self, image, **options):
            raise RuntimeError("out of memory")

    result = run(image_path, knowledge, FakeClient(submit()), BrokenDetector())

    assert result["inference_mode"] == AI_ONLY
    assert result["ml_output"] is None


@pytest.mark.parametrize("detection", [
    {"class_id": 0, "class_name": "Damper", "bbox": [0, 0, 10, 10]},       # wrong name
    {"class_id": 7, "class_name": "Insulator", "bbox": [0, 0, 10, 10]},    # unknown class
    {"class_id": 0, "class_name": "Insulator", "bbox": [0, 0, 500, 10]},   # outside image
    {"class_id": 0, "class_name": "Insulator", "bbox": [10, 0, 10, 10]},   # no area
])
def test_validation_rejects_detections_that_are_not_valid(detection):
    with pytest.raises(ComponentError):
        validate_detections([detection], ONTOLOGY, width=400, height=200)


def test_the_model_must_call_a_tool_and_a_written_answer_is_reported(image_path, knowledge):
    client = FakeClient(submit((0, [10, 10, 50, 40])))
    run(image_path, knowledge, client)
    assert client.requests[0]["tool_choice"] == "required"

    client = FakeClient(("written answer", "I found two insulators near the top."))
    with pytest.raises(ComponentError, match="output_text 'I found two insulators"):
        run(image_path, knowledge, client)
