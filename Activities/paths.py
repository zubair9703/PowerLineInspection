"""Where a run's artifacts live, and the input check every activity makes.

Shared by the activity modules so each pass over a clip writes into the same directory
and reports a missing input the same way.
"""

from pathlib import Path

from temporalio.exceptions import ApplicationError

import settings


def run_directory(inspection_id, video_path):
    """Where one run's artifacts live. Created on demand, stable across retries."""
    directory = settings.RUNS_DIR / f"{inspection_id:06d}_{Path(video_path).stem}"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def require_file(path, message):
    if not Path(path).exists():
        raise ApplicationError(f"{message}: {path}", non_retryable=True)
