# The taOS image-edit service in its own container (#4491 part 2).
# Built by scripts/install-image-edit.sh from the taOS checkout; the image
# carries only the service and its pinned dependencies (no torch).
FROM python:3.12-slim

WORKDIR /srv/image-edit

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY image_edit ./image_edit

# Inside the container the service binds 0.0.0.0 so the published port can
# reach it; the explicit flag is the part-2 decision recorded in
# image_edit/config.py. The installer publishes the port on the host's
# loopback only, so the service is never reachable from the network.
ENV TAOS_IMAGE_EDIT_HOST=0.0.0.0 \
    TAOS_IMAGE_EDIT_ALLOW_NON_LOOPBACK=1 \
    TAOS_IMAGE_EDIT_PORT=30910 \
    TAOS_IMAGE_EDIT_MODEL_DIR=/models

VOLUME ["/models"]
EXPOSE 30910

CMD ["python", "-m", "image_edit"]
