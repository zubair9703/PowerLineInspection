"""Temporal worker: registers the inspection workflows and their activities.

Started by main.py alongside the API; this module only builds and runs the worker.
"""

from concurrent.futures import ThreadPoolExecutor

from temporalio.client import Client
from temporalio.worker import Worker

import settings
from Activities import (annotation_activities, inspection_activities, phase_activities,
                        tower_activities)
from Inspection.Model.loader import load_model, resolve_device
from Workflows import InspectionWorkflow, PhaseDetectionWorkflow, TowerDetectionWorkflow

WORKFLOWS = [InspectionWorkflow, TowerDetectionWorkflow, PhaseDetectionWorkflow]

ACTIVITIES = [
    inspection_activities.mark_running,
    inspection_activities.probe_video,
    inspection_activities.extract_telemetry,
    tower_activities.detect_towers,
    phase_activities.detect_phases,
    annotation_activities.annotate_video,
    inspection_activities.persist_results,
    inspection_activities.mark_failed,
]


async def run_worker():
    """Load the models, then poll the task queue until cancelled."""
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
