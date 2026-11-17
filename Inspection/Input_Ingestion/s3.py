"""What the backend fetches from S3: the folders it needs before it can run, and the
inspection datasets.

The model weights, the knowledge packs and the files of the inspection report (severity
table, defect class mapping, logos) live under the input folder, as `Models/`,
`knowledge/` and `report/`. Whatever S3 holds for them that is not on disk is downloaded
from the same place under the S3 path, a whole folder or a single file of one. That is
how a picture reaches a machine: the reference galleries and the logos are kept in S3
and not in the repository.

    s3://bucket/folder/Models/...       ->  input/Models/...
    s3://bucket/folder/knowledge/...    ->  input/knowledge/...
    s3://bucket/folder/report/...       ->  input/report/...

An inspection dataset is named by its own S3 path, s3://bucket/.../<region>/<dataset>,
and is downloaded to the input folder under its inspection ID. When the inspection is
done, its final document and its report are uploaded back into the dataset's folder,
under `output/`, and the working files of its runs under `run/`:

    output/<inspection ID>/Inspections.json       ->  s3://bucket/.../<dataset>/output/Inspections.json
    output/<inspection ID>/<tower>_inspection_report.pdf  ->  .../<dataset>/output/<the same name>
    runs/<run folder>/...                         ->  s3://bucket/.../<dataset>/run/<run folder>/...

The `output/` and `run/` folders are the backend's own, and are not part of the dataset
when it is downloaded again.

Every download goes to a folder beside its target and is moved into place when the last
file has arrived: an interrupted download never looks like a complete folder or file. Hidden
files, such as .DS_Store, are left in the bucket.
"""

import shutil
import tempfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

from .dataset import complete_copy, empty_partial, list_media, reusable_copy

FOLDERS = ("Models", "knowledge", "report")
# In a dataset's S3 folder, what the backend uploaded: the inspection's results, and
# the working files of its runs.
OUTPUT_FOLDER = "output"
RUN_FOLDER = "run"


def split_s3_path(s3_path):
    """(bucket, prefix) of an s3://bucket/folder path; the prefix ends with a slash."""
    bucket, _, folder = s3_path.removeprefix("s3://").partition("/")
    if not s3_path.startswith("s3://") or not bucket:
        raise ValueError(f"an S3 path must look like s3://bucket/folder, not {s3_path!r}")
    return bucket, folder.strip("/") + "/" if folder.strip("/") else ""


def s3_client(access_key_id, secret_access_key):
    """An S3 client that signs with the given access key ID and secret key."""
    if not (access_key_id and secret_access_key):
        raise ValueError("S3 cannot be read: set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY")
    return boto3.client("s3", aws_access_key_id=access_key_id,
                        aws_secret_access_key=secret_access_key)


def list_files(client, bucket, prefix):
    """The size of every file under `prefix` by its path below it, hidden files left out."""
    files = {}
    try:
        for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket,
                                                                    Prefix=prefix):
            for item in page.get("Contents", []):
                relative = item["Key"][len(prefix):]
                if not relative or relative.endswith("/"):      # a folder's own marker
                    continue
                if any(part.startswith(".") for part in relative.split("/")):
                    continue
                files[relative] = item.get("Size")
    except ClientError as exc:
        raise PermissionError(f"S3 refused to list s3://{bucket}/{prefix} ({exc})") from exc
    return files


def download_files(client, bucket, prefix, names, directory):
    """Download the named files under `prefix` into `directory`, keeping their paths."""
    for name in names:
        target = Path(directory) / name
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            client.download_file(bucket, prefix + name, str(target))
        except ClientError as exc:
            raise PermissionError(
                f"S3 refused the download of s3://{bucket}/{prefix}{name} ({exc}). The "
                "access key needs s3:GetObject on this path, not only permission to "
                "list it.") from exc


def ensure_input_folders(input_dir, s3_path, access_key_id, secret_access_key,
                         folders=FOLDERS):
    """Make sure the model, knowledge and report folders are in `input_dir`, complete.

    `folders` are their names, the same under `input_dir` and under `s3_path`
    (s3://bucket/folder). With the S3 path and the keys set, every file S3 holds for a
    folder that is not on disk is downloaded: all of a folder that is missing, and
    equally the one file of a folder that is otherwise there, such as a picture that is
    kept in S3 and not in the repository. A file that is on disk is used as it is.
    Without the S3 settings, a folder that holds files is used as it is.

    Returns the downloaded files, each as <folder>/<its path in the folder>.

    Raises ValueError when a folder is missing and the S3 path or the keys are not set,
    FileNotFoundError when S3 holds nothing for a missing folder, and PermissionError
    when S3 refuses to list a folder or to hand a file over.
    """
    configured = bool(s3_path and access_key_id and secret_access_key)
    client = s3_client(access_key_id, secret_access_key) if configured else None
    downloaded = []
    for name in folders:
        folder = Path(input_dir) / name
        on_disk = folder.is_dir() and any(path.is_file() for path in folder.rglob("*"))
        if not configured:
            if on_disk:
                continue
            raise ValueError(f"{folder} is missing and cannot be downloaded: set S3_PATH, "
                             "AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY")

        bucket, base = split_s3_path(s3_path)
        prefix = f"{base}{name}/"
        files = list_files(client, bucket, prefix)
        if not files and not on_disk:
            raise FileNotFoundError(f"nothing found at s3://{bucket}/{prefix}")
        missing = [file for file in files if not (folder / file).is_file()]
        if not missing:
            continue

        # Downloaded beside the folder and moved in when all have arrived, so a file
        # that was cut off on the way never looks like a complete one.
        partial = empty_partial(folder)
        download_files(client, bucket, prefix, missing, partial)
        for file in missing:
            target = folder / file
            target.parent.mkdir(parents=True, exist_ok=True)
            (partial / file).replace(target)
        shutil.rmtree(partial)
        downloaded += [f"{name}/{file}" for file in missing]
    return downloaded


def prepare_s3_dataset(s3_path, target, access_key_id, secret_access_key):
    """Make `target` a complete local copy of the dataset at `s3_path`.

    The dataset's hierarchy is checked against the input contract from the bucket's
    listing, so nothing is downloaded from a dataset that breaks it. An existing copy of
    the same S3 path that still holds the same files is reused; returns True when it was.
    Raises ValueError when the dataset is missing or breaks the contract, and
    PermissionError when S3 refuses to hand it over.
    """
    s3_path = s3_path.rstrip("/")
    bucket, prefix = split_s3_path(s3_path)
    client = s3_client(access_key_id, secret_access_key)
    files = {name: size for name, size in list_files(client, bucket, prefix).items()
             if not name.startswith((OUTPUT_FOLDER + "/", RUN_FOLDER + "/"))}
    if not files:
        raise ValueError(f"no dataset found at {s3_path}")

    # The contract is checked on an empty stand-in for the dataset: the same folders and
    # file names as in the bucket, with nothing in the files.
    with tempfile.TemporaryDirectory() as skeleton:
        for name in files:
            stand_in = Path(skeleton) / name
            stand_in.parent.mkdir(parents=True, exist_ok=True)
            stand_in.touch()
        try:
            list_media(skeleton)
        except ValueError as exc:
            raise ValueError(str(exc).replace(skeleton, s3_path)) from exc

    if reusable_copy(target, s3_path, files):
        return True
    partial = empty_partial(target)
    download_files(client, bucket, prefix, files, partial)
    complete_copy(partial, target, s3_path)
    return False


def upload_directory(client, bucket, prefix, directory):
    """Upload every file of `directory` under `prefix`, keeping its path below the
    directory; hidden files are left out. Returns the S3 paths of the uploaded files.

    S3 has no folders of its own: uploading the first file under a prefix is what makes
    the folder appear. Raises PermissionError when S3 refuses a file.
    """
    uploaded = []
    for path in sorted(Path(directory).rglob("*")):
        relative = path.relative_to(directory)
        if not path.is_file() or any(part.startswith(".") for part in relative.parts):
            continue
        key = f"{prefix}{relative.as_posix()}"
        try:
            client.upload_file(str(path), bucket, key)
        except ClientError as exc:
            raise PermissionError(
                f"S3 refused the upload of s3://{bucket}/{key} ({exc}). The access key "
                "needs s3:PutObject on this path.") from exc
        uploaded.append(f"s3://{bucket}/{key}")
    return uploaded


def upload_output(output_dir, dataset_s3_path, access_key_id, secret_access_key):
    """Upload an inspection's output folder into its dataset's S3 folder, as `output/`.

    Every file of `output_dir` goes to <dataset_s3_path>/output/<the file's path>, in
    place of what an earlier run uploaded there. Returns the S3 paths of the uploaded
    files. Raises PermissionError when S3 refuses a file.
    """
    bucket, prefix = split_s3_path(dataset_s3_path.rstrip("/"))
    client = s3_client(access_key_id, secret_access_key)
    return upload_directory(client, bucket, f"{prefix}{OUTPUT_FOLDER}/", output_dir)


def upload_runs(run_dirs, dataset_s3_path, access_key_id, secret_access_key):
    """Upload the run folders of an inspection into its dataset's S3 folder, as `run/`.

    Each folder of `run_dirs` goes to <dataset_s3_path>/run/<the folder's name>/, with
    everything in it, in place of what an earlier run uploaded there. Returns the S3
    paths of the uploaded files. Raises PermissionError when S3 refuses a file.
    """
    bucket, prefix = split_s3_path(dataset_s3_path.rstrip("/"))
    client = s3_client(access_key_id, secret_access_key)
    uploaded = []
    for directory in run_dirs:
        uploaded += upload_directory(
            client, bucket, f"{prefix}{RUN_FOLDER}/{Path(directory).name}/", directory)
    return uploaded
