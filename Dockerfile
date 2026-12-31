# Step 1: build the React screen
FROM node:22-slim AS screen
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Step 2: the Python API, which also serves the built screen
FROM python:3.12-slim
WORKDIR /srv/backend
ENV PYTHONUNBUFFERED=1 DATA_DIR=/tmp/data
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY --from=screen /src/dist /srv/frontend/dist
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
