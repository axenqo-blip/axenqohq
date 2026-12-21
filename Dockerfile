# AXENQO server image. Standard library only: no packages to install.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    AXENQO_HOST=0.0.0.0 \
    AXENQO_TRUST_PROXY=1 \
    AXENQO_NO_BROWSER=1

WORKDIR /app
COPY server.py accounts.py ./
COPY axenqo ./axenqo
COPY web ./web

# The database lives on the mounted volume (set AXENQO_DATA_DIR to its mount path). Nothing secret is baked into the image.
# The process runs as root inside the container because Railway mounts volumes as root.
CMD ["python", "-I", "-B", "server.py"]
