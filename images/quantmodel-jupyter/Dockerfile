# Minimal host for the quantmodel venv.
#
# The venv at /home/leoc619/quantmodel/.v-qm is mounted from the host, not baked
# in — so this image deliberately contains almost nothing. What it MUST provide
# is /usr/bin/python3.12, because that venv records `home = /usr/bin` and
# `executable = /usr/bin/python3.12`; a python at any other path (python:3.12-slim
# puts it in /usr/local) leaves the venv unable to find its base interpreter.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.12 python3.12-venv libpython3.12 \
        ca-certificates tini curl git \
    && rm -rf /var/lib/apt/lists/*

# Match the host uid/gid so files written from a notebook are owned by leoc619
# rather than root — the mount is the real home directory.
RUN groupadd -g 1000 leoc619 || true && \
    useradd -u 1000 -g 1000 -m -s /bin/bash leoc619 || true

USER 1000:1000
WORKDIR /home/leoc619
ENTRYPOINT ["/usr/bin/tini", "--"]
