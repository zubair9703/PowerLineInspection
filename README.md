# PL Inspection

Local ML inference for drone power line inspection: two-stage tower and circuit/phase
detection over a drone image or video, with a georeferenced HUD on video, orchestrated by
Temporal and recorded in PostgreSQL.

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
uv run alembic upgrade head   # creates the tables
uv run python -m Docker_Sanity.check_environment
```

The sanity check must be green before starting the worker; it verifies Temporal,
PostgreSQL and its schema, both model files, the resolved inference device, and that an
mp4v writer can actually be opened.

Everything the system reads is under `input/`, and what it delivers under `output/`:

```text
input/
├── Models/                  the model weights: Tower/, CircuitsPhases/, Component/
├── knowledge/
│   ├── components/          what the component detection hands to the vision model
│   └── earth_peak/          what the earth-peak detection hands to the vision model
└── <inspection id>/         the local copy of each inspection dataset
output/
└── <inspection id>/
    └── Inspections.json     the final document of the inspection
runs/                        what the runs write on the way: per-model detections,
                             telemetry caches, the annotated video, the assignment audit
```

The folders are set by `INPUT_DIR`, `OUTPUT_DIR` and `RUNS_DIR`, and the model files and
the knowledge folder by `TOWER_MODEL_PATH`, `PHASE_MODEL_PATH`, `COMPONENT_MODEL_PATH` and
`COMPONENT_KNOWLEDGE_DIR`.

`input/Models/` and `input/knowledge/` do not have to be put there by hand. When the
worker starts and one of them is missing or empty, it is downloaded from S3, from the
same place under `S3_PATH`:

```text
S3_PATH=s3://bucket/folder        s3://bucket/folder/Models/...     -> input/Models/...
AWS_ACCESS_KEY_ID=...             s3://bucket/folder/knowledge/...  -> input/knowledge/...
AWS_SECRET_ACCESS_KEY=...
```

A folder that is already on disk is used as it is and S3 is not contacted. The access key
needs permission to list the path and to read its objects (`s3:ListBucket` and
`s3:GetObject`). The three values are read from the environment; the application does
not load `.env` by itself.

## Running

One process runs both the API and the Temporal worker:

```bash
uv run python main.py             # API on http://localhost:8000, worker on the task queue
```

The container below publishes the same port, so stop it (`docker compose -f
Deployment/docker-compose.yml down`) before running on the host. If the port is taken,
startup stops immediately with `the API could not start on 0.0.0.0:8000`.

Start an inspection by naming its dataset, and read the results back:

```bash
curl -X POST localhost:8000/inspections -H 'content-type: application/json' \
  -d '{"source_path": "s3://powerlinee/RawDataset/Kamalanga/400KV_Tower_2_Site_B"}'

curl localhost:8000/inspections/TOWER_2-400KV-SITE_B-KAMALANGA   # the inspection and its media
curl localhost:8000/media/110                                     # one media file's run
curl 'localhost:8000/media/110/frames?limit=5'
```

Progress is visible in the Temporal UI at http://localhost:8080. What the folder must
look like, and what happens to it, is described under Input contract.

Artifacts of a media file's run land in `runs/<media id>_<file>/`: each model's own
detections (`towers.jsonl`, `phases.jsonl`) and the merged per-frame detections
(`detections.jsonl`). A video run also writes the annotated MP4, the per-frame telemetry
(`telemetry.jsonl`) and its description (`telemetry.json`). PostgreSQL stores the
inspection, a row per media file with its run, one row per frame with its detections and
circuit assignments, and the telemetry in tables of its own (see Telemetry storage); the
paths point at these files.

## Input contract

An inspection is one dataset: the folder of media recorded at one tower. The API takes
the folder's path, not the files:

```text
s3://<bucket>/.../<region>/<dataset>        s3://powerlinee/RawDataset/Kamalanga/400KV_Tower_2_Site_B
```

| Field | Meaning |
| --- | --- |
| `source_path` | required. The dataset's S3 path, or a folder on the server; a relative folder is taken from the project root |
| `region` | the region the tower is in, the last part of the inspection ID. Read from an S3 path, where it is the folder above the dataset, unless given here. Required for a folder on the server |
| `max_frames` | optional, videos only. The whole clip by default |

An S3 dataset is read with `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` from the
environment; the key needs to list the path and read its objects.

### Inspection ID

Every inspection has one normalized, human-readable ID:

```text
{TOWER_IDENTIFIER}-{VOLTAGE_CAPACITY}-{SITE_NAME}-{REGION}        TOWER_2-400KV-SITE_B-KAMALANGA
```

Tower, voltage and site are read from the folder's name, `<voltage>_Tower_<identifier>_Site_<name>`
(`400KV_Tower_2_Site_B`), and the region from the S3 path or the request. Each part is trimmed and put in
upper case, anything in it other than letters and digits becomes an underscore, the
voltage is written as a number followed by `KV`, and the parts are joined with hyphens.
Nothing is abbreviated or made up: a folder name without all three parts, a voltage
without its unit or an empty region is rejected with `422`, naming what is missing.

The ID is the inspection's primary identifier everywhere, under the one name
`inspection_id`: the primary key of the `inspections` table, a column of every other
table, the key in the API (`/inspections/{inspection_id}`), the folder under `input/` and
the Temporal workflow id (`inspection-<ID>`).

| Table | Key | `inspection_id` |
| --- | --- | --- |
| `inspections` | `inspection_id` | the primary key |
| `inspection_media` | `id`, one per media file | the inspection the file belongs to |
| `frame_detections`, `component_detections`, `image_telemetry`, `video_telemetry`, `video_telemetry_summary` | `id`, with `media_id` naming the media file | the inspection the row belongs to |

One inspection holds several media files and each file many result rows, so the tables
below `inspections` need a key of their own to tell their rows apart: `media_id` is the
media file's number. Rows of runs made before inspections had an ID (single uploaded
files) have no `inspection_id`.

An ID that is already in use is not overwritten: posting it again answers `409`. The one
exception is an inspection that failed, which is reopened, so a dataset can be corrected
and sent again. The media that had already completed are then not run a second time.

### Folder hierarchy

```text
400KV_Tower_2_Site_B/
├── Video/
│   ├── RGB/        videos              -> tower and phase detection
│   └── Thermal/    kept, not inferred
├── Tower_image/
│   ├── RGB/        images of the tower -> tower and phase detection
│   └── Thermal/    kept, not inferred
└── image/
    ├── RGB/        zoomed images       -> component detection
    └── Thermal/    kept, not inferred
```

The names are the contract. A directory it does not name (`Images` for `image`, say) fails
the inspection; it is never taken for the one that was meant. Each `RGB` directory must
hold at least one supported file: `.mp4`, `.mov`, `.mkv`, `.avi`, `.m4v` under `Video`,
and `.jpg`, `.jpeg`, `.png` under `Tower_image` and `image`. A `Thermal` directory may be
empty or absent. Other files, such as a telemetry file, travel with the dataset and are
left alone, and hidden files such as `.DS_Store` are ignored.

The error names the directory, and is stored on the inspection (`status` `failed`,
`error`), since the check runs in the workflow and not in the request.

### Local input storage

The dataset is downloaded from S3, or copied from its folder, to `INPUT_DIR/<ID>/`
(`input/` by default) with its hierarchy as it is, and everything runs on that copy. The
hierarchy is checked at the source first, for an S3 dataset from the bucket's listing, so
nothing is fetched from a dataset that breaks the contract.

The copy is made beside the target and renamed into place once `.ingestion_complete.json`,
which records the source it came from, has been written into it. A folder under `input/`
is therefore always a complete copy, and an interrupted copy is simply started again.
Before copying, an existing folder is checked: if it came from the same source and still
holds the same files with the same sizes it is reused; if it came from the same source
but no longer matches it, it is copied again; if it came from another source, or has no
marker, the inspection fails rather than overwrite it.

### Output upload

When every step of the inspection has succeeded and `Inspections.json` is written, the
workflow uploads the inspection's output folder back into the dataset's own folder in
S3, as `output/`:

```text
output/<inspection id>/Inspections.json
    -> s3://powerlinee/RawDataset/Kamalanga/400KV_Tower_2_Site_B/output/Inspections.json
```

It is the `upload_output` activity, the last step before the inspection is closed. A new
upload replaces the earlier one. Nothing is uploaded for an inspection that had a
failure, since its document would be a partial one, nor for a dataset that came from a
folder on the server. A refused upload fails the inspection with the reason; the access
key needs `s3:PutObject` on the dataset's path.

The `output/` folder in S3 belongs to the backend: it is not treated as part of the
dataset, so it is neither checked against the folder hierarchy nor downloaded when the
dataset is ingested again.

### Routing

Each media file gets a row in `inspection_media`, tied to its inspection by
`inspection_id` and placed by `category` (`Video`, `Tower_image`, `image`) and `spectrum` (`RGB`, `Thermal`),
with `media_path` pointing at the local copy. Its results hang on that row, so every
detection keeps the reference to the file it came from.

| Media | Goes to | Stored status |
| --- | --- | --- |
| `Video/RGB`, `Tower_image/RGB` | tower and phase detection (`InspectionWorkflow`) | `completed` or `failed` |
| `image/RGB` | component detection (`ComponentDetectionWorkflow`), while it is switched on | `completed` or `failed`; `not_processed` while it is switched off |
| `Video/Thermal`, `Tower_image/Thermal`, `image/Thermal` | no model | `not_processed` |

The files run one after another. One file failing does not stop the others; the
inspection then ends `failed`, and its `error` names each file that failed and why.

The two kinds of tower and phase run differ as follows:

| | Video | Image |
| --- | --- | --- |
| Tower and circuit/phase detection | every frame, tracked | one frame (index 0), not tracked |
| Telemetry | read from the clip's `djmd` track, or from the telemetry file beside it when the clip has no track; a clip with neither fails | read from the image's own DJI metadata (XMP and EXIF), or from the telemetry file beside it when the image has none |
| Circuit orientation | assigned from the telemetry | assigned from the telemetry; an image with neither metadata nor a telemetry file gets `UNKNOWN` |
| Annotated output (`output_path`) | annotated MP4, by `annotate_video` | none: only a video is annotated, so `output_path` is null |
| Stored rows | one per frame | one |

Telemetry is read from the media itself first: a recording's `djmd` track, a camera
still's XMP and EXIF. Media that carries none, such as a clip cut from a recording or a
frame saved from one, can have its telemetry beside it as `<file name>.telemetry.json`
(`clip.MP4` and `clip.telemetry.json`). The file is read only when the media has no
telemetry of its own, and it applies to videos, images of the tower and zoomed images
alike. What the file may hold is described under Telemetry.

## Telemetry

`extract_telemetry` works on both kinds of media and writes records in one schema. For a
video it reads the clip's DJI `djmd` track, which holds one sample per video frame, and
writes one record per frame. For an image it reads the `drone-dji` XMP attributes and the
EXIF tags the camera embedded, and writes one record, for frame 0. A record has these
blocks:

| Block | Fields |
| --- | --- |
| `camera` | make, model, serial number, firmware, width, height, focal length (mm), exposure time (s), ISO, f-number, digital zoom |
| `gps` | latitude, longitude (deg), absolute altitude (m) |
| `flight` | heading, pitch, roll (deg), absolute and relative altitude (m), ground speed, vertical speed, north and east velocity (m/s) |
| `gimbal` | yaw, pitch, roll (deg) |
| `rangefinder` | video: `returns`, up to four laser ranges (m). Image: `distance` to the aimed target (m), whether it is `valid`, and the target's latitude, longitude and altitude |

Heading and gimbal yaw run clockwise from north in [0, 360). A value the media does not
carry is `null`, never zero. The two sources differ in what they carry:

- **Video:** `flight.altitude` and `rangefinder.distance` are always `null`, because the
  track has no separate flight altitude and does not say which laser return is the aimed
  target.
- **Image:** the speeds are `null`. The XMP speed attributes (`FlightXSpeed` and so on)
  are not interpreted because their axes are not established; they and the GPS status and
  RTK attributes are kept unchanged under `raw_xmp` in the record.

- **Telemetry file:** what the file holds, see below.

Each record also carries its frame index, a `validation_status` (`valid`, `partial` or
`invalid`) and the `issues` behind it. A video record has its time from the start of the
clip and the sample it was read from; an image record has `captured_at`, the capture time
as the camera wrote it. `telemetry.json` lists the source field and the original and
normalized unit of every value.

The HUD compass uses the gimbal yaw, the direction the camera looks. This is not the direction of travel: the aircraft often flies sideways while the
gimbal stays on a tower.

DJI publishes no schema for the `djmd` payload. The field numbers were identified on
ZH20T firmware 07.00.01.05 and cross-checked against the EXIF and XMP of stills from the
same camera and against the motion of the GPS track; `djmd.py` lists the evidence for
each. A clip from another firmware whose positions do not decode fails the run instead of
reporting wrong values.

### Telemetry file

Media without telemetry of its own takes it from the JSON file beside it,
`<file name>.telemetry.json`. The media's own telemetry always comes first; the file is
not read when the media has any. `telemetry.json` in the run folder names the file that
was used under `telemetry_file`. Two layouts are read:

| Layout | Holds | Used for |
| --- | --- | --- |
| Per-frame list | `fps`, `width`, `height`, `start_s` and `frames`, each with `frame_number`, `source_time_s`, `captured_at`, `location` (`latitude`, `longitude`, `absolute_altitude_m`, `relative_altitude_m`), `flight.yaw_deg`, `gimbal` (`yaw_deg`, `pitch_deg`, `roll_deg`) and `range_finder_m` | a clip cut from a recording; this is what the cutting tool writes |
| Per-frame list with finished records | the same list, each frame also carrying a record in the schema above under a `"telemetry"` key | a clip whose telemetry was extracted from the original recording |
| One finished record | a record in the schema above, on its own or under a `"telemetry"` key | an image saved from a video frame; typically that frame's record |

A finished record is used as it is: for an image as the record of frame 0, for a clip as
the record of the frame that carries it. When every frame of a list carries one, the
records are used and the frame's other values are not read. A per-frame list without
them goes through the same unit handling and checks as the other sources, and each
frame's record is `partial` with the values the file does not hold named in its `issues`.

The file's `width` and `height` (the `camera` block's, for a finished record) must match
the media, or that media's run fails: the circuit directions are worked out from pixel
positions measured against them. The other `camera` values of a finished record matter
little; halving the focal length moves a circuit's bearing by under half a degree.

Two things follow from what a per-frame list without finished records holds:

- Its `flight.pitch_deg` and `flight.roll_deg` are not read. The cutting tool takes them
  from the `djmd` fields that hold the north and east velocity, and on the sample clip
  they follow the velocity worked out from the positions (correlation 0.9995), not the
  aircraft's attitude. `flight.pitch` and `flight.roll` are therefore `null`.
- It has no gimbal pitch and no focal length, which the circuit orientation needs to
  project a pixel onto the ground. A clip run from such a file records the camera's
  position and heading for every frame, and its circuits get `UNKNOWN`.

The sample clip's file has been filled from the original recording
(`DJI_20260328161505_0088_Z.MP4`, frames 3579 to 5652), so each of its frames carries its
finished record and the clip gets full telemetry and circuit directions.

### Telemetry storage

Telemetry is kept apart from the detections, in a table per kind of media. Both hold the
values a frame or image is usually looked up by as columns, with the full record beside
them in `record`.

`video_telemetry` has one row per frame of a video run:

| Column | Holds |
| --- | --- |
| `frame_index`, `timestamp_s` | the frame, and its time from the start of the clip in seconds |
| `latitude`, `longitude`, `altitude`, `relative_altitude` | where the camera was; absolute altitude and height above takeoff, in metres |
| `flight_heading`, `flight_pitch`, `flight_roll` | the aircraft's angles, in degrees |
| `gimbal_yaw`, `gimbal_pitch`, `gimbal_roll` | the direction the camera looks, in degrees |
| `ground_speed`, `vertical_speed` | in m/s |
| `focal_length` | in millimetres |
| `validation_status` | `valid`, `partial` or `invalid` |
| `record` | the full normalized telemetry record |

Runs stored before telemetry records were kept have only a position and a speed per frame;
their rows have no `record` and no `validation_status`.

`image_telemetry` has one row per image run whose image has telemetry. For a zoomed image
its record is the one the component workflow extracted from the image; for an image of the
tower it is the frame's record, which is also where the telemetry file beside the image
ends up.

| Column | Holds |
| --- | --- |
| `captured_at` | when the camera took the image, in UTC; null for a record taken from a video frame |
| `latitude`, `longitude`, `altitude`, `relative_altitude` | where the camera was; absolute altitude and height above takeoff, in metres |
| `flight_heading`, `flight_pitch`, `flight_roll` | the aircraft's angles, in degrees |
| `gimbal_yaw`, `gimbal_pitch`, `gimbal_roll` | the direction the camera looks, in degrees |
| `rangefinder_distance`, `rangefinder_valid` | the laser range to the aimed target, in metres, and whether the reading was valid |
| `target_latitude`, `target_longitude`, `target_altitude` | the position of that target |
| `focal_length` | in millimetres |
| `validation_status` | `valid`, `partial` or `invalid` |
| `record` | the full normalized telemetry record |

```bash
curl 'localhost:8000/media/110/video-telemetry?limit=5'   # a page of a video's frames
curl localhost:8000/media/111/image-telemetry             # the one row of an image
```

`video_telemetry_summary` has one row per video run, summarising its flight track: how
many telemetry samples the clip carries and how many hold a usable position
(`telemetry_frames`, `telemetry_fixes`), where the track starts and ends (`first_lat`,
`first_lon`, `first_alt` and the `last_` equivalents), its length (`track_length_m`), and
the number of distinct positions with the rate that implies (`distinct_positions`,
`telemetry_hz`). An image run has no track and no row.

```bash
curl localhost:8000/media/110/video-telemetry/summary
```

The frame rows (`GET /media/{media_id}/frames`) hold detections only, and the media row
(`GET /media/{media_id}`) holds the run itself: what was inspected, its status, the
media's properties and the detection totals. Every one of these responses carries the
`inspection_id` as well as the `media_id`.

## Circuit orientation

`merge_detections` gives every detected circuit the compass sector of its tower it sits in
(`N`, `NE`, `E`, `SE`, `S`, `SW`, `W`, `NW`), measured from the tower's centre. The sector
is drawn in the circuit's label and stored per frame in `circuit_assignments`, one entry
per circuit box in the same order:

| Field | Meaning |
| --- | --- |
| `quadrant` | the sector, or `null` when none could be assigned |
| `bearing_deg` | bearing from the tower centre to the circuit, clockwise from north |
| `status` | `ASSIGNED`, `UNKNOWN` (not enough information) or `AMBIGUOUS` (the information disagrees) |
| `reason` | why the status is what it is |
| `evidence` | circuits used, the separation ratio and the spread between phase levels |
| `latitude`, `longitude`, `confidence` | always `null`: no absolute position or confidence is computed |

How it is worked out, per frame and per tower:

1. A circuit's three phase keypoints are ordered top to bottom. Only the level is used;
   the R/Y/B identity plays no part.
2. Each keypoint is projected along its camera ray onto a horizontal plane, using the
   gimbal yaw, pitch and roll and the focal length from the frame's telemetry. The same
   level of two circuits hangs at the same height, so the direction between their
   projections is their true horizontal direction. No altitude or range is needed.
3. The tower centre is the midpoint of the two circuits farthest apart, and each
   circuit's bearing is measured from it.

A circuit gets no sector when it is the only one detected on its tower, when every
circuit detected is on the same side of the tower, when the camera looks flatter than
`min_depression_deg`, or when its three levels disagree by more than
`max_bearing_spread_deg`. A tension tower carries each circuit on both of its faces and
the model detects each face separately; two faces of one side are told from two sides by
comparing their separation with the vertical phase spacing
(`min_circuit_separation_ratio`).

The steps above work on one frame. Each circuit is also tracked across frames (see
Tracking), and a track with at least `min_track_frames` assigned frames whose bearings
agree to `min_track_agreement` takes one bearing for all of its frames: the circular mean
of those frames. This keeps the sector from flipping when the bearing sits near a sector
boundary, and gives a sector to the frames that had none of their own. The `reason` then
names the track, and `evidence.frame` keeps what the frame measured by itself. Each entry
also carries `circuit_id` and `tower_id`, the track ids of the circuit and its tower.

Things to know when reading the result:

- The two faces of one side sit at slightly different bearings, so they can carry
  neighbouring sectors (for example `E` and `SE`).
- A circuit that is lost and found again gets a new track id, so one physical circuit
  can appear under several ids. Each is given its sector independently.
- A track too short to be consolidated keeps its per-frame sectors.
- The camera model is not calibrated: the principal point is taken as the image centre
  and `sensor_width_mm` is nominal. The bearing changes by under 1 degree when the focal
  length is varied by 40 percent, because both circuits shift together.

## Component detection

The zoomed images of a dataset (`image/RGB`) go to component detection, which finds the
components on the structure (insulators, vibration dampers, corona rings, jumper cables
and so on). It is off by default, because its vision model is hosted by OpenAI: every
zoomed image is then sent there and billed. While it is off, the zoomed images are
recorded with the inspection as `not_processed`. Switch it on with:

```bash
COMPONENT_DETECTION_ENABLED=true
OPENAI_API_KEY=...            # in the environment, never in a committed file
```

It runs as a child workflow of the dataset workflow, `ComponentDetectionWorkflow`, once per
zoomed image. Videos and images of the tower never go to it, and a zoomed image does not
go through tower and phase detection. The dataset supplies nothing but the image; the classes
(ontology), the reference galleries and the detector weights are the backend's own, under
`input/Models/Component/` and `input/knowledge/components/`.

There are two modes, chosen by `component_detector` in `Inspection/config.py`:

| Mode | What runs |
| --- | --- |
| `ML_AI` (default) | The ML detector proposes boxes. The OpenAI vision model checks each one against the image, corrects classes and extents, drops unsupported boxes and adds what was missed |
| `AI_ONLY` | The ML detector is skipped and the vision model finds every component itself |

The vision model runs in both modes and its list is the final one. It sees a shrunk
overview of the image, may ask for a limited number of close-ups, and finishes by
submitting the complete list of boxes, which plain code then checks against the ontology
and the image. A detector that fails leaves the image to the vision model, and the mode
reported is the one actually used.

The result is written to `components.json` in the run folder:

```json
{
  "image_id": "IMG_001",
  "inference_mode": "ML_AI",
  "ml_output": {"detections": [
    {"class_id": 6, "class_name": "Insulator - Perfect", "bbox": [1181, 920, 1411, 2686], "confidence": 0.91}]},
  "openai_output": {
    "message": "Detected and verified the visible components.",
    "detections": [
      {"class_id": 6, "class_name": "Insulator - Perfect", "bbox": [1181, 911, 1417, 2695]}]},
  "openai_usage": {"model": "gpt-6.1-sol", "input_tokens": 48211, "cached_input_tokens": 20114,
                   "output_tokens": 3920, "calls": [...]}
}
```

- `openai_output.detections` is the final list. `ml_output` is the detector's own result,
  kept unchanged for comparison, and is `null` in `AI_ONLY` mode.
- `bbox` is `[x_min, y_min, x_max, y_max]` in pixels of the original image.
- Only the detector gives a `confidence`; the vision model has none to give.
- An empty final list means the image was inspected and nothing was found. A run that
  could not be completed fails instead.
In PostgreSQL the result goes into a table of its own, `component_detections`, apart from
the per-frame tower and circuit rows. It holds one row per inspected image. The vision
model's columns are named after OpenAI, the family Sol belongs to, and `openai_model`
records which of its models ran:

| Column | Holds |
| --- | --- |
| `inference_mode` | `ML_AI` or `AI_ONLY` |
| `ml_detections` | the ML detector's boxes; NULL in `AI_ONLY` mode |
| `openai_detections`, `component_count` | the final boxes from the OpenAI vision model, and how many |
| `openai_message` | the vision model's message |
| `openai_model` | the OpenAI model that ran, for example `gpt-6.1-sol` |
| `openai_input_tokens`, `openai_cached_input_tokens`, `openai_output_tokens` | the tokens it consumed; the cached tokens are the part of the input billed at OpenAI's cached rate |

Read it back with:

```bash
curl localhost:8000/media/112/components
```

The image's telemetry is in `image_telemetry` (see Telemetry storage), tied to the same
inspection. The component workflow extracts it with an activity of its
own, `extract_image_telemetry`, before the billed detection runs. It uses the same
extraction as described under Telemetry and writes the record to
`component_telemetry.json` in the run folder. The detection itself does not use the
telemetry. An image that carries none takes the telemetry file beside it, and an image
with neither has no row there.

- `openai_usage` is the tokens the vision model consumed for this image, summed over all
  of its calls as OpenAI reported them, with the model they were spent on and the same
  figures for each call under `calls`. `cached_input_tokens` is the part of
  `input_tokens` billed at the cached rate: a run is one conversation, and each call after
  the first reads the earlier messages again from OpenAI's cache. To estimate what the
  image cost, price the cached input at the model's cached rate, the rest of the input at
  its input rate, and the output at its output rate. A run that fails stores no result, so
  its tokens are not recorded.

`uv run pytest` runs the pipeline against a scripted stand-in for the vision model, so the
tests send nothing to OpenAI.

## Earth-peak detection

The earth peaks of the tower are located on the image of the tower (`Tower_image/RGB`),
after the tower and its phases have been detected on it. No trained detector finds them,
so the OpenAI vision model is asked: one call per image, which is billed. It is off by
default; switch it on with:

```bash
EARTH_PEAK_DETECTION_ENABLED=true
OPENAI_API_KEY=...            # in the environment, never in a committed file
```

It runs as a child workflow of the tower image's run, `EarthPeakDetectionWorkflow`, in
three steps:

1. **Locate.** The model is sent the image, the tower box the tower model drew, and the
   earth-peak knowledge pack in `input/knowledge/earth_peak/`: the class definition and a
   gallery of whole-tower photos with the peaks marked. It answers with one point per
   peak, written to `earth_peaks.json` in the run folder. No point is a valid answer.
2. **Give each peak its side.** A tower's single apex has no side and is `EarthPeak`.
   With two or more, a peak left of their middle is on the side the picture's left
   points to (camera yaw - 90) and one right of it on the other (yaw + 90), and it is
   named by that compass side: `EarthPeak_SW`, `EarthPeak_NE`. This is the same rule the
   circuits are named by.
3. **Store.** One row in `earth_peak_detections` per image:

| Column | Holds |
| --- | --- |
| `earth_peaks`, `earth_peak_count` | the peaks from the picture's left to its right, each with `earth_peak_id`, `x`, `y`, `picture_side`, `direction` and `bearing_deg`, and how many |
| `camera_yaw_deg` | the gimbal yaw the sides were worked out from |
| `openai_message` | the vision model's findings |
| `openai_model`, `openai_input_tokens`, `openai_cached_input_tokens`, `openai_output_tokens` | the model that ran and the tokens it consumed |
| `workflow_id`, `run_id` | the child workflow that produced the row |

Read it back with:

```bash
curl localhost:8000/media/122/earth-peaks
```

The image assignment then uses these peaks: they are the `earth_peaks` of
`Inspections.json`, each with its keypoint, and an image of an earth peak goes to the
tower's single peak or to the one on the side it looks at.

The vision model gives no confidence, so a keypoint's `confidence` is null. A failed
detection fails the tower image's run; sending the inspection again repeats only that
image.

## Image assignment and Inspections.json

Once the models have run, every zoomed image is assigned to the part of the tower it
shows, and the final document of the inspection is written. No model runs in this step:
it reads what the models stored. It is the last step of `InspectionDatasetWorkflow`, the
`assign_images` activity, and writes two files:

| File | Holds |
| --- | --- |
| `output/<inspection id>/Inspections.json` | the final document; its path is the inspection's `result_path` |
| `runs/<inspection id>/assignment_audit.json` | the evidence every image was placed on, the tower location, the phase levels and the thresholds used |

Every image goes to exactly one place:

| Place | When |
| --- | --- |
| A phase (R, Y or B) of a circuit | the camera is aimed at the tower, at a height between the phase levels; the nearest level is its phase |
| An earth peak | aimed above the top phase, with an earthing wire detected on the image |
| A side of the tower body (N, NE, E, SE, S, SW, W, NW) | aimed below the bottom phase, with the camera pointed at the tower; the side is the one the drone looks from |
| `unassigned_images` | anything else, with the reason |

How each decision is taken:

- **Reference.** The image in `Tower_image/RGB` gives the tower, its circuits and their
  R/Y/B keypoints. Its gimbal yaw says which compass direction the picture's left and
  right are (yaw - 90 and yaw + 90), and a circuit is named by its side: `Circuit_SW`,
  `Circuit_NE`. The image must show the tower the zoomed images were taken of.
- **Tower location.** The centre of the zoomed images' rangefinder hits.
- **Side.** The side the image's rangefinder hit lands on, when the hit is on the tower
  and clearly to one side; otherwise the side the drone is on.
- **Height.** The altitude of the rangefinder hit, or else of the point where the line of
  sight through the image centre passes closest to the tower's axis.
- **Phase levels.** The three heights where the insulators and corona rings, placed by the
  rangefinder, concentrate. With fewer than three, no image is given a phase: the phases
  cannot be told apart, and every image stays unassigned with that reason.
- **Earth peaks.** The ones located on the reference image (see Earth-peak detection),
  each with its keypoint. Their location is the median rangefinder hit of their images.
  When earth-peak detection did not run, the tower is given one peak per side, with a
  null keypoint.

The thresholds are in `Inspection/config.py` under "Image assignment", with the values
the method was established with. Two are new here and decide how a circuit's phases hang:
`phase_line_max_ratio` and `phase_triangle_min_ratio`. A circuit whose phases form a
triangle is recognised, but its images are left unassigned: telling such phases apart
needs their directions, which is not implemented.

The document follows the established inspection layout, with `tower_body` added and every
unassigned image keeping its telemetry and detections:

```text
inspection_id
tower
├── tower_id, tower_name, tower_location
├── tower_detection       the reference image: box, score and telemetry
├── summary               counts taken from the document itself
├── circuits              one per side of the tower
│   └── phases R, Y, B    keypoint and images
├── earth_peaks           one per side: keypoint, location, images
├── tower_body
│   └── directions        N, NE, E, SE, S, SW, W, NW, each with its images
└── unassigned_images     each with its reason
```

Things to know when reading it:

- Component detections are listed under ten keys. Seven are the components of the
  established layout: `arcing_horn`, `conductor`, `corona_ring`, `earthing_wire`,
  `insulator`, `jumper_cable`, `vibration_damper`. Three are the further classes of the
  component model: `cotter_pin`, `cotter_pin_missing` and `pg_clamp`. A class outside
  these is not in the document; `assignment_audit.json` names it.
- `cotter_pin_missing` is a finding, not a part of the tower, so it is never listed under
  `summary.missing_components`.
- A detection's `confidence` is null: the OpenAI vision model gives none.
- `summary.detection_counts` counts the components on the images that were placed on the
  tower, not on the unassigned ones.
- `tower_name` is the dataset folder's name with spaces, and `tower_location.altitude_m`
  is null: the dataset carries neither a display name nor a surveyed altitude.
- Nothing is written when no zoomed image has component detections, as when component
  detection is switched off.

## Tracking

Both models run in Ultralytics track mode with BoT-SORT (`tracker` in
`Inspection/config.py`; `None` turns tracking off). A tower or circuit keeps one track id
from frame to frame; ids restart from 1 for every clip and every model. They are written
to `towers.jsonl` (`tower_ids`) and `phases.jsonl` (`circuit_ids`), stored per frame next
to the boxes, and shown in the video labels (`tower #1`, `circuit #16 SE`).

Tracking returns only detections it has confirmed as tracks, so an object first appears
one frame after the model first sees it. The per-tower-crop cascade
(`phases_on_tower_crops`) is not tracked.

## Workflows

`InspectionDatasetWorkflow` brings the dataset in and starts one child workflow per media
file. `InspectionWorkflow` sequences a tower and phase run and starts one child workflow
per model, so each file and each model has its own history, timeouts and retries in the
Temporal UI:

| Workflow | Activity | Does |
| --- | --- | --- |
| `InspectionDatasetWorkflow` | `prepare_dataset`, `register_media`, then a child workflow per media file, `assign_images`, `upload_output`, `finish_dataset` | checks the dataset against the input contract, brings it to `input/<ID>/`, gives every media file its row, routes each RGB file to its models, assigns the zoomed images to the tower and writes `Inspections.json`, uploads it to the dataset's S3 folder, and closes the inspection |
| `InspectionWorkflow` | `mark_running`, `probe_media`, `extract_telemetry` (the media's own telemetry, or the telemetry file beside it), the tower, phase and, for an image of the tower, earth-peak child workflows, then `merge_detections`, `annotate_video` (video only), `persist_results` | prepares the inputs, joins the models' results into one record per frame, draws them on a video with the geo HUD, and stores them |
| `TowerDetectionWorkflow` | `detect_towers` | stage 1: the tower model over the image or video, to `towers.jsonl` |
| `PhaseDetectionWorkflow` | `detect_phases` | stage 2: the circuit and phase model, keyed off the stage-1 boxes, to `phases.jsonl` |
| `EarthPeakDetectionWorkflow` | `detect_earth_peaks`, `assign_earth_peak_directions`, `persist_earth_peaks` | an image of the tower, with earth-peak detection enabled: the vision model locates the peaks, to `earth_peaks.json`, each peak is given its side, and the result goes into its table |
| `ComponentDetectionWorkflow` | `mark_running`, `probe_media`, `extract_image_telemetry`, `detect_components`, `persist_components` | a zoomed image, with component detection enabled: the image's own telemetry, to `component_telemetry.json`, then the ML detector and the vision model, to `components.json`, and both into their tables |

The tower and phase workflows take `media_path` and `media_type` (`image` or `video`). The merge is
a step of its own, so the annotation only has to draw: `annotate_video` runs for a video
and is skipped for an image.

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
database through `host.docker.internal:5433`. `Data/` is mounted read-only as the place
datasets are named from (`"source_path": "Data/400KV_Tower_2_Site_B"`), and `input/` and
`runs/` are mounted so the local copies and the artifacts outlive the container.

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
| `Inspection/Geolocation_Meta_Data_Extraction/djmd.py` | ISO/IEC 14496-12, ISO base media file format -- the `moov/trak/mdia/minf/stbl` atom tree and the `stsd`/`stsz`/`stsc`/`stco`/`co64` sample tables the MP4 parser walks. The track is recognised by its `djmd` sample entry format |
| same | Apple, [QuickTime File Format Specification, Movie Atoms](https://developer.apple.com/library/archive/documentation/QuickTime/QTFF/QTFFChap2/qtff2.html) -- the freely readable description of those tables |
| same | [Protocol Buffers encoding](https://protobuf.dev/programming-guides/encoding/) -- varints, wire types, zigzag coding and the proto3 rule that a zero-valued field is omitted, used to read the DJI `djmd` samples. DJI publishes no schema for that payload; the field numbers were identified from this firmware's own files |
| `Inspection/Inferencing/pipeline.py` | [JSON Lines](https://jsonlines.org/) -- the one-record-per-line format each pass streams its detections to |
| same | [FourCC codes](https://fourcc.org/codecs.php) -- `mp4v`, the MPEG-4 Part 2 code handed to `cv2.VideoWriter` |
| `Inspection/Geolocation_Meta_Data_Extraction/dji_image.py` | [XMP Specification Part 3, Storage in Files](https://developer.adobe.com/xmp/docs/XMPSpecifications/) -- the XMP packet a JPEG carries in an APP1 segment, where the `drone-dji` attributes are; and Exif 2.3 (CIPA DC-008), read through [Pillow](https://pillow.readthedocs.io/en/stable/reference/ExifTags.html) |

### Algorithms

| Used in | Reference |
| --- | --- |
| `geodesy.haversine_m` | [Movable Type, Calculate distance, bearing and more between latitude/longitude points](https://www.movable-type.co.uk/scripts/latlong.html) -- the haversine formula in the form coded here. Sinnott, R. W., "Virtues of the Haversine", *Sky and Telescope* 68(2), 1984, p. 159 |
| `geodesy.EARTH_R` | IUGG mean radius R1 = (2a + b) / 3 = 6371008.77 m for the [WGS 84 ellipsoid](https://epsg.io/4326) (a = 6378137 m, 1/f = 298.257223563). The spherical approximation costs up to about 0.5 percent in distance |
| `Inspection/Geolocation_Meta_Data_Extraction/pose.py` | ICAO Annex 2, Rules of the Air, Definitions -- "heading" (where the airframe points) against "track" (path over the ground), the distinction behind the HUD's HDG label |
| `Inspection/Inferencing/detector.py` | Two-stage cascade: propose regions, then run a second model within each. Girshick et al., ["Rich feature hierarchies for accurate object detection and semantic segmentation"](https://arxiv.org/abs/1311.2524), CVPR 2014 |
| `Inspection/Detection_Visualisation/draw.py` | IEC 60446 / BS 7671 -- the red, yellow, blue convention for the three line conductors, followed by the phase keypoint colours |

### Libraries

| Used in | Reference |
| --- | --- |
| `Server/` | [FastAPI](https://fastapi.tiangolo.com/tutorial/body/) -- routing, and the JSON request body the dataset endpoint takes |
| `Workflows/`, `Activities/`, `Worker/` | [Temporal Python SDK](https://docs.temporal.io/develop/python/) and [workflow determinism](https://docs.temporal.io/workflows). Activities heartbeat through the `on_progress` callbacks the pipeline passes ([heartbeating](https://docs.temporal.io/develop/python/core-application#activity-heartbeat)) |
| `Database/` | [SQLAlchemy 2.0 ORM](https://docs.sqlalchemy.org/en/20/orm/) and [psycopg 3](https://www.psycopg.org/psycopg3/docs/) |
| `Migration/` | [Alembic autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html) |
| `Inspection/Model/loader.py` | [PyTorch](https://pytorch.org/docs/stable/index.html), and the [MPS backend](https://pytorch.org/docs/stable/notes/mps.html) behind the `cuda -> mps -> cpu` resolution |
| `Inspection/Inferencing/` | Ultralytics [predict mode](https://docs.ultralytics.com/modes/predict/) and the [pose task](https://docs.ultralytics.com/tasks/pose/), whose `keypoints.data` is the (n, k, 3) array of (x, y, score) the detector unpacks |
| `Inspection/Component_Detection/openai_agent.py` | OpenAI [Responses API](https://platform.openai.com/docs/api-reference/responses) -- `responses.create`, `previous_response_id` and strict function calling, used for the vision model's conversation |
| `Inspection/Inferencing/detector.py` | Ultralytics [track mode](https://docs.ultralytics.com/modes/track/) with BoT-SORT: Aharon, Orfaig and Bobrovsky, ["BoT-SORT: Robust Associations Multi-Pedestrian Tracking"](https://arxiv.org/abs/2206.14651), 2022. The trackers need the [`lap`](https://pypi.org/project/lap/) package |
| `Inspection/Inferencing/pipeline.py`, `Inspection/Detection_Visualisation/` | [OpenCV videoio](https://docs.opencv.org/4.x/dd/de7/group__videoio.html) and [drawing functions](https://docs.opencv.org/4.x/d6/d6e/group__imgproc__draw.html) |
| `Inspection/Inferencing/detector.py` | [NumPy broadcasting](https://numpy.org/doc/stable/user/basics.broadcasting.html) -- how `centers_inside` tests every box against every tower box at once |
