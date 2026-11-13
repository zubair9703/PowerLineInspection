"""The input contract: the normalized inspection ID, the dataset hierarchy, the local copy."""

import json

import pytest

from Inspection.Input_Ingestion.dataset import (COMPONENTS, MARKER, TOWER_PHASE, list_media,
                                                path_in_source, prepare_local_dataset)
from Inspection.Input_Ingestion.inspection_id import normalize_inspection_id, parse_dataset_name


def make_dataset(root):
    """A dataset with one file in every RGB directory and one thermal image."""
    for directory in ("Video/RGB", "Video/Thermal", "Tower_image/RGB", "Tower_image/Thermal",
                      "image/RGB", "image/Thermal"):
        (root / directory).mkdir(parents=True)
    (root / "Video/RGB/flight.MP4").write_bytes(b"video")
    (root / "Tower_image/RGB/tower.jpg").write_bytes(b"tower")
    (root / "Tower_image/RGB/tower.telemetry.json").write_text("{}")
    (root / "Tower_image/Thermal/tower_T.jpg").write_bytes(b"thermal")
    (root / "image/RGB/zoom.JPG").write_bytes(b"zoom")
    (root / "image/.DS_Store").write_bytes(b"finder")
    return root


@pytest.mark.parametrize("parts", [("to1", "400kv", "sb", "kamalanga"),
                                   ("TO1", "400KV", "SB", "KAMALANGA"),
                                   (" to1 ", "400 kV", "sb", "Kamalanga")])
def test_id_is_the_same_however_its_parts_are_written(parts):
    assert normalize_inspection_id(*parts) == "TO1-400KV-SB-KAMALANGA"


def test_id_from_the_dataset_folder_name():
    tower, voltage, site = parse_dataset_name("400KV_Tower_2_Site_B")
    assert normalize_inspection_id(tower, voltage, site, "Kamalanga") == \
        "TOWER_2-400KV-SITE_B-KAMALANGA"


@pytest.mark.parametrize("parts", [("to1", "400kv", "sb", ""), ("", "400kv", "sb", "east"),
                                   ("to1", "400", "sb", "east"), ("to1", "kv", "sb", "east")])
def test_incomplete_id_is_rejected(parts):
    with pytest.raises(ValueError):
        normalize_inspection_id(*parts)


def test_folder_name_without_the_parts_is_rejected():
    with pytest.raises(ValueError, match="inspection-001"):
        parse_dataset_name("inspection-001")


def test_media_is_routed_by_its_directory(tmp_path):
    media = {(m["category"], m["spectrum"]): m for m in list_media(make_dataset(tmp_path))}

    assert media[("Video", "RGB")]["route"] == TOWER_PHASE
    assert media[("Tower_image", "RGB")]["route"] == TOWER_PHASE
    assert media[("image", "RGB")]["route"] == COMPONENTS
    assert media[("Tower_image", "Thermal")]["route"] is None
    assert len(media) == 4          # the telemetry file and .DS_Store are not media

    assert media[("Tower_image", "RGB")]["telemetry_path"].endswith("tower.telemetry.json")
    assert media[("image", "RGB")]["telemetry_path"] is None


def test_hierarchy_outside_the_contract_is_rejected(tmp_path):
    dataset = make_dataset(tmp_path / "renamed")
    (dataset / "image").rename(dataset / "Images")
    with pytest.raises(ValueError, match="unexpected directory 'Images'"):
        list_media(dataset)

    dataset = make_dataset(tmp_path / "missing")
    (dataset / "Video/RGB/flight.MP4").unlink()
    with pytest.raises(ValueError, match="no video in .*Video/RGB"):
        list_media(dataset)

    with pytest.raises(ValueError, match="missing directory"):
        list_media(tmp_path / "absent")


def test_local_copy_is_made_once_and_reused(tmp_path):
    source, target = make_dataset(tmp_path / "source"), tmp_path / "input" / "ID"

    assert prepare_local_dataset(source, target) is False
    assert (target / "image/RGB/zoom.JPG").read_bytes() == b"zoom"
    assert (target / "Video/Thermal").is_dir()              # empty directories are kept
    assert not (target / "image/.DS_Store").exists()
    assert json.loads((target / MARKER).read_text()) == {"source_path": str(source)}

    assert prepare_local_dataset(source, target) is True

    # A copy that no longer holds the source's files is made again.
    (target / "image/RGB/zoom.JPG").unlink()
    assert prepare_local_dataset(source, target) is False
    assert (target / "image/RGB/zoom.JPG").exists()


def test_local_folder_of_another_dataset_is_not_overwritten(tmp_path):
    source, target = make_dataset(tmp_path / "source"), tmp_path / "input" / "ID"
    prepare_local_dataset(source, target)
    with pytest.raises(ValueError, match="copied from"):
        prepare_local_dataset(make_dataset(tmp_path / "other"), target)

    unmarked = tmp_path / "input" / "UNMARKED"
    unmarked.mkdir()
    with pytest.raises(ValueError, match="not completed by an ingestion"):
        prepare_local_dataset(source, unmarked)


def test_a_file_of_an_s3_dataset_is_named_by_its_s3_path():
    local = "/app/input/TOWER_1-400KV-SITE_A-KAMALANGA"
    image = local + "/image/RGB/DJI_0001_Z.JPG"

    assert path_in_source(image, local, "s3://bucket/RawDataset/Kamalanga/400KV_Tower_1_Site_A/") \
        == "s3://bucket/RawDataset/Kamalanga/400KV_Tower_1_Site_A/image/RGB/DJI_0001_Z.JPG"
    # A dataset from a folder on the server gives the file name only, never a local path.
    assert path_in_source(image, local, "/app/Data/Kamalanga/400KV_Tower_1_Site_A") \
        == "DJI_0001_Z.JPG"
