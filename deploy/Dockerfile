ARG NODE_IMAGE=node:20-slim@sha256:2cf067cfed83d5ea958367df9f966191a942351a2df77d6f0193e162b5febfc0
ARG PYTHON_IMAGE=python:3.13-slim@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534
FROM ${NODE_IMAGE} AS frontend
WORKDIR /frontend
COPY web/frontend/package.json web/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/frontend/ ./
RUN npm run build

FROM ${PYTHON_IMAGE} AS runtime
ARG PIP_INDEX_URL=https://pypi.org/simple
ENV PIP_INDEX_URL=${PIP_INDEX_URL}
WORKDIR /app
COPY requirements.lock.txt ./
RUN python -m pip install --no-cache-dir -r requirements.lock.txt
COPY osw ./osw
COPY orchestrator ./orchestrator
COPY adapters ./adapters
COPY agents ./agents
COPY ci ./ci
COPY web/backend ./web/backend
COPY pdk_configs ./pdk_configs
COPY deploy ./deploy
COPY --from=frontend /frontend/dist ./web/frontend/dist
ENV PYTHONPATH=/app
ENV OSW_EVIDENCE_DIR=/app/evidence
ENV OSW_OFFLINE_MODE=1
ENV OSW_PROFILE=production
EXPOSE 8000
CMD ["uvicorn", "web.backend.app:app", "--host", "0.0.0.0", "--port", "8000"]
