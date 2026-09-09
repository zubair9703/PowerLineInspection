"""Environment-derived configuration for every layer of the system."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _path(env_name, default):
    """Absolute path from an env var, resolved against the repo root when relative."""
    value = Path(os.getenv(env_name, default))
    return value if value.is_absolute() else ROOT / value


# Temporal
TEMPORAL_ADDRESS = os.getenv("TEMPORAL_ADDRESS", "localhost:7233")
TEMPORAL_NAMESPACE = os.getenv("TEMPORAL_NAMESPACE", "default")
TEMPORAL_TASK_QUEUE = os.getenv("TEMPORAL_TASK_QUEUE", "inspection-task-queue")

# Postgres
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = int(os.getenv("POSTGRES_PORT", "5433"))
POSTGRES_DB = os.getenv("POSTGRES_DB", "INSPECTION_DB")
POSTGRES_USER = os.getenv("POSTGRES_USER", "GEOKNO")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "GEOKNO@123")

# Inference
INFERENCE_DEVICE = os.getenv("INFERENCE_DEVICE", "auto")
TOWER_MODEL_PATH = _path("TOWER_MODEL_PATH", "Models/Tower/best_tower_detection.pt")
PHASE_MODEL_PATH = _path("PHASE_MODEL_PATH", "Models/CircuitsPhases/best_88B_99P.pt")

# Data and artifacts
SOURCE_GEOJSON = _path("SOURCE_GEOJSON", "Data/source/source_location.geojson")
VIDEO_DIR = _path("VIDEO_DIR", "Data/Videos")
# Videos posted to the API land here. Separate from Data/, which holds curated input and
# is mounted read-only in the container.
UPLOAD_DIR = _path("UPLOAD_DIR", "uploads")
RUNS_DIR = _path("RUNS_DIR", "runs")
MARKER_ICON = _path("MARKER_ICON", "assets/leaflet/marker-icon-2x.png")

# API
API_HOST = os.getenv("API_HOST", "0.0.0.0")
API_PORT = int(os.getenv("API_PORT", "8000"))
