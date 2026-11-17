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

# Folders. Everything the system reads is under INPUT_DIR: the model weights, the
# component knowledge and, as INPUT_DIR/<inspection ID>/, the local copy of each
# inspection dataset. The final document of an inspection goes to OUTPUT_DIR/<inspection
# ID>/, and what the runs write on the way (per-model detections, telemetry caches, the
# annotated video, the assignment audit) to RUNS_DIR.
INPUT_DIR = _path("INPUT_DIR", "input")
OUTPUT_DIR = _path("OUTPUT_DIR", "output")
RUNS_DIR = _path("RUNS_DIR", "runs")

# The names of the model, knowledge and report folders, both under INPUT_DIR and under
# S3_PATH.
MODELS_FOLDER = os.getenv("MODEL", "Models")
KNOWLEDGE_FOLDER = os.getenv("KNOWLEDGE", "knowledge")
REPORT_FOLDER = os.getenv("REPORT", "report")

# S3: the bucket and folder the backend works under, as s3://bucket/folder, and the keys
# to read it with. Whatever files of the model weights, the knowledge packs and the
# report that are not in INPUT_DIR are downloaded from there when the backend starts:
# the pictures among them are kept in S3 and not in the repository. Datasets are still read from a local folder.
S3_PATH = os.getenv("S3_PATH", "")
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY", "")

# Inference
INFERENCE_DEVICE = os.getenv("INFERENCE_DEVICE", "auto")
TOWER_MODEL_PATH = _path("TOWER_MODEL_PATH",
                         INPUT_DIR / MODELS_FOLDER / "Tower/best_tower_detection.pt")
PHASE_MODEL_PATH = _path("PHASE_MODEL_PATH",
                         INPUT_DIR / MODELS_FOLDER / "CircuitsPhases/best_88B_99P.pt")

# Component detection on images. Its vision model is hosted by OpenAI: every image run
# sends the image there and is billed, so it stays off until switched on here, and it
# needs OPENAI_API_KEY in the environment.
COMPONENT_DETECTION_ENABLED = os.getenv("COMPONENT_DETECTION_ENABLED", "false").lower() == "true"
COMPONENT_MODEL_PATH = _path("COMPONENT_MODEL_PATH",
                             INPUT_DIR / MODELS_FOLDER / "Component/components.pt")
COMPONENT_KNOWLEDGE_DIR = _path("COMPONENT_KNOWLEDGE_DIR",
                                INPUT_DIR / KNOWLEDGE_FOLDER / "components")

# Earth-peak detection on the image of the tower. The same OpenAI vision model locates the
# peaks, so it is billed too and stays off until switched on; it needs OPENAI_API_KEY.
EARTH_PEAK_DETECTION_ENABLED = os.getenv("EARTH_PEAK_DETECTION_ENABLED",
                                         "false").lower() == "true"
EARTH_PEAK_KNOWLEDGE_DIR = _path("EARTH_PEAK_KNOWLEDGE_DIR",
                                 INPUT_DIR / KNOWLEDGE_FOLDER / "earth_peak")

# The vision model's check of the circuits and phases on the image of the tower. After the
# circuit and phase model, the same OpenAI vision model corrects what it proposed, or
# finds the circuits by itself. Billed too, so off until switched on; needs OPENAI_API_KEY.
CIRCUIT_PHASE_AGENT_ENABLED = os.getenv("CIRCUIT_PHASE_AGENT_ENABLED",
                                        "false").lower() == "true"
CIRCUIT_PHASE_KNOWLEDGE_DIR = _path("CIRCUIT_PHASE_KNOWLEDGE_DIR",
                                    INPUT_DIR / KNOWLEDGE_FOLDER / "circuit_phase")

# The inspection report for the client, a PDF made from the inspection document. Its
# severity table, defect class mapping and logos are in the report folder.
# The pages are printed with headless Chrome or Chromium: CHROME_PATH names the program,
# and without it the usual places on Linux and macOS are tried.
REPORT_DIR = _path("REPORT_DIR", INPUT_DIR / REPORT_FOLDER)
CHROME_CANDIDATES = ("/usr/bin/chromium", "/usr/bin/google-chrome",
                     "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
CHROME_PATH = os.getenv("CHROME_PATH") or next(
    (path for path in CHROME_CANDIDATES if Path(path).exists()), "")

# API
API_HOST = os.getenv("API_HOST", "0.0.0.0")
API_PORT = int(os.getenv("API_PORT", "8000"))
