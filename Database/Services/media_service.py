"""Business operations on the media files of an inspection and their runs.

Routes and Temporal activities call this layer only; it owns the ordering of repository
calls and the meaning of each status transition. A media file is known by `media_id`;
every result row stored for it also carries the ID of the inspection it belongs to.
"""

from datetime import datetime, timezone

from ..Models import STATUS_COMPLETED, STATUS_FAILED, STATUS_RUNNING
from ..Repositories import (CircuitPhaseDetectionRepository, ComponentDetectionRepository,
                            EarthPeakDetectionRepository,
                            FrameDetectionRepository, ImageTelemetryRepository,
                            InspectionMediaRepository, VideoTelemetryRepository,
                            VideoTelemetrySummaryRepository)


def _telemetry_values(record):
    """The columns both telemetry tables share, from one normalized telemetry record."""
    gps, flight, gimbal = record["gps"], record["flight"], record["gimbal"]
    return {
        "validation_status": record["validation_status"],
        "latitude": gps["latitude"],
        "longitude": gps["longitude"],
        "altitude": gps["altitude"],
        "relative_altitude": flight["relative_altitude"],
        "flight_heading": flight["heading"],
        "flight_pitch": flight["pitch"],
        "flight_roll": flight["roll"],
        "gimbal_yaw": gimbal["yaw"],
        "gimbal_pitch": gimbal["pitch"],
        "gimbal_roll": gimbal["roll"],
        "focal_length": record["camera"]["focal_length"],
        "record": record,
    }


class MediaService:
    def __init__(self, session):
        self.session = session
        self.media = InspectionMediaRepository(session)
        self.frames = FrameDetectionRepository(session)
        self.components = ComponentDetectionRepository(session)
        self.earth_peaks = EarthPeakDetectionRepository(session)
        self.circuit_phases = CircuitPhaseDetectionRepository(session)
        self.image_telemetry = ImageTelemetryRepository(session)
        self.video_telemetry = VideoTelemetryRepository(session)
        self.telemetry_summaries = VideoTelemetrySummaryRepository(session)

    def get_media(self, media_id):
        return self.media.get(media_id)

    def list_media(self, limit=50, offset=0):
        return self.media.list(limit, offset)

    def get_frames(self, media_id, limit=200, offset=0):
        return self.frames.list_for_media(media_id, limit, offset)

    def count_frames(self, media_id):
        return self.frames.count_for_media(media_id)

    def get_component_detection(self, media_id):
        return self.components.get_for_media(media_id)

    def get_earth_peak_detection(self, media_id):
        return self.earth_peaks.get_for_media(media_id)

    def get_circuit_phase_detection(self, media_id):
        return self.circuit_phases.get_for_media(media_id)

    def get_image_telemetry(self, media_id):
        return self.image_telemetry.get_for_media(media_id)

    def get_video_telemetry(self, media_id, limit=200, offset=0):
        return self.video_telemetry.list_for_media(media_id, limit, offset)

    def count_video_telemetry(self, media_id):
        return self.video_telemetry.count_for_media(media_id)

    def get_telemetry_summary(self, media_id):
        return self.telemetry_summaries.get_for_media(media_id)

    def _require(self, media_id):
        media = self.media.get(media_id)
        if media is None:
            raise LookupError(f"media {media_id} does not exist")
        return media

    def mark_running(self, media_id, workflow_id, run_id, device):
        return self.media.update(self._require(media_id), {
            "status": STATUS_RUNNING,
            "workflow_id": workflow_id,
            "run_id": run_id,
            "device": device,
            "error": None,
        })

    def save_media_properties(self, media_id, properties):
        return self.media.update(self._require(media_id), {
            "fps": properties["fps"],
            "width": properties["width"],
            "height": properties["height"],
            "frame_count": properties["frame_count"],
        })

    def save_telemetry_summary(self, media_id, summary):
        """Store the summary of a video run's flight track, as `CameraTrack.summary` gives it."""
        media = self._require(media_id)
        return self.telemetry_summaries.replace(
            media_id, dict(summary) | {"inspection_id": media.inspection_id})

    def save_results(self, media_id, detection_summary, records):
        """Store the per-frame detections and the run totals, and complete the run.

        Frames are cleared first so a retried activity does not collide with the rows its
        previous attempt already wrote.
        """
        media = self._require(media_id)
        self.frames.delete_for_media(media_id)
        written = self.frames.bulk_insert(media_id, media.inspection_id, records)
        self.media.update(media, {
            "frames_processed": detection_summary["frames_processed"],
            "frames_with_tower": detection_summary["frames_with_tower"],
            "tower_detections": detection_summary["tower_detections"],
            "circuit_detections": detection_summary["circuit_detections"],
            "output_path": detection_summary["output_path"],
            "device": detection_summary.get("device"),
            "status": STATUS_COMPLETED,
            "completed_at": datetime.now(timezone.utc),
        })
        return written

    def save_image_telemetry(self, media_id, record):
        """Store the telemetry record of a still or zoomed image.

        `record` is a normalized telemetry record. Its main values become columns and the
        whole record is kept beside them. A record from before the rangefinder target was
        read has no target values, so those are looked up leniently.
        """
        media = self._require(media_id)
        rangefinder = record["rangefinder"]
        captured_at = record.get("captured_at")
        return self.image_telemetry.replace(media_id, _telemetry_values(record) | {
            "inspection_id": media.inspection_id,
            "captured_at": datetime.fromisoformat(captured_at) if captured_at else None,
            "rangefinder_distance": rangefinder["distance"],
            "rangefinder_valid": rangefinder["valid"],
            "target_latitude": rangefinder.get("target_latitude"),
            "target_longitude": rangefinder.get("target_longitude"),
            "target_altitude": rangefinder.get("target_altitude"),
        })

    def save_video_telemetry(self, media_id, frames):
        """Store the telemetry of a video's frames, one row per frame that has any.

        `frames` are the merged frame records; a frame's telemetry record is under its
        "telemetry" key. Existing rows are cleared first, so a retried persist does not
        collide with them. Returns how many rows were written.
        """
        media = self._require(media_id)
        self.video_telemetry.delete_for_media(media_id)
        rows = []
        for frame in frames:
            record = frame.get("telemetry")
            if record is None:
                continue
            rows.append(_telemetry_values(record) | {
                "frame_index": frame["frame_index"],
                "timestamp_s": record["timestamp"],
                "ground_speed": record["flight"]["ground_speed"],
                "vertical_speed": record["flight"]["vertical_speed"],
            })
        return self.video_telemetry.bulk_insert(media_id, media.inspection_id, rows)

    def save_component_detection(self, media_id, result):
        """Store an image's component detection result.

        `result` is what the component pipeline returned.
        """
        media = self._require(media_id)
        ml_output, openai_output = result["ml_output"], result["openai_output"]
        usage = result.get("openai_usage") or {}
        return self.components.replace(media_id, {
            "inspection_id": media.inspection_id,
            "image_id": result["image_id"],
            "inference_mode": result["inference_mode"],
            "ml_detections": ml_output["detections"] if ml_output else None,
            "openai_detections": openai_output["detections"],
            "component_count": len(openai_output["detections"]),
            "openai_message": openai_output["message"],
            "openai_model": usage.get("model"),
            "openai_input_tokens": usage.get("input_tokens"),
            "openai_cached_input_tokens": usage.get("cached_input_tokens"),
            "openai_output_tokens": usage.get("output_tokens"),
        })

    def save_circuit_phase_detection(self, media_id, result, workflow_id, run_id):
        """Store the circuits and phase points the vision model gave for an image.

        `result` is what the circuit and phase detection returned. `workflow_id` and
        `run_id` name the phase detection workflow it ran in.
        """
        media = self._require(media_id)
        ml_output, openai_output = result["ml_output"], result["openai_output"]
        usage = result.get("openai_usage") or {}
        return self.circuit_phases.replace(media_id, {
            "inspection_id": media.inspection_id,
            "image_id": result["image_id"],
            "inference_mode": result["inference_mode"],
            "ml_detections": ml_output["detections"] if ml_output else None,
            "openai_detections": openai_output["detections"],
            "circuit_count": len(openai_output["detections"]),
            "openai_message": openai_output["message"],
            "openai_model": usage.get("model"),
            "openai_input_tokens": usage.get("input_tokens"),
            "openai_cached_input_tokens": usage.get("cached_input_tokens"),
            "openai_output_tokens": usage.get("output_tokens"),
            "workflow_id": workflow_id,
            "run_id": run_id,
        })

    def save_earth_peak_detection(self, media_id, result, workflow_id, run_id):
        """Store the earth peaks found on an image of the tower.

        `result` is the earth-peak detection with its peaks named and given their sides.
        `workflow_id` and `run_id` name the child workflow that produced it.
        """
        media = self._require(media_id)
        usage = result.get("openai_usage") or {}
        return self.earth_peaks.replace(media_id, {
            "inspection_id": media.inspection_id,
            "image_id": result["image_id"],
            "earth_peaks": result["earth_peaks"],
            "earth_peak_count": len(result["earth_peaks"]),
            "camera_yaw_deg": result["camera_yaw_deg"],
            "openai_message": result["openai_message"],
            "openai_model": usage.get("model"),
            "openai_input_tokens": usage.get("input_tokens"),
            "openai_cached_input_tokens": usage.get("cached_input_tokens"),
            "openai_output_tokens": usage.get("output_tokens"),
            "workflow_id": workflow_id,
            "run_id": run_id,
        })

    def mark_completed(self, media_id):
        """Complete a run that has no frame results to store, as a component run has."""
        return self.media.update(self._require(media_id), {
            "status": STATUS_COMPLETED,
            "completed_at": datetime.now(timezone.utc),
        })

    def mark_failed(self, media_id, error):
        return self.media.update(self._require(media_id), {
            "status": STATUS_FAILED,
            "error": error,
            "completed_at": datetime.now(timezone.utc),
        })
