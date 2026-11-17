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
- Google Chrome or Chromium, to print the inspection report. The Docker image has it
  already; you only need it when you start the backend directly.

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
| `S3_PATH` | the S3 folder that holds the models, the knowledge and the report's files, for example `s3://powerlinee/backend/` |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | the keys for that bucket |
| `OPENAI_API_KEY` | your OpenAI key, needed for component and earth-peak detection |
| `COMPONENT_DETECTION_ENABLED` | `true` to detect components on the zoomed images |
| `EARTH_PEAK_DETECTION_ENABLED` | `true` to locate the earth peaks on the image of the tower |
| `CIRCUIT_PHASE_AGENT_ENABLED` | `true` to have the vision model check the circuits and phases on the image of the tower |
| `CHROME_PATH` | only if Chrome or Chromium is not found by itself: the path of its program |

These three send images to OpenAI and are billed. Leave them `false` to run without any
cost.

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

Directly:

```bash
uv run --env-file .env python main.py
```

Or in Docker:

```bash
docker compose -f Deployment/docker-compose.yml up --build
```

Use one or the other, not both: they share port `8000`. In Docker on macOS the models
run on the CPU, which is slow.

The backend is ready when it prints `worker polling`. Every time it starts it downloads
from `S3_PATH` whatever files of the models, the knowledge and the report are not in
`input/` yet. The pictures among them (the reference galleries and the report's logos)
are kept in S3 only, not in the repository, so this is how they arrive.

- API: http://localhost:8000
- API pages to try the endpoints: http://localhost:8000/docs
- Temporal UI, to watch a run: http://localhost:8080

### Using a GPU in Docker (NVIDIA, Linux)

To let the container use the NVIDIA GPU, remove the `#` in front of the
`deploy:` block at the bottom of `Deployment/docker-compose.yml`.

If the backend then stops with

```text
could not select device driver "nvidia" with capabilities: [[gpu]]
```

Docker has not been set up to pass the GPU to containers. Do this once, on Ubuntu or
Debian:

```bash
# 1. The GPU driver must already work: this prints a table naming the GPU
nvidia-smi

# 2. Add NVIDIA's package repository
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg \
  && curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list | \
    sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | \
    sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list

# 3. Install the NVIDIA Container Toolkit
sudo apt-get update
sudo apt-get install -y nvidia-container-toolkit

# 4. Connect it to Docker and restart Docker
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

# 5. Confirm a container can see the GPU: this prints the same table as step 1
sudo docker run --rm --runtime=nvidia --gpus all ubuntu nvidia-smi

# 6. Start the backend again (no --build needed if the image is already built)
sudo docker compose -f Deployment/docker-compose.yml up
```

Step 4 restarts Docker, which stops the other containers for a moment. Check with
`sudo docker ps` that Temporal and PostgreSQL are running again before step 6.

When the backend starts, its log has a line `inference device:`. It should say `cuda`.

On another Linux distribution, steps 2 and 3 differ; see NVIDIA's guide:
https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html

Without an NVIDIA GPU, leave the `deploy:` block commented out. The backend
then runs on the CPU.

## 6. Run an inspection

Send the S3 path of the tower's dataset:

```bash
curl -X POST localhost:8000/inspections -H 'content-type: application/json' \
  -d '{"source_path": "s3://powerlinee/RawDataset/Kamalanga/400KV_Tower_2_Site_B"}'
```

The answer gives the inspection ID, for example `TOWER_2-400KV-SITE_B-KAMALANGA`. It is
built from the tower folder's name and the region, which is the folder above it.

You can also say which stretch of line the tower stands on, with `from_to`. It is
optional and taken as you write it:

```bash
curl -X POST localhost:8000/inspections -H 'content-type: application/json' \
  -d '{"source_path": "s3://powerlinee/RawDataset/Kamalanga/400KV_Tower_2_Site_B",
       "from_to": "Substation A - Substation B"}'
```

It is stored with the inspection, written to `Inspections.json` as `tower.from_to` (null
when you gave none) and shown in the report.

The dataset folder must look like this:

```text
400KV_Tower_2_Site_B/
├── Video/RGB/          the video of the tower
├── Tower_image/RGB/    one image of the whole tower
└── image/RGB/          the zoomed images
```

`Thermal` folders next to each `RGB` folder are allowed and are not processed.

A folder on the server works too. It must also sit inside the folder of its region:

```bash
curl -X POST localhost:8000/inspections -H 'content-type: application/json' \
  -d '{"source_path": "Data/Kamalanga/400KV_Tower_2_Site_B"}'
```

## 7. Follow the run and read the results

```bash
curl localhost:8000/inspections                                   # all inspections
curl localhost:8000/inspections/TOWER_2-400KV-SITE_B-KAMALANGA   # one, with its files
```

The `status` goes from `pending` to `running` to `completed`. If it ends as `failed`,
`error` says why.

When it is completed, there are two results: `Inspections.json`, and the inspection
report for the client, a PDF named `<tower folder>_inspection_report.pdf`. Both are in
two places:

| Where | Path |
| --- | --- |
| On the server | `output/<inspection ID>/` |
| In S3, next to the dataset | `<dataset S3 path>/output/` |

The inspection also gives both paths, as `result_path` and `report_path`.

The working files of every run, video and image, are uploaded as well, to
`<dataset S3 path>/run/`: one folder per file that was run, with its detections,
telemetry and, for a video, the annotated video.

The report covers the circuit phases and the earth peaks. To change how a defect is
rated, or the logos in the page headers, edit the files in `input/report/`:

| File | What it holds |
| --- | --- |
| `defect_severity.json` | every defect with its severity: Critical, Major or Minor |
| `defect_classes.yaml` | which detected class stands for which defect of that table |
| `logos/` | the logos, as PNG files, shown left to right in name order |

`Inspections.json` gives the S3 path of the tower's folder as `tower.s3_path`, for example
`s3://powerlinee/RawDataset/Kamalanga/400KV_Tower_2_Site_B`. Every image is named by its
own S3 path, for example
`s3://powerlinee/RawDataset/Kamalanga/400KV_Tower_2_Site_B/image/RGB/DJI_..._Z.JPG`. For
a dataset that came from a folder on the server, `s3_path` is null and an image is named
by its file name only.

Results of a single file are read by its `id`, which the inspection lists:

| Endpoint | Gives |
| --- | --- |
| `GET /media/{id}` | the file and how its run ended |
| `GET /media/{id}/frames` | tower, circuit and phase detections |
| `GET /media/{id}/circuit-phases` | circuits and phase points as the vision model gave them, with the model's own, for the image of the tower |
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
input/      models, knowledge, the report's files and the downloaded datasets
output/     the final Inspections.json of each inspection
runs/       working files of each run, including the annotated video
```
