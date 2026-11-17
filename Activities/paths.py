"""Where a run's artifacts live, and the input check every activity makes.

Shared by the activity modules so each pass over a media file writes into the same directory
and reports a missing input the same way.
"""

from pathlib import Path

from temporalio.exceptions import ApplicationError

import settings


def run_path(media_id, media_path):
    """Where one run's artifacts live, whether or not the run has written any yet."""
    return settings.RUNS_DIR / f"{media_id:06d}_{Path(media_path).stem}"


def run_directory(media_id, media_path):
    """Where one run's artifacts live. Created on demand, stable across retries."""
    directory = run_path(media_id, media_path)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def require_file(path, message):
    if not Path(path).exists():
        raise ApplicationError(f"{message}: {path}", non_retryable=True)
