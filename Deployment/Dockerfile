FROM python:3.12-slim

# OpenCV needs these even for headless drawing; ultralytics pins opencv-python, so the
# GUI libraries come along with it. Chromium prints the inspection report to PDF, and the
# DejaVu fonts are what the report is set in.
RUN apt-get update && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 chromium fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app

# CPU wheels by default. Build with
#   --build-arg TORCH_INDEX_URL=https://download.pytorch.org/whl/cu124
# on an NVIDIA host to get a CUDA build instead.
ARG TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu
ENV UV_EXTRA_INDEX_URL=${TORCH_INDEX_URL}

COPY pyproject.toml uv.lock ./
RUN uv sync --no-dev --frozen

COPY . .

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONPATH=/app \
    PYTHONUNBUFFERED=1

CMD ["python", "main.py"]
