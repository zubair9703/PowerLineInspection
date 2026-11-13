---
name: image-detection-pipeline-contract
description: Define, simplify, review, or implement image-detection contracts and integrate optional ML inference plus mandatory GPT-Sol processing into the repository's existing Temporal workflows. Use when extending existing workflow paths, activities, schemas, or result handling for this pipeline.
---

# Image Detection Pipeline Contract

## Purpose

Use this skill to keep the image-detection pipeline's contracts simple and implementation-ready while integrating it into the repository's existing Temporal workflow architecture. This is an extension of existing orchestration, not a request to create a separate Temporal application or standalone top-level workflow.

The pipeline supports two inference paths:

1. **ML + AI:** an ML detector (currently YOLO) produces initial detections, then GPT-Sol examines the image and detector output and returns the final detections.
2. **AI-only:** the ML detector is skipped and GPT-Sol performs detection directly from the image.

GPT-Sol is mandatory in both paths. Its output is the authoritative final detection result.

## Scope boundaries

Keep this skill limited to image ingestion, image preparation, optional ML inference, GPT-Sol processing, result validation, and final result construction.

Do not add telemetry extraction, telemetry storage, telemetry processing, flight or camera metadata, quadrant assignment, or any dependency on telemetry. These are handled separately and are not part of this pipeline contract.

Do not design API endpoints, frontend behavior, deployment infrastructure, or a new knowledge-management system unless the user explicitly asks for those tasks.

## Core rules

- Keep the external input small. The user supplies the image or image folder. An example image with an annotation overlay may be supplied optionally.
- Do not ask the user to supply ontology, class definitions, the reference gallery, model weights, model configuration, or other backend-managed knowledge.
- Load ontology, reference gallery, model configuration, and model resources from the backend's existing configuration and services.
- The choice to run the ML detector is controlled by backend configuration or the existing processing mode. Do not require the user to select an inference mode unless the existing product contract explicitly requires it.
- If the detector runs, pass both the original image and its detections to GPT-Sol.
- If the detector does not run, pass the image to GPT-Sol without detector output.
- GPT-Sol must return the complete final detection list. It must not return only suggestions, feedback, differences, or a patch to the detector output.
- Preserve the original detector result separately for traceability. Do not overwrite it with GPT-Sol's corrected result.
- Treat `sol_output.detections` as the authoritative final detections in every successful run.
- Use one detection representation across detector and GPT-Sol outputs wherever practical.
- Keep the design readable. Do not introduce unnecessary classes, wrappers, helper functions, activities, task queues, or workflow layers.
- Inspect and follow the repository's existing naming, typing, validation, logging, and Temporal patterns before changing code. Avoid unrelated refactoring.

## Input contract

Normalize a single image or an image folder into a list of image records before workflow processing. A single-image request is represented as a list containing one item.

Recommended normalized input:

```json
{
  "images": [
    {
      "image_id": "IMG_001",
      "image_uri": "s3://bucket/inspection/IMG_001.jpg"
    }
  ],
  "example_overlay_uri": null
}
```

### Input rules

- `images` is required and must contain at least one image.
- Each image record has a stable `image_id` and an addressable `image_uri`.
- `example_overlay_uri` is optional. It represents an optional user-provided example image with an annotation overlay; it is not the backend reference gallery.
- If the ingress layer receives a local folder, uploaded archive, or file upload, resolve it into image records before starting the workflow.
- Prefer object-storage references over passing image bytes or machine-local filesystem paths between Temporal activities.
- Do not add user-supplied fields for ontology, reference gallery, class mapping, model weights, confidence thresholds, or inference mode unless an explicit product requirement changes the contract.

## Backend-managed context

The following information is resolved internally and is not part of the user's input contract:

- Ontology and canonical class identifiers/names.
- Reference gallery and class examples.
- ML model weights and inference configuration.
- GPT-Sol configuration and prompt/context configuration.

Pass only the context needed by each processing stage. Do not expose internal paths, credentials, model configuration, or the full ontology/reference gallery in the external response.

## Processing contract

The common processing sequence is:

1. Validate the request and resolve the image records.
2. Prepare each image for inference while retaining the relationship to the original image and its dimensions.
3. Run the ML detector only when enabled by backend configuration.
4. Call GPT-Sol for every image, whether or not the detector ran.
5. Validate GPT-Sol's complete result against the ontology and image coordinate space.
6. Construct the final response while preserving the original detector output when it exists.

### GPT-Sol input

GPT-Sol receives:

- The image being processed.
- The optional ML detector output for that same image.
- Backend-loaded ontology and reference gallery.
- The optional example overlay, only when one was supplied and the implementation uses it as an additional visual example.

GPT-Sol must:

- Detect requested components directly when no ML output is supplied.
- Verify the ML detections when ML output is supplied.
- Correct incorrect class assignments and bounding boxes.
- Identify missing detections.
- Use canonical classes from the backend ontology.
- Return the full final detection list, including unchanged detections.
- Return a concise, user-relevant message describing the result.

GPT-Sol must not be treated as a feedback-only stage. Do not create a human feedback loop or a separate correction-approval stage unless explicitly requested.

## Detection representation

Use a compact, consistent detection object:

```json
{
  "class_id": 6,
  "class_name": "Insulator - Perfect",
  "bbox": [1181, 911, 1417, 2695],
  "confidence": 0.91
}
```

### Detection rules

- `class_id` and `class_name` must correspond to the backend ontology.
- `bbox` is `[x_min, y_min, x_max, y_max]` in pixel coordinates relative to the original image.
- Convert detections back from resized, padded, or cropped inference coordinates to the original image coordinate space before returning them.
- `confidence` is optional. Include it only when the producing model supplies a meaningful confidence value. Do not invent a GPT-Sol confidence score.
- Do not add extra detection fields without a concrete downstream requirement.
- Validate bounding-box ordering and ensure coordinates fall within the original image dimensions.

## Output contract

Return one result per processed image. For a folder, return a collection of image results; for a single image, the collection contains one result.

Recommended output:

```json
{
  "results": [
    {
      "image_id": "IMG_001",
      "inference_mode": "ML_AI",
      "yolo_output": {
        "detections": [
          {
            "class_id": 6,
            "class_name": "Insulator - Perfect",
            "bbox": [1181, 920, 1411, 2686],
            "confidence": 0.91
          }
        ]
      },
      "sol_output": {
        "message": "Detected and verified the visible components.",
        "detections": [
          {
            "class_id": 6,
            "class_name": "Insulator - Perfect",
            "bbox": [1181, 911, 1417, 2695]
          }
        ]
      }
    }
  ]
}
```

### Output rules

- `image_id` identifies the input image.
- `inference_mode` is determined by the backend and describes the path actually used. Use `ML_AI` when the ML detector ran and `AI_ONLY` when it did not.
- `yolo_output` contains the original detector result and is `null` when the detector was skipped.
- `sol_output` is required for every successful image result.
- `sol_output.message` is a concise result message, not internal reasoning or a list of proposed corrections.
- `sol_output.detections` contains the complete final detection list and is authoritative.
- An empty `detections` list is valid only when processing succeeded and no target components were found. Do not use an empty list to hide a processing failure.
- Keep internal prompts, ontology contents, reference-gallery paths, model configuration, and implementation diagnostics out of the public result.

AI-only example:

```json
{
  "image_id": "IMG_001",
  "inference_mode": "AI_ONLY",
  "yolo_output": null,
  "sol_output": {
    "message": "Detected the visible components.",
    "detections": []
  }
}
```

The empty list above is illustrative; return it only when GPT-Sol successfully inspected the image and found no requested components.

## Temporal integration guidance

This image-detection capability is part of the repository's **existing Temporal workflows**. Extend the current workflow execution path; do not design or deploy it as a separate orchestration system.

### Integration rules

- Start by identifying which existing workflow receives or processes the image/image-folder request. Integrate the detection stages into that workflow at the appropriate point in its current lifecycle.
- Do not create a new top-level workflow, child workflow, task queue, worker, or separate Temporal service solely for this capability.
- Reuse the existing workflow input, workflow state, task queues, workers, activity executors, concurrency limits, retry policies, timeouts, and observability conventions wherever they fit.
- Do not rename, replace, or restructure existing workflows just to match the example names in this skill.
- Treat the stage names below as logical responsibilities, not a requirement to create one new activity for every stage. Extend an existing activity when that is the repository's established pattern; add a new activity only when it creates a meaningful boundary for external I/O, model execution, isolation, retries, or resource management.
- Keep workflow code deterministic. Put external or nondeterministic work—such as reading image objects, running model inference, and calling GPT-Sol—in activities or existing activity wrappers, following the repository's patterns.
- The existing workflow remains responsible for orchestration. Both inference paths must converge on the same GPT-Sol processing step before the workflow completes its image-detection path.

### Logical stage responsibilities

| Stage | Responsibility |
|---|---|
| Image preparation | Validate/resolve the image and retain image identity and original dimensions. Reuse the existing preparation stage when available. |
| Optional ML inference | Run the configured detector and produce initial detections. Skip this stage when ML inference is disabled. |
| GPT-Sol inference | Always run for a successfully prepared image; provide the image, optional ML detections, and backend-managed visual knowledge. |
| Result validation | Validate the complete GPT-Sol detections and response structure. Reuse existing validation where suitable. |
| Result assembly | Preserve the original ML result when present and expose GPT-Sol's detections as the final result. Keep this as ordinary workflow/application logic unless the existing architecture requires an activity. |

### Execution and data handling

- Skip optional ML inference when it is disabled; do not invoke a dummy activity to represent the skipped stage.
- Always execute GPT-Sol for every successfully prepared image, whether or not the ML detector ran.
- Pass storage references and compact, serializable metadata between activities rather than large image byte arrays where practical.
- Keep large model objects, open file handles, clients, and non-serializable runtime objects out of workflow inputs, outputs, and history.
- Preserve the current task-queue routing. If an existing inference task queue or worker already handles model/GPT calls, use it according to the repository's established design rather than creating another one.
- For folder input, preserve the mapping from each `image_id` to its result. Use the existing workflow's batch, fan-out, concurrency, and aggregation pattern; do not assume that each image needs its own top-level workflow.
- Apply retry and timeout behavior using the repository's existing Temporal conventions. Avoid retrying deterministic validation failures as though they were transient service failures.
- Do not add a separate result-merging activity merely to combine a small number of fields. Assemble the final response in the existing workflow or application layer, following repository conventions.

### Compatibility and change control

- Prefer additive changes to existing workflow contracts. Consider existing workflow histories and deployments before changing workflow definitions or serialized payload shapes.
- If a workflow input/output schema must change, follow the repository's existing versioning and backward-compatibility approach. Do not assume old workflow executions can be replayed safely after arbitrary workflow-code changes.
- Keep existing workflow IDs, task-queue names, worker topology, and unrelated stages unchanged unless a concrete technical requirement justifies a change.
- Do not refactor the broader Temporal architecture as part of implementing image detection. Record any necessary architectural change separately and explain why it is required.

## Implementation workflow for Claude

When asked to design, review, or implement this pipeline:

1. Inspect the existing repository structure and trace the current Temporal workflow that handles the relevant image/image-folder request. Locate its input/output schemas, workflow definitions, activities, task-queue routing, worker configuration, model adapters, and tests.
2. Summarize the current contract and identify only the changes needed to satisfy this skill.
3. Reuse existing types and naming conventions where they are suitable. Do not create parallel schemas for the same concept.
4. Make the smallest coherent change inside the existing workflow path. Reuse current activities and worker/task-queue configuration where appropriate; do not create a standalone workflow or duplicate orchestration. Keep modules focused and code easy for a developer to follow.
5. Ensure both inference paths converge on the same GPT-Sol stage.
6. Ensure the final response preserves the original ML output when present and always exposes GPT-Sol's complete final detections.
7. Add or update tests for ML + AI, AI-only, empty successful detections, invalid detections, and image-to-result mapping for folder input.
8. Run the relevant tests and report what changed, what passed, and any unresolved assumptions.

Do not invent repository details. If an existing implementation conflicts with this contract, explain the conflict and make the smallest justified correction.

## Acceptance checklist

- [ ] Input supports one image and a folder of images.
- [ ] Optional example overlay is not mandatory and is distinct from the backend reference gallery.
- [ ] Ontology and reference gallery are loaded by the backend, not supplied by the user.
- [ ] ML inference is optional and controlled internally.
- [ ] GPT-Sol runs in both ML + AI and AI-only modes.
- [ ] GPT-Sol receives the image and optional ML detections, but no unrelated context.
- [ ] GPT-Sol returns the complete final detections, not just feedback or changes.
- [ ] Original ML detections are preserved separately when available.
- [ ] Final detections use canonical ontology classes and original-image pixel coordinates.
- [ ] Output contains one clearly mapped result per input image.
- [ ] Telemetry and all telemetry-dependent processing remain outside this pipeline.
- [ ] Image detection is integrated into the existing Temporal workflow path; no standalone top-level workflow, child workflow, task queue, or worker was added without a demonstrated need.
- [ ] Existing worker topology, routing, concurrency controls, retries, timeouts, and workflow conventions are preserved.
- [ ] Temporal orchestration follows existing project patterns without unnecessary activities or abstractions.
