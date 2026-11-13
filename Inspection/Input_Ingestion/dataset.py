"""The inspection dataset: its folder contract, its local copy, and where each file goes.

A dataset is one folder per inspected tower:

    <dataset>/
    ├── Video/
    │   ├── RGB/        videos                -> tower and phase detection
    │   └── Thermal/    kept, not inferred
    ├── Tower_image/
    │   ├── RGB/        images of the tower   -> tower and phase detection
    │   └── Thermal/    kept, not inferred
    └── image/
        ├── RGB/        zoomed images         -> component detection
        └── Thermal/    kept, not inferred

The names are the contract: a directory it does not name is an error, never taken for
one that it does. Each RGB directory has to hold at least one supported file. A Thermal
directory may be empty or absent. Files that are not media travel with the dataset and
are otherwise left alone.

Media that carries no telemetry of its own, such as a clip cut from a recording or a
frame saved from one, can have its telemetry beside it as `<file name>.telemetry.json`.
"""

import json
import shutil
from pathlib import Path

from ..config import MEDIA_IMAGE, MEDIA_VIDEO

RGB, THERMAL = "RGB", "Thermal"
SPECTRA = (RGB, THERMAL)

# The category directories, and the kind of media each one holds.
VIDEO, TOWER_IMAGE, IMAGE = "Video", "Tower_image", "image"
CATEGORIES = {VIDEO: MEDIA_VIDEO, TOWER_IMAGE: MEDIA_IMAGE, IMAGE: MEDIA_IMAGE}
SUFFIXES = {MEDIA_IMAGE: (".jpg", ".jpeg", ".png"),
            MEDIA_VIDEO: (".mp4", ".mov", ".mkv", ".avi", ".m4v")}

# Which models the RGB media of a category goes to. Thermal media goes to none.
TOWER_PHASE, COMPONENTS = "tower_phase", "components"
ROUTES = {VIDEO: TOWER_PHASE, TOWER_IMAGE: TOWER_PHASE, IMAGE: COMPONENTS}

# Written last into a local copy, so a folder that has it was copied completely.
MARKER = ".ingestion_complete.json"


def _visible(directory):
    """A directory's entries in name order, without hidden ones such as .DS_Store."""
    return sorted(path for path in directory.iterdir() if not path.name.startswith("."))


def _check_directories(directory, expected):
    """Fail unless `directory` exists and holds no sub-directory outside `expected`."""
    if not directory.is_dir():
        raise ValueError(f"missing directory: {directory}")
    for path in _visible(directory):
        if path.is_dir() and path.name not in expected:
            raise ValueError(f"unexpected directory {path.name!r} in {directory}; the input "
                             f"contract names {', '.join(expected)}")


def list_media(root):
    """Every media file of a dataset, in the order of the contract.

    Checks the hierarchy on the way and raises ValueError naming the directory that
    breaks it. Each file is a dict of its category, spectrum, media type, path, the
    models it is routed to (`route`, None for thermal media) and the telemetry file
    beside it when there is one.
    """
    root = Path(root)
    _check_directories(root, CATEGORIES)

    media = []
    for category, media_type in CATEGORIES.items():
        _check_directories(root / category, SPECTRA)
        for spectrum in SPECTRA:
            directory = root / category / spectrum
            if spectrum == RGB and not directory.is_dir():
                raise ValueError(f"missing directory: {directory}")
            files = []
            if directory.is_dir():
                files = [path for path in _visible(directory)
                         if path.is_file() and path.suffix.lower() in SUFFIXES[media_type]]
            if spectrum == RGB and not files:
                raise ValueError(f"no {media_type} in {directory}; supported formats are "
                                 f"{', '.join(SUFFIXES[media_type])}")

            for path in files:
                telemetry = path.with_suffix(".telemetry.json")
                media.append({
                    "category": category,
                    "spectrum": spectrum,
                    "media_type": media_type,
                    "media_path": str(path),
                    "route": ROUTES[category] if spectrum == RGB else None,
                    "telemetry_path": str(telemetry) if telemetry.is_file() else None,
                })
    return media


def path_in_source(media_path, local_path, source_path):
    """How a file of the local copy is named outside the backend.

    A dataset that came from S3 is known to everyone else by its S3 path, so a file of
    it is named by its own S3 path: the dataset's path and the file's place in it. A
    file of a dataset that came from a folder on the server is named by its file name
    alone. A path on the backend's own disk is never given out.
    """
    if not source_path.startswith("s3://"):
        return Path(media_path).name
    relative = Path(media_path).relative_to(local_path).as_posix()
    return f"{source_path.rstrip('/')}/{relative}"


def dataset_files(root):
    """The size of every file of a dataset by its relative path, hidden files left out."""
    root = Path(root)
    files = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if path.is_file() and not any(part.startswith(".") for part in relative.parts):
            files[str(relative)] = path.stat().st_size
    return files


def reusable_copy(target, source_path, source_files):
    """True when `target` already is a complete copy of the dataset at `source_path`.

    `source_files` are the source's files by relative path with their sizes. A copy is
    complete when its marker names this source and it holds exactly those files. A copy of
    this source that no longer matches it is removed, to be made again. Anything else at
    `target` is not touched: a folder copied from another source, or one without the
    completion marker, raises ValueError.
    """
    target = Path(target)
    if not target.exists():
        return False
    marker = target / MARKER
    if not marker.is_file():
        raise ValueError(f"{target} exists but was not completed by an ingestion; "
                         "it is left untouched")
    copied_from = json.loads(marker.read_text())["source_path"]
    if copied_from != source_path:
        raise ValueError(f"{target} holds the dataset copied from {copied_from}, "
                         f"not {source_path}")
    if dataset_files(target) == source_files:
        return True
    shutil.rmtree(target)       # this source's copy, no longer matching it
    return False


def empty_partial(target):
    """The folder beside `target` a new copy is made in, cleared of an interrupted one.

    A copy is made there and renamed into place once it is complete, so an interrupted
    copy never looks complete and a retry starts it again.
    """
    target = Path(target)
    partial = target.with_name(target.name + ".partial")
    shutil.rmtree(partial, ignore_errors=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    return partial


def complete_copy(partial, target, source_path):
    """Mark the copy in `partial` as complete and move it to `target`."""
    (partial / MARKER).write_text(json.dumps({"source_path": source_path}, indent=2))
    partial.rename(target)


def prepare_local_dataset(source, target):
    """Make `target` a complete local copy of the dataset folder `source`.

    Returns True when an existing copy was reused; see `reusable_copy`.
    """
    source = Path(source)
    if reusable_copy(target, str(source), dataset_files(source)):
        return True
    partial = empty_partial(target)
    shutil.copytree(source, partial, ignore=shutil.ignore_patterns(".*"))
    complete_copy(partial, target, str(source))
    return False
