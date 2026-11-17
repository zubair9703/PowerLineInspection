"""The vision model's work on one image: a conversation of model calls and tool runs.

The model is one of OpenAI's, named by `openai_model` in the config (Sol at present), so
every run sends the image to OpenAI and is billed. It looks at a shrunk overview of the
image, may ask for close-up views through
the `get_view` tool, and finishes by calling `submit_annotations` with the complete list
of boxes. `OpenAIAgent` holds the one thing that changes along the way: the conversation.

References:
- OpenAI Responses API -- `responses.create`, `previous_response_id` for continuing a
  stored conversation, and function calling with strict schemas:
  https://platform.openai.com/docs/api-reference/responses
"""

import base64
import json
import logging
import math
import time

from openai import APIConnectionError, InternalServerError, RateLimitError
from openai import pydantic_function_tool
from pydantic import BaseModel, ConfigDict, ValidationError

from .knowledge import class_names
from .prompts import (DETECTOR_POLICY, NEW_CLASS_POLICY, PLANNER_POLICY, annotate_message,
                      inspect_view_message)
from .views import make_view, to_original

logger = logging.getLogger(__name__)

# Problems that usually pass, so the same request is worth sending again.
TEMPORARY_API_ERRORS = (APIConnectionError, RateLimitError, InternalServerError)

STRICT = ConfigDict(extra="forbid", allow_inf_nan=False)


class ComponentError(ValueError):
    """Component detection could not produce a result for the image."""


# The arguments of the model's two tools. They have no defaults: OpenAI's strict function
# schemas require every field. The class docstrings are the tool descriptions.
class BoxProposal(BaseModel):
    model_config = STRICT
    class_id: int
    bbox_xyxy: list[float]
    review_flags: list[str]


class GetView(BaseModel):
    """Inspect a prepared view, or a region of it, at higher effective resolution."""

    model_config = STRICT
    parent_view_id: str
    region_xyxy: list[float] | None
    reason: str


class SubmitAnnotations(BaseModel):
    """Submit the final, complete list of boxes for the whole image, in overview pixels."""

    model_config = STRICT
    annotations: list[BoxProposal]
    findings: list[str]


TOOL_ARGUMENTS = {"get_view": GetView, "submit_annotations": SubmitAnnotations}


def tool_definitions(tools):
    """The tools as the Responses API takes them, from {tool name: its arguments}."""
    return [{"type": "function",
             **pydantic_function_tool(model, name=name, description=model.__doc__)["function"]}
            for name, model in tools.items()]


def api_input(message, image_detail):
    """A message in the form the Responses API takes. Images are sent inline as PNG."""
    if message["role"] == "system":
        return {"role": "system", "content": message["text"]}
    if message["role"] == "tool":
        return {"type": "function_call_output", "call_id": message["call_id"],
                "output": json.dumps(message["output"])}

    content = [{"type": "input_text", "text": message["text"]}]
    for image in message["images"]:
        png = image if isinstance(image, bytes) else image.read_bytes()
        content.append({"type": "input_image", "detail": image_detail,
                        "image_url": "data:image/png;base64," + base64.b64encode(png).decode()})
    return {"role": "user", "content": content}


def call_model(client, config, input_items, options):
    """One Responses call. A network, rate-limit or server error is tried again first."""
    for attempt in range(config.openai_transport_retries + 1):
        try:
            return client.responses.create(
                model=config.openai_model, input=input_items,
                reasoning={"effort": config.openai_effort},
                service_tier=config.openai_service_tier,
                timeout=config.openai_request_timeout_s, **options)
        except TEMPORARY_API_ERRORS:
            if attempt == config.openai_transport_retries:
                raise
            time.sleep(2 ** attempt)


def call_usage(response):
    """The tokens one model call consumed, as OpenAI reported them, or None."""
    if response.usage is None:
        return None
    details = response.usage.input_tokens_details
    return {
        "input_tokens": response.usage.input_tokens,
        "cached_tokens": details.cached_tokens,
        "cache_write_tokens": getattr(details, "cache_write_tokens", None),
        "output_tokens": response.usage.output_tokens,
    }


def describe_reply(response):
    """What a reply without a tool call held instead, for the error that reports it."""
    parts = []
    status = getattr(response, "status", None)
    if status and status != "completed":
        details = getattr(response, "incomplete_details", None)
        reason = getattr(details, "reason", None)
        parts.append(f"status {status}" + (f" ({reason})" if reason else ""))
    for item in response.output:
        if item.type != "message":
            parts.append(item.type)             # reasoning, for example
            continue
        for content in item.content:
            text = getattr(content, "text", None) or getattr(content, "refusal", None)
            parts.append(f"{content.type} {text[:300]!r}" if text else content.type)
    return "; ".join(parts) or "an empty reply"


class OpenAIAgent:
    """One conversation with the vision model about one image.

    It keeps what changes while the conversation goes on: the messages still to be sent,
    the views made so far, how much of the turn and view budgets is used, and the tokens
    the model has consumed. `run` works through the whole conversation and returns the
    model's final output; `calls` then holds what each model call consumed, as OpenAI
    reported it.

    Each later call continues the stored conversation, so OpenAI reads the earlier
    messages again. They count as input tokens again but are billed at the cached rate;
    `cached_tokens` in each entry of `calls` is that part of the call's `input_tokens`.

    This class asks for components. An agent that asks for something else on an image
    keeps the conversation and replaces what is particular to it: `tools` and
    `submit_tool`, `_first_messages` and `_submit`.
    """

    tools = TOOL_ARGUMENTS                  # tool name -> its arguments
    submit_tool = "submit_annotations"      # the tool that ends the conversation

    def __init__(self, image, image_id, detector, knowledge, config, client, on_progress=None):
        self.image = image                  # the original image, as OpenCV reads it
        self.image_id = image_id
        self.detector = detector            # the ML detector's output, or None
        self.knowledge = knowledge
        self.config = config
        self.client = client
        self.on_progress = on_progress

        self.views = {}                     # view id -> view, see views.make_view
        self.turns_used = 0
        self.views_used = 0
        self.calls = []                     # per model call: the tokens it consumed
        # OpenAI keeps the conversation up to its last response, so only newer messages
        # are sent with the next call.
        self.unsent_messages = []
        self.previous_response_id = None

    def run(self):
        """Ask the model and run its tools in turn, until it submits its annotations.

        Returns {"message", "detections"}: the model's findings and its complete final
        list of detections, in original-image pixels.
        """
        # Every submitted box is measured against this whole-image view.
        self.views["overview"] = make_view(self.image, "overview", self.config.openai_longest_edge)
        self.unsent_messages = self._first_messages()
        while self.turns_used < self.config.openai_max_turns:
            call = self._ask()
            openai_output = self._run_tool(call)
            if openai_output is not None:
                logger.info("vision model finished %s in %d calls", self.image_id,
                            self.turns_used)
                return openai_output
        raise ComponentError(f"the vision model submitted no valid annotations within "
                             f"{self.config.openai_max_turns} turns")

    def _budget(self):
        return {"planner_turns": self.config.openai_max_turns - self.turns_used,
                "view_requests": self.config.openai_max_view_requests - self.views_used}

    def _first_messages(self):
        """The instructions and the first message, with the overview picture."""
        # The extra instructions are added only when their inputs are present.
        policy = PLANNER_POLICY
        if self.detector is not None:
            policy += DETECTOR_POLICY
        if self.knowledge["new_classes"]:
            policy += NEW_CLASS_POLICY
        return [
            {"role": "system", "text": policy},
            annotate_message(self.image_id, self.views["overview"], self.knowledge,
                             self._budget(), self.detector)]

    def _ask(self):
        """Send the new messages and return the tool call the model made.

        The model has to call one of its tools on every turn. Left to choose, it now and
        then ends a turn with a written answer instead, which is no result. A reply that
        still holds no tool call, such as a refusal or one cut short, raises
        ComponentError saying what it held.
        """
        options = {"tools": tool_definitions(self.tools), "parallel_tool_calls": False,
                   "store": True, "tool_choice": "required"}
        if self.previous_response_id is not None:
            options["previous_response_id"] = self.previous_response_id
        # On the last turn the model must submit, so the paid work ends with annotations.
        if self.turns_used == self.config.openai_max_turns - 1:
            options["tool_choice"] = {"type": "function", "name": self.submit_tool}

        response = call_model(
            self.client, self.config,
            [api_input(message, self.config.openai_image_detail)
             for message in self.unsent_messages], options)
        self.unsent_messages = []
        self.previous_response_id = response.id
        self.turns_used += 1
        usage = call_usage(response)
        if usage is not None:
            self.calls.append(usage)
        if self.on_progress:
            self.on_progress(self.turns_used, self.config.openai_max_turns)

        calls = [item for item in response.output if item.type == "function_call"]
        if not calls:
            raise ComponentError("the vision model answered without calling a tool, so it "
                                 f"submitted no annotations. Its reply: {describe_reply(response)}")
        return calls[0]

    def _run_tool(self, call):
        """Run the tool the model asked for and queue its result as the next message.

        Returns the final output once the model has submitted valid annotations. Anything
        the model got wrong is answered with an error result, so it can try again.
        """
        openai_output = None
        if call.name not in self.tools:
            output = {"status": "error", "code": "unknown_tool"}
        else:
            try:
                arguments = self.tools[call.name].model_validate_json(call.arguments)
            except ValidationError:
                output = {"status": "error", "code": "invalid_arguments"}
            else:
                if call.name == "get_view":
                    output = self._get_view(arguments)
                else:
                    output, openai_output = self._submit(arguments)

        self.unsent_messages.append({"role": "tool", "call_id": call.call_id, "output": output})
        if call.name == "get_view" and output["status"] == "ok":
            # The picture follows the tool result as a message of its own.
            self.unsent_messages.append(inspect_view_message(
                self.image_id, self.views[output["view_id"]], self._budget()))
        return openai_output

    def _get_view(self, arguments):
        """Make the view the model asked for, or find it again, and return the tool result."""
        parent = self.views.get(arguments.parent_view_id)
        if parent is None:
            return {"status": "error", "code": "unknown_view"}

        height, width = self.image.shape[:2]
        view_id, crop = arguments.parent_view_id, None
        if arguments.region_xyxy is not None:
            # The region is in the parent view's pixels; the crop is cut from the original.
            try:
                region = to_original(arguments.region_xyxy, parent["transform"])
            except ValueError:
                return {"status": "error", "code": "invalid_region"}
            crop = [max(0, math.floor(region[0])), max(0, math.floor(region[1])),
                    min(width, math.ceil(region[2])), min(height, math.ceil(region[3]))]
            # A view is named after its crop, so a repeated request reuses the view.
            view_id = ("overview" if crop == [0, 0, width, height]
                       else "view-" + "-".join(str(value) for value in crop))

        if view_id not in self.views:
            if self.views_used >= self.config.openai_max_view_requests:
                return {"status": "error", "code": "view_budget_exhausted"}
            self.views[view_id] = make_view(self.image, view_id, self.config.openai_longest_edge,
                                            crop)
            self.views_used += 1

        transform = self.views[view_id]["transform"]
        return {"status": "ok", "view_id": view_id,
                "coordinate_frame": "model_image_pixels",
                "submitted_dimensions": [transform["visible_width"],
                                         transform["visible_height"]],
                "transform": transform,
                "image_attached_in_next_message": True}

    def _submit(self, arguments):
        """(tool result, final output or None) for the boxes the model submitted.

        The boxes arrive in overview pixels and are converted to original-image pixels.
        A box outside the overview or a class outside the ontology gives an error result
        and no output, so the model can submit again.
        """
        names = class_names(self.knowledge["ontology"])
        transform = self.views["overview"]["transform"]
        detections = []
        for proposal in arguments.annotations:
            try:
                bbox = to_original(proposal.bbox_xyxy, transform)
            except ValueError:
                return {"status": "error", "code": "invalid_box"}, None
            if proposal.class_id not in names:
                return {"status": "error", "code": "invalid_box"}, None
            detections.append({"class_id": proposal.class_id,
                               "class_name": names[proposal.class_id],
                               "bbox": [round(value, 1) for value in bbox]})

        openai_output = {"message": " ".join(arguments.findings), "detections": detections}
        return {"status": "ok", "annotation_count": len(detections)}, openai_output
