# Candidate only: native PoB headless execution.
FROM python:3.12-slim-bookworm
ARG POB_REF=v0.25.0
RUN apt-get update && apt-get install -y --no-install-recommends git luajit luarocks liblua5.1-0-dev build-essential ca-certificates && rm -rf /var/lib/apt/lists/*
RUN luarocks --lua-version=5.1 install luautf8 0.1.6-1
RUN git clone --depth 1 --branch "$POB_REF" https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2.git /opt/pob2
RUN pip install --no-cache-dir 'mcp>=1.12,<2'
ENV POB2_PATH=/opt/pob2
WORKDIR /app
COPY server.py bridge.lua ./
CMD ["python", "server.py", "serve"]
