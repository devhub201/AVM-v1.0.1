# AVM bot in Docker. The bot drives the HOST's LXD through its socket, so this image only needs the
# `lxc` client (built from source below, the LXD snap cannot be installed inside Docker).
# Match LXD_TAG to the host:  lxd --version   (snap "stable" is 5.21.x)
ARG LXD_TAG=lxd-5.21.3

FROM golang:1.23-bookworm AS lxcbuild
ARG LXD_TAG
RUN GOBIN=/out go install github.com/canonical/lxd/lxc@${LXD_TAG}

FROM python:3.12-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends openssh-client procps ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=lxcbuild /out/lxc /usr/local/bin/lxc
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# The code, config.json, vps.db, bot.log and lc_data live in the host folder mounted at /app (see compose file).
ENV LXD_SOCKET=/lxd.sock PYTHONUNBUFFERED=1
CMD ["python", "-u", "avm_bot.py"]
