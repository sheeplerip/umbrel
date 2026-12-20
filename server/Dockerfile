FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OFFICE_DATA_DIR=/data

RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-nld tesseract-ocr-eng poppler-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml .
COPY office ./office
COPY entrypoint.py /usr/local/bin/office-entrypoint.py
RUN pip install --no-cache-dir . \
    && groupadd --gid 10001 office \
    && useradd --uid 10001 --gid 10001 --create-home office \
    && mkdir -p /data/documents /data/backups \
    && chown -R 10001:10001 /data

EXPOSE 8000
ENTRYPOINT ["python", "/usr/local/bin/office-entrypoint.py"]
CMD ["uvicorn", "office.web:app", "--host", "0.0.0.0", "--port", "8000"]
