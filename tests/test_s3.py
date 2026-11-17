"""Fetching the model and knowledge folders and an inspection dataset from S3, against a
stand-in for the S3 client."""

from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError

from Inspection.Input_Ingestion import s3

OBJECTS = {
    "backend/Models/": b"",                                 # the folder's own marker
    "backend/Models/.DS_Store": b"finder",
    "backend/Models/Tower/tower.pt": b"tower weights",
    "backend/Models/Component/components.pt": b"component weights",
    "backend/knowledge/components/ontology.json": b"{}",
    "backend/report/defect_severity.json": b"[]",
    "backend/report/logos/logo.png": b"logo",
    "RawDataset/Kamalanga/400KV_Tower_2_Site_B/.DS_Store": b"finder",
    "RawDataset/Kamalanga/400KV_Tower_2_Site_B/Video/RGB/flight.MP4": b"video",
    "RawDataset/Kamalanga/400KV_Tower_2_Site_B/Tower_image/RGB/tower.jpg": b"tower",
    "RawDataset/Kamalanga/400KV_Tower_2_Site_B/Tower_image/RGB/tower.telemetry.json": b"{}",
    "RawDataset/Kamalanga/400KV_Tower_2_Site_B/image/RGB/zoom.JPG": b"zoom",
    "RawDataset/Kamalanga/400KV_Tower_2_Site_B/output/Inspections.json": b"an earlier result",
    "RawDataset/Kamalanga/400KV_Tower_2_Site_B/run/000001_flight/towers.jsonl": b"an earlier run",
    "RawDataset/Kamalanga/Broken/Images/RGB/zoom.JPG": b"zoom",
}
DATASET = "s3://powerline/RawDataset/Kamalanga/400KV_Tower_2_Site_B"


@pytest.fixture
def fake_s3(monkeypatch):
    """Stands in for boto3: lists and downloads from OBJECTS, and records the keys used."""
    seen = SimpleNamespace(credentials=[], downloads=[], uploads={})

    def client(service, aws_access_key_id, aws_secret_access_key):
        seen.credentials.append((service, aws_access_key_id, aws_secret_access_key))

        def paginate(Bucket, Prefix):
            return [{"Contents": [{"Key": key, "Size": len(content)}
                                  for key, content in OBJECTS.items() if key.startswith(Prefix)]}]

        def download_file(bucket, key, target):
            seen.downloads.append((bucket, key))
            with open(target, "wb") as handle:
                handle.write(OBJECTS[key])

        def upload_file(path, bucket, key):
            with open(path, "rb") as handle:
                seen.uploads[(bucket, key)] = handle.read()

        return SimpleNamespace(get_paginator=lambda name: SimpleNamespace(paginate=paginate),
                               download_file=download_file, upload_file=upload_file)

    monkeypatch.setattr(s3.boto3, "client", client)
    return seen


def test_missing_folders_are_downloaded_and_existing_ones_are_used(tmp_path, fake_s3):
    downloaded = s3.ensure_input_folders(tmp_path, "s3://powerline/backend/", "ID", "SECRET")

    assert downloaded == ["Models/Tower/tower.pt", "Models/Component/components.pt",
                          "knowledge/components/ontology.json",
                          "report/defect_severity.json", "report/logos/logo.png"]
    assert (tmp_path / "Models/Tower/tower.pt").read_bytes() == b"tower weights"
    assert (tmp_path / "knowledge/components/ontology.json").exists()
    assert (tmp_path / "report/logos/logo.png").read_bytes() == b"logo"
    assert not (tmp_path / "Models.partial").exists()
    assert not (tmp_path / "Models/.DS_Store").exists()     # hidden files stay in the bucket
    assert fake_s3.credentials[0] == ("s3", "ID", "SECRET")
    assert ("powerline", "backend/Models/Tower/tower.pt") in fake_s3.downloads

    # The folders are on disk now. Without the S3 settings they are used as they are;
    # with them S3 is asked again, and has nothing the disk lacks.
    fake_s3.downloads.clear()
    assert s3.ensure_input_folders(tmp_path, "", "", "") == []
    assert s3.ensure_input_folders(tmp_path, "s3://powerline/backend/", "ID", "SECRET") == []
    assert fake_s3.downloads == []


def test_a_file_missing_from_a_folder_that_is_there_is_downloaded_by_itself(tmp_path, fake_s3):
    """The report folder came with the code, without the logo that is kept in S3 only."""
    for folder in ("Models/Tower", "knowledge/components", "report"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "Models/Tower/tower.pt").write_bytes(b"the weights already here")
    (tmp_path / "Models/Component").mkdir()
    (tmp_path / "Models/Component/components.pt").write_bytes(b"weights")
    (tmp_path / "knowledge/components/ontology.json").write_text("{}")
    (tmp_path / "report/defect_severity.json").write_text("[]")

    downloaded = s3.ensure_input_folders(tmp_path, "s3://powerline/backend", "ID", "SECRET")

    assert downloaded == ["report/logos/logo.png"]
    assert fake_s3.downloads == [("powerline", "backend/report/logos/logo.png")]
    assert (tmp_path / "report/logos/logo.png").read_bytes() == b"logo"
    assert (tmp_path / "Models/Tower/tower.pt").read_bytes() == b"the weights already here"
    assert not (tmp_path / "report.partial").exists()


def test_a_missing_folder_without_s3_settings_or_s3_contents_is_an_error(tmp_path, fake_s3):
    with pytest.raises(ValueError, match="set S3_PATH"):
        s3.ensure_input_folders(tmp_path, "", "", "")
    with pytest.raises(FileNotFoundError, match="s3://powerline/elsewhere/Models/"):
        s3.ensure_input_folders(tmp_path, "s3://powerline/elsewhere", "ID", "SECRET")
    assert not (tmp_path / "Models").exists()


def test_a_key_that_may_list_but_not_read_is_reported_as_such(tmp_path, monkeypatch):
    def refuse(bucket, key, target):
        raise ClientError({"Error": {"Code": "403", "Message": "Forbidden"}}, "HeadObject")

    listing = [{"Contents": [{"Key": "backend/Models/Tower/tower.pt"}]}]
    client = SimpleNamespace(
        get_paginator=lambda name: SimpleNamespace(paginate=lambda Bucket, Prefix: listing),
        download_file=refuse)
    monkeypatch.setattr(s3.boto3, "client", lambda *args, **keys: client)

    with pytest.raises(PermissionError, match="needs s3:GetObject"):
        s3.ensure_input_folders(tmp_path, "s3://powerline/backend", "ID", "SECRET")
    assert not (tmp_path / "Models").exists()


def test_a_dataset_is_downloaded_once_and_reused(tmp_path, fake_s3):
    target = tmp_path / "input" / "TOWER_2-400KV-SITE_B-KAMALANGA"

    assert s3.prepare_s3_dataset(DATASET + "/", target, "ID", "SECRET") is False
    assert (target / "Video/RGB/flight.MP4").read_bytes() == b"video"
    assert (target / "Tower_image/RGB/tower.telemetry.json").exists()
    assert not (target / ".DS_Store").exists()
    assert not (target / "output").exists()         # the backend's own uploads are not data
    assert not (target / "run").exists()
    assert '"source_path": "' + DATASET + '"' in (target / ".ingestion_complete.json").read_text()

    fake_s3.downloads.clear()
    assert s3.prepare_s3_dataset(DATASET, target, "ID", "SECRET") is True
    assert fake_s3.downloads == []


def test_a_dataset_that_breaks_the_contract_is_not_downloaded(tmp_path, fake_s3):
    broken = "s3://powerline/RawDataset/Kamalanga/Broken"
    with pytest.raises(ValueError, match=f"unexpected directory 'Images' in {broken}"):
        s3.prepare_s3_dataset(broken, tmp_path / "input" / "ID", "ID", "SECRET")
    with pytest.raises(ValueError, match="no dataset found"):
        s3.prepare_s3_dataset("s3://powerline/RawDataset/Nowhere", tmp_path / "x", "ID", "SECRET")
    assert fake_s3.downloads == []
    assert not (tmp_path / "input").exists()


def test_the_output_folder_is_uploaded_into_the_dataset_folder(tmp_path, fake_s3):
    output = tmp_path / "output" / "TOWER_2-400KV-SITE_B-KAMALANGA"
    output.mkdir(parents=True)
    (output / "Inspections.json").write_text('{"inspection_id": "x"}')
    (output / ".DS_Store").write_bytes(b"finder")

    uploaded = s3.upload_output(output, DATASET + "/", "ID", "SECRET")

    assert uploaded == [DATASET + "/output/Inspections.json"]
    key = ("powerline", "RawDataset/Kamalanga/400KV_Tower_2_Site_B/output/Inspections.json")
    assert fake_s3.uploads == {key: b'{"inspection_id": "x"}'}


def test_the_run_folders_are_uploaded_into_the_run_folder_of_the_dataset(tmp_path, fake_s3):
    video_run = tmp_path / "runs" / "000007_flight"
    image_run = tmp_path / "runs" / "000008_zoom"
    (video_run / "nested").mkdir(parents=True)
    image_run.mkdir()
    (video_run / "towers.jsonl").write_text("towers")
    (video_run / "nested" / "annotated.mp4").write_bytes(b"video")
    (image_run / "components.json").write_text("{}")
    (image_run / ".DS_Store").write_bytes(b"finder")

    uploaded = s3.upload_runs([video_run, image_run], DATASET, "ID", "SECRET")

    folder = "RawDataset/Kamalanga/400KV_Tower_2_Site_B/run/"
    assert uploaded == [f"s3://powerline/{folder}{name}" for name in (
        "000007_flight/nested/annotated.mp4", "000007_flight/towers.jsonl",
        "000008_zoom/components.json")]
    assert fake_s3.uploads[("powerline", folder + "000007_flight/nested/annotated.mp4")] == b"video"
    assert len(fake_s3.uploads) == 3                # the hidden file stays behind
