"""Temporal worker: registers the inspection workflows and their activities.

Started by main.py alongside the API; this module only builds and runs the worker.
"""

from concurrent.futures import ThreadPoolExecutor

from temporalio.client import Client
from temporalio.worker import Worker

import settings
from Activities import (annotation_activities, component_activities, dataset_activities,
                        earth_peak_activities, inspection_activities, phase_activities,
                        report_activities, tower_activities)
from Inspection.Input_Ingestion.s3 import ensure_input_folders
from Inspection.Model.loader import load_model, resolve_device
from Workflows import (ComponentDetectionWorkflow, EarthPeakDetectionWorkflow,
                       InspectionDatasetWorkflow, InspectionReportWorkflow, InspectionWorkflow,
                       PhaseDetectionWorkflow, TowerDetectionWorkflow)

WORKFLOWS = [InspectionDatasetWorkflow, InspectionWorkflow, TowerDetectionWorkflow,
             PhaseDetectionWorkflow, EarthPeakDetectionWorkflow, ComponentDetectionWorkflow,
             InspectionReportWorkflow]

ACTIVITIES = [
    dataset_activities.prepare_dataset,
    dataset_activities.register_media,
    dataset_activities.assign_images,
    report_activities.create_report,
    dataset_activities.upload_output,
    dataset_activities.upload_runs,
    dataset_activities.finish_dataset,
    inspection_activities.mark_running,
    inspection_activities.probe_media,
    inspection_activities.extract_telemetry,
    tower_activities.detect_towers,
    phase_activities.detect_phases,
    phase_activities.check_circuit_phases,
    phase_activities.persist_circuit_phases,
    earth_peak_activities.detect_earth_peaks,
    earth_peak_activities.assign_earth_peak_directions,
    earth_peak_activities.persist_earth_peaks,
    component_activities.extract_image_telemetry,
    component_activities.detect_components,
    component_activities.persist_components,
    inspection_activities.merge_detections,
    annotation_activities.annotate_video,
    inspection_activities.persist_results,
    inspection_activities.mark_failed,
]


async def run_worker():
    """Fetch whatever files of the models, the knowledge and the report are not on disk,
    load the models, then poll the task queue until cancelled."""
    downloaded = ensure_input_folders(settings.INPUT_DIR, settings.S3_PATH,
                                      settings.AWS_ACCESS_KEY_ID,
                                      settings.AWS_SECRET_ACCESS_KEY,
                                      (settings.MODELS_FOLDER, settings.KNOWLEDGE_FOLDER,
                                       settings.REPORT_FOLDER))
    if downloaded:
        print(f"downloaded from S3: {', '.join(downloaded)}")

    device = resolve_device(settings.INFERENCE_DEVICE)
    print(f"inference device: {device}")
    load_model(settings.TOWER_MODEL_PATH)
    load_model(settings.PHASE_MODEL_PATH)
    print("models loaded")

    client = await Client.connect(settings.TEMPORAL_ADDRESS,
                                  namespace=settings.TEMPORAL_NAMESPACE)
    # Activities are synchronous and run in threads. One at a time: Ultralytics predict
    # is not thread-safe and there is a single accelerator to share.
    with ThreadPoolExecutor(max_workers=2) as executor:
        worker = Worker(client,
                        task_queue=settings.TEMPORAL_TASK_QUEUE,
                        workflows=WORKFLOWS,
                        activities=ACTIVITIES,
                        activity_executor=executor,
                        max_concurrent_activities=1)
        print(f"worker polling {settings.TEMPORAL_TASK_QUEUE} at {settings.TEMPORAL_ADDRESS}")
        await worker.run()
