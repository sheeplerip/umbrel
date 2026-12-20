FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OFFICE_DATA_DIR=/data
WORKDIR /app
COPY pyproject.toml .
COPY office ./office
RUN pip install --no-cache-dir . && useradd --uid 10001 office && mkdir -p /data/documents /data/backups && chown -R office:office /data
USER office
EXPOSE 8000
CMD ["uvicorn","office.main:app","--host","0.0.0.0","--port","8000"]
