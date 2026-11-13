"""Telemetry extraction from a still image, on small JPEGs built in the test, and from
the JSON telemetry file beside media that carries none."""

import json

import cv2
import numpy as np
import pytest
from PIL import Image

from Inspection.Geolocation_Meta_Data_Extraction.telemetry import extract_telemetry
from Inspection.config import MEDIA_IMAGE, MEDIA_VIDEO

XMP = """<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about="DJI Meta Data"
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
    xmlns:drone-dji="http://www.dji.com/drone-dji/1.0/"
   xmp:CreateDate="2026-03-28T16:26:13+05:30"
   drone-dji:GpsStatus="RTK"
   drone-dji:GpsLatitude="{latitude}"
   drone-dji:GpsLongitude="+85.2883609"
   drone-dji:AbsoluteAltitude="+43.322"
   drone-dji:RelativeAltitude="+28.439"
   drone-dji:GimbalRollDegree="+0.00"
   drone-dji:GimbalYawDegree="-144.50"
   drone-dji:GimbalPitchDegree="-12.30"
   drone-dji:FlightRollDegree="+4.40"
   drone-dji:FlightYawDegree="+35.40"
   drone-dji:FlightPitchDegree="-0.10"
   drone-dji:LRFStatus="Normal"
   drone-dji:LRFTargetDistance="58.219"
   drone-dji:LRFTargetLon="85.2886887"
   drone-dji:LRFTargetLat="20.8030815"
   drone-dji:LRFTargetAbsAlt="43.300">
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>"""


def write_still(path, latitude="+20.8026566"):
    """A 64x48 JPEG carrying DJI-style XMP and a few EXIF camera tags."""
    image = Image.new("RGB", (64, 48))
    exif = image.getexif()
    exif[271], exif[272], exif[305] = "DJI", "ZH20T", "07.00.01.05"    # make, model, software
    camera = exif.get_ifd(0x8769)
    camera[33434], camera[33437], camera[34855] = 0.008, 4.0, 100      # exposure, f-number, ISO
    camera[37386], camera[41988] = 50.82, 1.0                          # focal length, zoom
    image.save(path, exif=exif, xmp=XMP.format(latitude=latitude).encode())
    return path


def test_a_still_gives_one_record_from_its_own_metadata(tmp_path):
    result = extract_telemetry(write_still(tmp_path / "still.jpg"), MEDIA_IMAGE, "42")

    assert result["media"]["metadata_source"] == ["xmp", "exif"]
    [record] = result["frames"]
    assert (record["media_type"], record["frame_index"]) == ("image", 0)
    assert record["validation_status"] == "partial"        # no EXIF GPS altitude or serial
    assert record["issues"] == ["gps.altitude missing"]
    assert record["captured_at"] == "2026-03-28T16:26:13+05:30"
    assert record["camera"] | {"serial_number": None} == {
        "make": "DJI", "model": "ZH20T", "serial_number": None, "firmware": "07.00.01.05",
        "width": 64, "height": 48, "focal_length": 50.82, "exposure_time": 0.008,
        "iso": 100, "f_number": 4.0, "digital_zoom": 1.0}
    assert record["gps"] == {"latitude": 20.8026566, "longitude": 85.2883609, "altitude": None}
    assert record["flight"]["heading"] == 35.4
    assert record["flight"]["altitude"] == 43.322
    assert record["flight"]["relative_altitude"] == 28.439
    # A yaw the camera writes as -144.5 is a bearing of 215.5; pitch keeps its sign.
    assert record["gimbal"] == {"yaw": 215.5, "pitch": -12.3, "roll": 0.0}
    assert record["rangefinder"] == {
        "distance": 58.219, "unit": "m", "valid": True, "returns": None,
        "target_latitude": 20.8030815, "target_longitude": 85.2886887,
        "target_altitude": 43.3}
    # Attributes that are not interpreted are still kept.
    assert record["raw_xmp"]["drone-dji:GpsStatus"] == "RTK"
    assert result["fields"]["provided"]["gimbal.yaw"]["source"] == "xmp GimbalYawDegree"


def test_an_image_without_metadata_has_no_telemetry(tmp_path):
    path = tmp_path / "frame.jpg"
    Image.new("RGB", (64, 48)).save(path)

    result = extract_telemetry(path, MEDIA_IMAGE, "42")

    assert result["frames"] == []
    assert result["media"]["metadata_source"] == []


def test_an_impossible_value_is_dropped_and_named(tmp_path):
    path = write_still(tmp_path / "still.jpg", latitude="+208.0")

    [record] = extract_telemetry(path, MEDIA_IMAGE, "42")["frames"]

    assert record["gps"]["latitude"] is None
    assert "gps.latitude out of range: 208.0" in record["issues"]
    assert record["validation_status"] == "invalid"        # no usable position


def test_an_unreadable_file_is_an_error(tmp_path):
    path = tmp_path / "broken.jpg"
    path.write_bytes(XMP.format(latitude="+20.8").encode())    # XMP text, but not an image

    with pytest.raises(ValueError, match="could not be read"):
        extract_telemetry(path, MEDIA_IMAGE, "42")


def write_clip(path, frames=3):
    """A small MP4 with no telemetry track."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (64, 48))
    for _ in range(frames):
        writer.write(np.zeros((48, 64, 3), np.uint8))
    writer.release()
    return path


def clip_telemetry(path, frames=3):
    """The per-frame telemetry file a cut clip comes with."""
    content = {"fps": 30, "width": 64, "height": 48, "start_s": 10.0, "frames": [
        {"frame_number": index, "source_time_s": 10.0 + index / 30,
         "captured_at": "2026-03-28T16:17:04.419",
         "location": {"latitude": 20.8038, "longitude": 85.2874,
                      "absolute_altitude_m": 80.7, "relative_altitude_m": None},
         "flight": {"yaw_deg": -2.8, "pitch_deg": 1.2, "roll_deg": 8.3},
         "gimbal": {"yaw_deg": 122.3, "pitch_deg": None, "roll_deg": None},
         "range_finder_m": None}
        for index in range(frames)]}
    path.write_text(json.dumps(content))
    return path


def test_a_clip_without_a_track_takes_the_telemetry_file_beside_it(tmp_path):
    clip = write_clip(tmp_path / "clip.mp4")
    assert extract_telemetry(clip, MEDIA_VIDEO, "7")["frames"] == []

    result = extract_telemetry(clip, MEDIA_VIDEO, "7",
                               clip_telemetry(tmp_path / "clip.telemetry.json"))

    media = result["media"]
    assert (media["telemetry_file"], media["metadata_source"]) == ("clip.telemetry.json",
                                                                   ["json"])
    assert (media["frames"], media["partial"], media["width"], media["height"]) == (3, 3, 64, 48)

    record = result["frames"][2]
    assert (record["frame_index"], record["timestamp"]) == (2, 0.067)
    assert record["gps"] == {"latitude": 20.8038, "longitude": 85.2874, "altitude": 80.7}
    assert (record["flight"]["heading"], record["gimbal"]["yaw"]) == (357.2, 122.3)
    assert record["raw_metadata_reference"] == "telemetry file, frame 2"
    # What the file does not hold is named, and its mislabelled pitch and roll are not read.
    assert record["issues"] == ["flight.relative_altitude missing", "gimbal.pitch missing",
                                "gimbal.roll missing", "rangefinder.distance missing"]
    assert (record["flight"]["pitch"], record["flight"]["roll"]) == (None, None)


def test_an_image_without_metadata_takes_the_record_in_the_file_beside_it(tmp_path):
    image = tmp_path / "frame.jpg"
    Image.new("RGB", (64, 48)).save(image)
    [record] = extract_telemetry(write_still(tmp_path / "still.jpg"), MEDIA_IMAGE,
                                 "42")["frames"]
    telemetry_file = tmp_path / "frame.telemetry.json"
    telemetry_file.write_text(json.dumps({"telemetry": record | {"frame_index": 1180}}))

    result = extract_telemetry(image, MEDIA_IMAGE, "43", telemetry_file)

    assert result["media"]["telemetry_file"] == "frame.telemetry.json"
    assert result["frames"] == [record | {"frame_index": 0}]


def test_a_clip_file_whose_frames_carry_finished_records_gives_those_records(tmp_path):
    clip = write_clip(tmp_path / "clip.mp4")
    [record] = extract_telemetry(write_still(tmp_path / "still.jpg"), MEDIA_IMAGE,
                                 "42")["frames"]
    telemetry_file = clip_telemetry(tmp_path / "clip.telemetry.json")
    content = json.loads(telemetry_file.read_text())
    for frame in content["frames"]:
        frame["telemetry"] = record
    telemetry_file.write_text(json.dumps(content))

    result = extract_telemetry(clip, MEDIA_VIDEO, "7", telemetry_file)

    assert (result["media"]["frames"], result["media"]["partial"]) == (3, 3)
    assert result["frames"] == [record | {"frame_index": index} for index in range(3)]


def test_the_media_own_telemetry_comes_before_the_file(tmp_path):
    still = write_still(tmp_path / "still.jpg")
    result = extract_telemetry(still, MEDIA_IMAGE, "42",
                               clip_telemetry(tmp_path / "still.telemetry.json"))

    assert result["media"]["telemetry_file"] is None
    assert result["media"]["metadata_source"] == ["xmp", "exif"]


def test_a_file_without_telemetry_is_an_error(tmp_path):
    image = tmp_path / "frame.jpg"
    Image.new("RGB", (64, 48)).save(image)
    telemetry_file = tmp_path / "frame.telemetry.json"
    telemetry_file.write_text(json.dumps({"note": "nothing here"}))

    with pytest.raises(ValueError, match="holds no telemetry"):
        extract_telemetry(image, MEDIA_IMAGE, "43", telemetry_file)
