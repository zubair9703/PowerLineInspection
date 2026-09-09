# PL Inspection

Local ML inference for drone power line inspection: two-stage tower and circuit/phase
detection over drone video, with a georeferenced HUD, orchestrated by Temporal and
recorded in PostgreSQL.

`Notebook/tower_and_phase_djmd_inference.ipynb` is the reference implementation the
`Inspection/` package was ported from.

## Prerequisites

Temporal and PostgreSQL both run in Docker, each from its own compose file, and must be
up before the application starts:

- Temporal: server on `7233`, UI on `8080`, on the `temporal-network` network
- Application database: PostgreSQL published on `5433`, with the database and
  credentials from `.env.example`

Start each with `docker compose up -d` in its own directory.

## Setup

```bash
uv sync
cp .env.example .env          # adjust if your ports or credentials differ
uv run alembic upgrade head   # creates inspections and frame_detections
uv run python -m Docker_Sanity.check_environment
```

The sanity check must be green before starting the worker; it verifies Temporal,
PostgreSQL and its schema, both model files, the source location, the resolved inference
device, and that an mp4v writer can actually be opened.

## Running

One process runs both the API and the Temporal worker:

```bash
uv run python main.py             # API on http://localhost:8000, worker on the task queue
```

The container below publishes the same port, so stop it (`docker compose -f
Deployment/docker-compose.yml down`) before running on the host. If the port is taken,
startup stops immediately with `the API could not start on 0.0.0.0:8000`.

Start an inspection by posting the video, and read the results back:

```bash
curl -X POST localhost:8000/inspections \
  -F "file=@Data/Videos/DJI_20260329103516_0042_Z.MP4" \
  -F "source_location=@Data/source/source_location.geojson" \
  -F "max_frames=300"

curl localhost:8000/inspections/1
curl 'localhost:8000/inspections/1/frames?limit=5'
```

The request is a multipart form carrying the two inputs an inspection needs:

| Field | Meaning |
| --- | --- |
| `file` | the video, uploaded. Streamed to `uploads/` in chunks, so clip size is never held in memory |
| `video_path` | instead of `file`: a clip already on the server, relative to `Data/Videos` unless absolute |
| `source_location` | the source as a GeoJSON point, uploaded. Parsed on arrival, so a bad one fails immediately rather than after a clip has been processed |
| `source_geojson_path` | instead of `source_location`: a GeoJSON already on the server |
| `max_frames` | optional, the whole clip by default |
| `device` | optional, overrides `INFERENCE_DEVICE` for this run |

Exactly one of `file` and `video_path` is required. The source location is optional in
both forms and falls back to `SOURCE_GEOJSON` from the environment; supplying both forms
of it is rejected.

Progress is visible in the Temporal UI at http://localhost:8080.

Uploaded videos and source files are kept in `uploads/`, named with a random prefix so
two files of the same name cannot collide. Artifacts land in `runs/<id>_<clip>/`: the
annotated MP4, the cached telemetry track, each model's own detections
(`towers.jsonl`, `phases.jsonl`), and the merged per-frame detections
(`detections.jsonl`). PostgreSQL stores the run summary and one row per frame; the paths
point at these files.

## Workflows

`InspectionWorkflow` sequences the run and starts one child workflow per model, so each
model has its own history, timeouts and retries in the Temporal UI:

| Workflow | Activity | Does |
| --- | --- | --- |
| `InspectionWorkflow` | `mark_running`, `probe_video`, `extract_telemetry`, `annotate_video`, `persist_results` | prepares the inputs, draws the results of both models with the geo HUD, and stores them |
| `TowerDetectionWorkflow` | `detect_towers` | stage 1: the tower model over the clip, to `towers.jsonl` |
| `PhaseDetectionWorkflow` | `detect_phases` | stage 2: the circuit and phase model, keyed off the stage-1 boxes, to `phases.jsonl` |

Stage 2 is keyed off stage 1, so the two run in sequence, and each pass decodes the clip
itself: separating the models costs the extra decodes and buys a model that can be
retried, re-run or replaced without touching the other.

## Inference device

`INFERENCE_DEVICE` accepts `auto` (the default), `cuda`, `mps` or `cpu`. `auto` resolves
`cuda -> mps -> cpu` by availability, so the same code runs on an NVIDIA host, on Apple
silicon, and in a container. Docker on macOS exposes no accelerator, so a container here
always resolves to `cpu`; on an NVIDIA host, uncomment the GPU reservation in
`Deployment/docker-compose.yml` and build with
`--build-arg TORCH_INDEX_URL=https://download.pytorch.org/whl/cu124`.

## Running in Docker

```bash
docker compose -f Deployment/docker-compose.yml up --build
```

The container joins Temporal's existing `temporal-network` and reaches the application
database through `host.docker.internal:5433`.

## Database changes

Models live in `Database/Models/`. After changing one:

```bash
uv run alembic revision --autogenerate -m "what changed"
uv run alembic upgrade head
uv run alembic check          # confirms models and migrations agree
```
