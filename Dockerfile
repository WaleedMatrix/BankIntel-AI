FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1 AS builder
WORKDIR /build
COPY pyproject.toml README.md constraints-linux-py311.txt ./
COPY src/ src/
RUN python -m pip install --no-cache-dir pip==26.3 \
    && python -m pip wheel --no-cache-dir --constraint constraints-linux-py311.txt \
        --build-constraint constraints-linux-py311.txt --wheel-dir /wheels . \
    && python -m venv --without-pip /opt/venv \
    && python -m pip --python /opt/venv install --no-index --find-links=/wheels \
        --constraint constraints-linux-py311.txt bankintel-ai \
    && python -m pip --python /opt/venv check

FROM python:3.11-slim-bookworm@sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1 AS ocr-system
RUN sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr=5.3.0-2 tesseract-ocr-eng=1:4.1.0-2 tesseract-ocr-osd=1:4.1.0-2 \
    && rm -rf /var/lib/apt/lists/*

FROM ocr-system AS runtime
ENV BANKINTEL_TESSERACT=/usr/bin/tesseract BANKINTEL_TESSDATA=/usr/share/tesseract-ocr/5/tessdata
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN /usr/local/bin/python -m pip uninstall -y setuptools pip \
    && groupadd --gid 10001 bankintel \
    && useradd --uid 10001 --gid 10001 --no-create-home bankintel
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY alembic.ini ./
COPY migrations/env.py migrations/script.py.mako migrations/
COPY migrations/versions/*.py migrations/versions/
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "bankintel.main:app", "--host", "0.0.0.0", "--port", "8000"]
