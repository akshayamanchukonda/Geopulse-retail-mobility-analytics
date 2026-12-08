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

## dbt Orchestration & Failure Alerts (Week 4 Day 3)
- The Airflow image provisions `dbt-snowflake` inside an isolated virtualenv at `/opt/dbt_venv` (`GEOPULSE_DBT_BIN=/opt/dbt_venv/bin/dbt`) to keep Apache Airflow `2.10.5` (`pyspark==3.5.4`) constraints conflict-free.
- `run_dbt_models` uses topological node selection (`GEOPULSE_DBT_SELECT=stg_catchment_matches+` by default):
  - **Dry-run (`GEOPULSE_EXECUTION_MODE=dry_run`):** validates `dbt_geopulse` offline via `dbt parse` and `dbt ls --select stg_catchment_matches+` using a temporary profile copy when `profiles.yml` is absent (zero Snowflake connections).
  - **Live (`GEOPULSE_EXECUTION_MODE=live`):** requires external `SNOWFLAKE_PASSWORD` and `dbt_geopulse/profiles.yml` and executes `dbt build --select stg_catchment_matches+`.
- Task failures invoke `on_task_failure_callback`, writing redacted alert payloads under gitignored `logs/airflow_alerts/`.

## Stop Airflow
```bash
cd orchestration/airflow
docker compose down
```
