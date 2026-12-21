FROM node:22-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN VITE_OUTREACH_DATA=real npm run build

FROM python:3.14-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_SETTINGS_MODULE=config.settings_production
WORKDIR /app
COPY backend/requirements*.txt /app/backend/
RUN pip install --no-cache-dir -r backend/requirements-production.txt
COPY backend/ /app/backend/
COPY --from=frontend /build/frontend/dist /app/frontend/dist
# Build-time values are fictitious and never connect to a database.
RUN DJANGO_SECRET_KEY=build-only-placeholder-key-with-more-than-fifty-characters-000000 DB_NAME=build DB_USER=build DB_PASSWORD=build DB_HOST=build-db.example.net DB_PORT=5432 OUTREACH_PUBLIC_BASE_URL=https://build.example.net python backend/manage.py collectstatic --noinput
RUN useradd --create-home --uid 10001 outreach && chown -R outreach:outreach /app
USER outreach
WORKDIR /app/backend
EXPOSE 10000
CMD ["sh","-c","exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-10000} --workers 2 --threads 2 --timeout 120 --error-logfile -"]
