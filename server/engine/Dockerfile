FROM python:3.12-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_IMPLICIT_TOKEN=1 HF_HUB_DISABLE_XET=1 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /build/
RUN pip install --no-cache-dir --only-binary=:all: -r /build/requirements.txt
COPY models.py /build/
RUN python /build/models.py

FROM runtime
ENV HF_HUB_OFFLINE=1 HF_HOME=/models
WORKDIR /engine
COPY desktop/ ./
COPY *.py ./
RUN chmod -R a+rX /engine && python prepare.py && python -m py_compile *.py
CMD ["python", "service.py"]
