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
PostgreSQL and its schema, both model files, the resolved inference device, and that an
mp4v writer can actually be opened.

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

The request is a multipart form carrying the two inputs an inspection needs. Both are
uploads: the API keeps no library of its own, so there is no server-side path to name.

| Field | Meaning |
| --- | --- |
| `file` | required. The video. Streamed to `uploads/` in chunks, so clip size is never held in memory |
| `source_location` | required. The source as a GeoJSON point. Parsed on arrival, so a bad one fails immediately rather than after a clip has been processed |
| `max_frames` | optional, the whole clip by default |

Progress is visible in the Temporal UI at http://localhost:8080.

Both uploads are kept in `uploads/`, named with a random prefix so two files of the same
name cannot collide. Artifacts land in `runs/<id>_<clip>/`: the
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

`INFERENCE_DEVICE` accepts `auto` (the default), `cuda`, `mps` or `cpu`, and applies to
every run -- it is not settable per request. `auto` resolves `cuda -> mps -> cpu` by
availability, so the same code runs on an NVIDIA host, on Apple silicon, and in a
container. Docker on macOS exposes no accelerator, so a container here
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

## References

The specifications, algorithms and libraries the code leans on. Each module repeats the
entries that apply to it in its own docstring, next to the code that uses them.

### Formats and specifications

| Used in | Reference |
| --- | --- |
| `Inspection/Geolocation_Meta_Data_Extraction/telemetry.py` | ISO/IEC 14496-12, ISO base media file format -- the `moov/trak/mdia/minf/stbl` atom tree and the `stsz`/`stsc`/`stco`/`co64` sample tables the MP4 parser walks |
| same | Apple, [QuickTime File Format Specification, Movie Atoms](https://developer.apple.com/library/archive/documentation/QuickTime/QTFF/QTFFChap2/qtff2.html) -- the freely readable description of those tables |
| same | [MP4RA](https://mp4ra.org/) -- registered box and handler types, including the `meta` handler that marks the timed-metadata track |
| same | [Protocol Buffers encoding](https://protobuf.dev/programming-guides/encoding/) -- varints and wire types, used to read the DJI `djmd` samples. DJI publishes no schema for that payload; the GPS field numbers were identified from this firmware's own files |
| `Inspection/Geolocation_Meta_Data_Extraction/geodesy.py` | [RFC 7946, The GeoJSON Format](https://datatracker.ietf.org/doc/html/rfc7946) -- the source point file, and its CRS84 lon-lat-altitude coordinate order |
| `Inspection/Inferencing/pipeline.py` | [JSON Lines](https://jsonlines.org/) -- the one-record-per-line format each pass streams its detections to |
| same | [FourCC codes](https://fourcc.org/codecs.php) -- `mp4v`, the MPEG-4 Part 2 code handed to `cv2.VideoWriter` |

### Algorithms

| Used in | Reference |
| --- | --- |
| `geodesy.haversine_m`, `geodesy.bearing_deg` | [Movable Type, Calculate distance, bearing and more between latitude/longitude points](https://www.movable-type.co.uk/scripts/latlong.html) -- the haversine and initial-bearing formulae in the forms coded here. Sinnott, R. W., "Virtues of the Haversine", *Sky and Telescope* 68(2), 1984, p. 159 |
| `geodesy.EARTH_R` | IUGG mean radius R1 = (2a + b) / 3 = 6371008.77 m for the [WGS 84 ellipsoid](https://epsg.io/4326) (a = 6378137 m, 1/f = 298.257223563). The spherical approximation costs up to about 0.5 percent in distance |
| `Inspection/Geolocation_Meta_Data_Extraction/pose.py` | ICAO Annex 2, Rules of the Air, Definitions -- "track" (path over the ground) against "heading" (where the airframe points), the distinction behind the HUD's TRK label |
| `Inspection/Inferencing/detector.py` | Two-stage cascade: propose regions, then run a second model within each. Girshick et al., ["Rich feature hierarchies for accurate object detection and semantic segmentation"](https://arxiv.org/abs/1311.2524), CVPR 2014 |
| `Inspection/Detection_Visualisation/hud.py` | [Leaflet `Icon`](https://leafletjs.com/reference.html#icon) -- the default marker is 25x41 with `iconAnchor` at (12, 41), the bottom-centre tip the HUD reproduces. The marker asset and its #2A81CB blue come from [folium](https://python-visualization.github.io/folium/) |
| same | Supersampled area antialiasing -- the pin silhouette is rasterised at 4x and averaged down with `INTER_AREA`, because `cv2.fillPoly` has no antialiased fill |
| `Inspection/Detection_Visualisation/draw.py` | IEC 60446 / BS 7671 -- the red, yellow, blue convention for the three line conductors, followed by the phase keypoint colours |

### Libraries

| Used in | Reference |
| --- | --- |
| `Server/` | [FastAPI](https://fastapi.tiangolo.com/tutorial/request-files/) -- routing, and the multipart upload handling the inspection endpoint uses |
| `Workflows/`, `Activities/`, `Worker/` | [Temporal Python SDK](https://docs.temporal.io/develop/python/) and [workflow determinism](https://docs.temporal.io/workflows). Activities heartbeat through the `on_progress` callbacks the pipeline passes ([heartbeating](https://docs.temporal.io/develop/python/core-application#activity-heartbeat)) |
| `Database/` | [SQLAlchemy 2.0 ORM](https://docs.sqlalchemy.org/en/20/orm/) and [psycopg 3](https://www.psycopg.org/psycopg3/docs/) |
| `Migration/` | [Alembic autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html) |
| `Inspection/Model/loader.py` | [PyTorch](https://pytorch.org/docs/stable/index.html), and the [MPS backend](https://pytorch.org/docs/stable/notes/mps.html) behind the `cuda -> mps -> cpu` resolution |
| `Inspection/Inferencing/` | Ultralytics [predict mode](https://docs.ultralytics.com/modes/predict/) and the [pose task](https://docs.ultralytics.com/tasks/pose/), whose `keypoints.data` is the (n, k, 3) array of (x, y, score) the detector unpacks |
| `Inspection/Inferencing/pipeline.py`, `Inspection/Detection_Visualisation/` | [OpenCV videoio](https://docs.opencv.org/4.x/dd/de7/group__videoio.html) and [drawing functions](https://docs.opencv.org/4.x/d6/d6e/group__imgproc__draw.html) |
| `Inspection/Inferencing/detector.py` | [NumPy broadcasting](https://numpy.org/doc/stable/user/basics.broadcasting.html) -- how `centers_inside` tests every box against every tower box at once |
