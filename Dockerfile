# NPS Tracker in one container: the web app is built once, then served by the Python app on port 8000.
# Your data (database + downloaded files) lives OUTSIDE the container in ./data, so rebuilding never loses it.

# --- step 1: build the web pages (needs Node only here) ---
FROM node:22-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# --- step 2: the app itself ---
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.5.11 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" NPS_WEB_PREBUILT=1 PYTHONUNBUFFERED=1 TZ=Asia/Kolkata
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY . .
COPY --from=web /app/web/out ./web/out
RUN uv sync --frozen --no-dev
EXPOSE 8000
CMD ["nps", "serve", "--host", "0.0.0.0", "--no-browser"]
