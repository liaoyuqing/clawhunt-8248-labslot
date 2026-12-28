# LabSlot reference build: apply the reference solution to starter, build the
# React frontend with Node 22, then run FastAPI on Python 3.12.
FROM node:22-alpine AS frontend-build
RUN apk add --no-cache git
WORKDIR /src
COPY starter /src/app
COPY reference/solution.patch /tmp/solution.patch
RUN cd /src/app && git apply --whitespace=nowarn /tmp/solution.patch
RUN cd /src/app/frontend && npm ci --no-audit --no-fund && npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    LABSLOT_STATIC_DIR=/app/frontend/dist
WORKDIR /app
COPY starter/backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt
COPY --from=frontend-build /src/app/backend /app/backend
COPY --from=frontend-build /src/app/frontend/dist /app/frontend/dist
COPY scripts/container_start.py /app/container_start.py
EXPOSE 8000
CMD ["python", "/app/container_start.py"]
