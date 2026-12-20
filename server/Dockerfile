FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OFFICE_DATA_DIR=/data

WORKDIR /app
COPY pyproject.toml .
COPY office ./office
RUN pip install --no-cache-dir . \
    && useradd --uid 10001 --create-home office \
    && mkdir -p /data/documents /data/backups \
    && chown -R office:office /data

USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "office.web:app", "--host", "0.0.0.0", "--port", "8000"]
