# GeoPulse Local Apache Airflow Setup

## Prerequisites
- **Recommended Runtime:** Docker Desktop (with WSL2 backend) or Linux / WSL2 Ubuntu (Airflow 2.10.5 services depend on POSIX `pwd`/`fcntl`/`gunicorn` and cannot start the webserver/scheduler natively on Win32).
- Never install `apache-airflow` inside the main GeoPulse Windows `.venv`.

## Build & Start Airflow (Docker Compose)
```bash
cd orchestration/airflow
cp .env.example .env
# Populate _AIRFLOW_WWW_USER_PASSWORD and AIRFLOW__CORE__FERNET_KEY in .env
docker compose build
docker compose up -d airflow-init
docker compose up -d
```

- **Web UI:** `http://localhost:8080`
- **Verify DAG Discovery:** `docker compose exec airflow-webserver airflow dags list`
- **Verify Pipeline Tasks (`6` tasks):** `docker compose exec airflow-webserver airflow tasks list geopulse_daily_pipeline`
- **Trigger Safe Dry-Run:** `docker compose exec airflow-webserver airflow dags test geopulse_daily_pipeline 2026-11-12`

## Stop Airflow
```bash
cd orchestration/airflow
docker compose down
```
