# Obraz do testów automatycznych modułów w Pythonie (backend, sync, sensors).
# Budowany z katalogu webapp/health-monitor:  docker compose run --rm tests
FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt req-backend.txt
COPY sync/requirements.txt req-sync.txt
COPY sensors/requirements.txt req-sensors.txt
COPY tests/requirements.txt req-tests.txt
RUN pip install --no-cache-dir -r req-backend.txt -r req-sync.txt -r req-sensors.txt -r req-tests.txt
COPY pytest.ini .
COPY backend backend
COPY sync sync
COPY sensors sensors
CMD ["pytest"]
