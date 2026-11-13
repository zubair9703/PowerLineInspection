"""Environment checks for a local run: Temporal, Postgres, models and device.

Run before starting the worker to get one pass/fail line per prerequisite instead of a
stack trace halfway through an inspection.
"""

import socket
import sys
import tempfile
from pathlib import Path

import settings

RESULTS = []


def record(name, ok, detail):
    RESULTS.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")


def check_temporal():
    host, _, port = settings.TEMPORAL_ADDRESS.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=3):
            record("temporal", True, f"reachable at {settings.TEMPORAL_ADDRESS}")
    except OSError as exc:
        record("temporal", False, f"{settings.TEMPORAL_ADDRESS}: {exc}")


def check_postgres():
    from sqlalchemy import text

    from Database import Models    # noqa: F401 -- importing registers every table
    from Database.base import Base
    from Database.session import engine
    try:
        with engine.connect() as connection:
            db, user = connection.execute(
                text("select current_database(), current_user")).one()
            tables = connection.execute(text(
                "select tablename from pg_tables where schemaname='public'")).scalars().all()
        missing = set(Base.metadata.tables) - set(tables)
        if missing:
            record("postgres", False,
                   f"connected as {user}@{db}, missing tables: {sorted(missing)}"
                   " -- run: alembic upgrade head")
        else:
            record("postgres", True,
                   f"{user}@{db} with all {len(Base.metadata.tables)} tables present")
    except Exception as exc:
        record("postgres", False, f"{settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}: {exc}")


def check_models():
    for label, path in (("tower model", settings.TOWER_MODEL_PATH),
                        ("phase model", settings.PHASE_MODEL_PATH)):
        if Path(path).exists():
            record(label, True, f"{path} ({Path(path).stat().st_size / 1e6:.1f} MB)")
        else:
            record(label, False, f"missing: {path}")


def check_device():
    import torch

    from Inspection.Model.loader import resolve_device
    device = resolve_device(settings.INFERENCE_DEVICE)
    detail = (f"INFERENCE_DEVICE={settings.INFERENCE_DEVICE} -> {device}"
              f" (cuda={torch.cuda.is_available()}, mps={torch.backends.mps.is_available()})")
    record("inference device", True, detail)


def check_video_writer():
    """A writer that cannot open produces an empty output file and no error until the end."""
    import cv2
    import numpy as np
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "probe.mp4"
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30.0, (64, 64))
        if not writer.isOpened():
            record("video writer", False, "cannot open an mp4v writer")
            return
        writer.write(np.zeros((64, 64, 3), np.uint8))
        writer.release()
        record("video writer", path.stat().st_size > 0,
               f"mp4v writer produced {path.stat().st_size} bytes")


def main():
    check_temporal()
    check_postgres()
    check_models()
    check_device()
    check_video_writer()
    failed = [name for name, ok, _ in RESULTS if not ok]
    print()
    print(f"{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed"
          + (f", failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
