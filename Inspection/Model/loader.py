"""Model loading and device selection.

Checkpoints are cached at module level so a long-lived worker loads each one once
rather than on every activity.

References:
- Ultralytics YOLO, the `YOLO(weights)` entry point cached here:
  https://docs.ultralytics.com/modes/predict/
- torch.cuda.is_available and torch.backends.mps.is_available, and what the MPS backend
  covers on Apple silicon: https://pytorch.org/docs/stable/notes/mps.html
"""

import torch
from ultralytics import YOLO

_MODELS = {}


def resolve_device(override=None):
    """The torch device to run on: an explicit name, or cuda -> mps -> cpu by availability.

    The same code therefore runs on an NVIDIA host, on Apple silicon, and in a container
    (where macOS exposes no accelerator and this resolves to cpu).
    """
    name = (override or "auto").lower()
    if name != "auto":
        return name
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


def load_model(model_path):
    """One YOLO checkpoint, loaded once per process."""
    key = str(model_path)
    if key not in _MODELS:
        _MODELS[key] = YOLO(model_path)
    return _MODELS[key]
