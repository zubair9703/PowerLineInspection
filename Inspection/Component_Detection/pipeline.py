"""Component detection for one image. The stages, in the order they run:

    1. read the image and name it
    2. ML detector            proposes boxes, when one is given (ML + AI mode)
    3. vision model           finds the components, or corrects the detector's boxes
    4. validation             plain code checks the final boxes
    5. result                 the detector's output, unchanged, next to the final output

The vision model runs in both modes and its detections are the final ones. Without a
detector the mode is AI-only and the vision model finds every component itself.

A detection is {"class_id", "class_name", "bbox", "confidence"}: a class of the ontology,
and a box [x_min, y_min, x_max, y_max] in pixels of the original image. Only the ML
detector gives a confidence; the vision model has none to give.
"""

import logging
import re
from pathlib import Path

import cv2

from .knowledge import class_ids_by_name, class_names
from .openai_agent import ComponentError, OpenAIAgent
from .views import box_is_inside

logger = logging.getLogger(__name__)

ML_AI = "ML_AI"
AI_ONLY = "AI_ONLY"


def detect_with_model(model, image, ontology, confidence, device):
    """Stage 2: the ML detector's boxes for an image, in original-image pixels.

    Returns {"model_name", "not_covered_class_ids", "detections"}. Detector classes are
    matched to the ontology by name or alias; a box of a class the ontology does not have,
    or one outside the image, is left out. `not_covered_class_ids` are the ontology classes
    this detector cannot find, which the vision model is told to search for itself.
    """
    height, width = image.shape[:2]
    result = model.predict(image, imgsz=model.ckpt["train_args"]["imgsz"], conf=confidence,
                           device=device, verbose=False)[0]

    ids_by_name, names = class_ids_by_name(ontology), class_names(ontology)
    detections = []
    for box, raw_class, score in zip(result.boxes.xyxy.tolist(), result.boxes.cls.tolist(),
                                     result.boxes.conf.tolist()):
        class_id = ids_by_name.get(model.names[int(raw_class)])
        if class_id is None or not box_is_inside(box, width, height):
            continue
        detections.append({"class_id": class_id, "class_name": names[class_id],
                           "bbox": [round(value, 1) for value in box],
                           "confidence": round(score, 3)})

    covered = {ids_by_name[name] for name in model.names.values() if name in ids_by_name}
    return {"model_name": Path(model.ckpt_path).name,
            "not_covered_class_ids": [class_id for class_id in names if class_id not in covered],
            "detections": detections}


def validate_detections(detections, ontology, width, height):
    """Stage 4: check final detections against the ontology and the image.

    Nothing is repaired or clipped: a detection that is not valid raises ComponentError.
    """
    names = class_names(ontology)
    for detection in detections:
        if names.get(detection["class_id"]) != detection["class_name"]:
            raise ComponentError(f"a detection uses a class outside the ontology: "
                                 f"{detection['class_id']} {detection['class_name']!r}")
        if not box_is_inside(detection["bbox"], width, height):
            raise ComponentError(f"a detection is not a valid box inside the image: "
                                 f"{detection['bbox']}")


def run_component_detection(image_path, knowledge, model, device, config, client,
                            on_progress=None):
    """Run every stage for one image and return its result.

    `model` is the loaded ML detector, or None to skip it. `client` is an OpenAI client.
    `on_progress(turns_done, turns_allowed)` is called after every vision-model call so
    the caller can heartbeat; this function itself knows nothing about Temporal.

    Returns {"image_id", "inference_mode", "ml_output", "openai_output", "openai_usage"}.
    `ml_output` is the detector's own result, or None when it did not run; `openai_output`
    holds the final detections; `openai_usage` names the vision model, with the tokens it
    consumed over all of its calls for this image and for each call, for estimating what
    the run cost. `cached_input_tokens` is the part of `input_tokens` that OpenAI billed
    at its cached rate. An
    image the vision model submitted nothing for raises ComponentError: it has no result,
    which is different from a result with no detections.
    """
    image = cv2.imread(str(image_path))
    if image is None:
        raise ComponentError(f"cannot read {image_path}")
    image_id = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(image_path).stem).strip("-") or "image"
    ontology = knowledge["ontology"]

    # A detector that fails leaves the image to the vision model alone. The mode reported
    # is the one actually used, so the fallback shows in the result.
    detector = None
    if model is not None:
        try:
            detector = detect_with_model(model, image, ontology, config.component_conf, device)
        except Exception:
            logger.warning("the ML detector failed on %s; continuing AI-only", image_id,
                           exc_info=True)

    agent = OpenAIAgent(image, image_id, detector, knowledge, config, client, on_progress)
    openai_output = agent.run()
    validate_detections(openai_output["detections"], ontology, image.shape[1], image.shape[0])

    return {
        "image_id": image_id,
        "inference_mode": ML_AI if detector is not None else AI_ONLY,
        "ml_output": {"detections": detector["detections"]} if detector is not None else None,
        "openai_output": openai_output,
        "openai_usage": {
            "model": config.openai_model,
            "input_tokens": sum(call["input_tokens"] for call in agent.calls),
            "cached_input_tokens": sum(call["cached_tokens"] for call in agent.calls),
            "output_tokens": sum(call["output_tokens"] for call in agent.calls),
            "calls": agent.calls,
        },
    }
