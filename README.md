# PL Inspection

Backend for drone inspection of power line towers. You give it the dataset of one tower
(a video, an image of the tower and the zoomed images); it detects the tower, circuits,
phases, earth peaks and components, assigns every zoomed image to its place on the
tower, and writes one result file, `Inspections.json`.

## 1. Before you start

You need:

- Docker, with **Temporal** and **PostgreSQL** running:
  - Temporal on port `7233` (its UI on `8080`), on the Docker network `temporal-network`
  - PostgreSQL on port `5433`, with a database called `INSPECTION_DB`
- [uv](https://docs.astral.sh/uv/) and Python 3.12

Start Temporal and PostgreSQL with `docker compose up -d` in each of their folders.

## 2. Set up

```bash
uv sync
cp .env.example .env
```

Then fill in `.env`:

| Setting | What to put |
| --- | --- |
| `POSTGRES_*`, `TEMPORAL_*` | leave as they are, unless your ports or credentials differ |
| `S3_PATH` | the S3 folder that holds the models and knowledge, for example `s3://powerlinee/backend/` |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | the keys for that bucket |
| `OPENAI_API_KEY` | your OpenAI key, needed for component and earth-peak detection |
| `COMPONENT_DETECTION_ENABLED` | `true` to detect components on the zoomed images |
| `EARTH_PEAK_DETECTION_ENABLED` | `true` to locate the earth peaks on the image of the tower |

Component and earth-peak detection send images to OpenAI and are billed. Leave both
`false` to run without any cost.

## 3. Database migrations

The tables are not created automatically. Run this once on a new database, and again
every time you pull new code:

```bash
uv run alembic upgrade head
```

Other commands you may need:

| Command | What it does |
| --- | --- |
| `uv run alembic current` | shows which version the database is at |
| `uv run alembic history` | lists all migrations |
| `uv run alembic downgrade -1` | undoes the last migration |

If you change a file in `Database/Models/`, create a migration for it and apply it:

```bash
uv run alembic revision --autogenerate -m "what changed"
uv run alembic upgrade head
uv run alembic check          # confirms models and database agree
```

## 4. Check that everything is ready

```bash
uv run --env-file .env python -m Docker_Sanity.check_environment
```

All checks must pass before you start the backend. If the database check says tables
are missing, run the migrations from step 3.

## 5. Start the backend

On your machine:

```bash
uv run --env-file .env python main.py
```

Or in Docker:

```bash
docker compose -f Deployment/docker-compose.yml up --build
```

Use one or the other, not both: they share port `8000`. In Docker on macOS the models
run on the CPU, which is slow.

The backend is ready when it prints `worker polling`. On the first start it downloads the
models and knowledge from `S3_PATH` into `input/` if they are not there yet.

- API: http://localhost:8000
- API pages to try the endpoints: http://localhost:8000/docs
- Temporal UI, to watch a run: http://localhost:8080

## 6. Run an inspection

Send the S3 path of the tower's dataset:

```bash
curl -X POST localhost:8000/inspections -H 'content-type: application/json' \
  -d '{"source_path": "s3://powerlinee/RawDataset/Kamalanga/400KV_Tower_2_Site_B"}'
```

The answer gives the inspection ID, for example `TOWER_2-400KV-SITE_B-KAMALANGA`. It is
built from the tower folder's name and the region, which is the folder above it.

The dataset folder must look like this:

```text
400KV_Tower_2_Site_B/
├── Video/RGB/          the video of the tower
├── Tower_image/RGB/    one image of the whole tower
└── image/RGB/          the zoomed images
```

`Thermal` folders next to each `RGB` folder are allowed and are not processed.

A folder on the server works too, with the region given:

```bash
curl -X POST localhost:8000/inspections -H 'content-type: application/json' \
  -d '{"source_path": "Data/400KV_Tower_2_Site_B", "region": "Kamalanga"}'
```

## 7. Follow the run and read the results

```bash
curl localhost:8000/inspections                                   # all inspections
curl localhost:8000/inspections/TOWER_2-400KV-SITE_B-KAMALANGA   # one, with its files
```

The `status` goes from `pending` to `running` to `completed`. If it ends as `failed`,
`error` says why.

When it is completed, the result is in two places:

| Where | Path |
| --- | --- |
| On the server | `output/<inspection ID>/Inspections.json` |
| In S3, next to the dataset | `<dataset S3 path>/output/Inspections.json` |

Results of a single file are read by its `id`, which the inspection lists:

| Endpoint | Gives |
| --- | --- |
| `GET /media/{id}` | the file and how its run ended |
| `GET /media/{id}/frames` | tower, circuit and phase detections |
| `GET /media/{id}/earth-peaks` | earth peaks, for the image of the tower |
| `GET /media/{id}/components` | components, for a zoomed image |
| `GET /media/{id}/image-telemetry` | telemetry of an image |
| `GET /media/{id}/video-telemetry` | telemetry of a video, frame by frame |
| `GET /media/{id}/video-telemetry/summary` | summary of the video's flight |

Two notebooks show the same without typing commands:

- `api_examples.ipynb` calls every endpoint, one step per cell.
- `inspection_results.ipynb` draws the results from `Inspections.json`, circuit by
  circuit and phase by phase.

## 8. Running the same tower again

- An inspection that is `completed` or still running is not started again; the request
  answers `409`.
- An inspection that `failed` can be sent again with the same request. Only the files
  that did not finish are run again.

## 9. Tests

```bash
uv run pytest
```

## Where things are

```text
input/      models, knowledge and the downloaded datasets
output/     the final Inspections.json of each inspection
runs/       working files of each run, including the annotated video
```
