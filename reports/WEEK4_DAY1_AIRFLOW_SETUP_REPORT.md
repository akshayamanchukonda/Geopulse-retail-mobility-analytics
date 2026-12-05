# GeoPulse Retail Mobility Analytics — Week 4 Day 1
## Apache Airflow Local Setup & Initial Daily Pipeline DAG Report

## 1. Environment & Infrastructure Audit

| Component | Verified State |
|---|---|
| **Repository & Base `HEAD`** | `main` at `ec3a3e7` (`feat: harden Snowflake connectivity and dashboard request handling`) |
| **Preserved Uncommitted Files** | `reports/WEEK3_DAY4_GIT_COMMIT_REPORT.md` preserved untracked; pre-commit safety backup created at `backups/week4_day1_commit_20261205_202306/` *(earlier audit backup: `backups/week4_day1_20261203_210424/`)* |
| **Container Runtime & Database** | **Docker Desktop** engine running; **`postgres:15-alpine`** container (`airflow-postgres-1`) initialized and `healthy` on port `5432` |
| **Airflow Stack & Version** | **`apache/airflow:2.10.5-python3.11`** running via `orchestration/airflow/docker-compose.yaml` (`LocalExecutor`) |
| **Metadata DB & Admin Init** | `airflow-init` completed `airflow db migrate` against PostgreSQL 15 and created admin user (`geopulse_admin`) |
| **Project Python Environment (`.venv`)** | `Python 3.11.9`, `pyspark 3.5.1`, `apache-sedona 1.9.1`, `dbt-core 1.13.0b1`, `dbt-snowflake 1.12.5`, `snowflake-connector-python 5.2.0` |
| **dbt Configuration** | `dbt_geopulse/dbt_project.yml` (`profile: geopulse`), `profiles.yml.example`, `10` SQL models under `models/` |

---

## 2. Airflow Setup & Isolation Architecture

- **Pinned Image & Version:** `apache/airflow:2.10.5-python3.11` paired with `postgres:15-alpine`.
- **Dependency Isolation:** Installing `apache-airflow` into the repository `.venv` causes dependency conflicts (Flask, SQLAlchemy, Protobuf, OpenTelemetry) with PySpark, Sedona, and dbt. Running Airflow inside `orchestration/airflow/docker-compose.yaml` isolates the scheduler, webserver (`http://localhost:8080`), and PostgreSQL metadata database from host `.venv` dependencies and resolves Windows Win32 `pwd`/`fcntl` daemon limitations cleanly.
- **Namespace Protection:** Placing Airflow files under `orchestration/airflow/` rather than a top-level `airflow/` folder avoids Python namespace shadowing of `import airflow`.
- **External Secrets Hygiene:** Runtime credentials (`_AIRFLOW_WWW_USER_PASSWORD`, `AIRFLOW__CORE__FERNET_KEY`, optional Snowflake settings) reside exclusively in gitignored `orchestration/airflow/.env` (verified ignored by `.gitignore:22`) modeled after `orchestration/airflow/.env.example`.

---

## 3. Files Created / Included for Week 4 Day 1

- `src/orchestration/__init__.py` — Orchestration package marker
- `src/orchestration/pipeline_tasks.py` — Modular task callables wrapping existing scripts (`GPSDataValidator`, `spark_processor.py`, `catchment_join_processor.py`, `dbt_geopulse/`, and status JSON logger) with `dry_run` safety defaults
- `orchestration/airflow/dags/geopulse_daily_pipeline.py` — Initial `geopulse_daily_pipeline` Airflow DAG
- `orchestration/airflow/docker-compose.yaml` — Isolated Airflow `2.10.5-python3.11` + PostgreSQL 15 stack (`LocalExecutor`, web UI port `8080`, `env_file: .env`)
- `orchestration/airflow/.env.example` — Template for non-committed runtime config (`GEOPULSE_EXECUTION_MODE=dry_run`)
- `orchestration/airflow/README.md` — Startup, verification, and shutdown commands
- `tests/test_week4_day1_airflow.py` — Day 1 AST, DAG structure, Compose hygiene, dry-run pipeline execution, and failure-recording tests
- `reports/WEEK4_DAY1_AIRFLOW_SETUP_REPORT.md` — This report

---

## 4. DAG Architecture & Dry-Run Configuration

- **DAG ID:** `geopulse_daily_pipeline`
- **Schedule:** `@daily` (`start_date=2026-11-12 UTC`, `catchup=False`, `max_active_runs=1`)
- **Default Args:** `owner="geopulse-data-engineering"`, `retries=2`, `retry_delay=5m`, `execution_timeout=30m`
- **Configured Execution Mode:** `GEOPULSE_EXECUTION_MODE=dry_run`

```text
validate_input_data
        │
        ▼
run_pyspark_sedona        (dry_run: py_compile verification of spark_processor.py & catchment_join_processor.py)
        │
        ▼
validate_processed_data   (verifies store_catchments_500m.geojson, gps_catchment_matches.csv, reference_hourly_visitors.csv)
        │
        ▼
run_dbt_models            (dry_run: verifies dbt_geopulse/ config & SQL model files without Snowflake writes)
        │
        ▼
record_pipeline_status    (TriggerRule.ALL_DONE; writes JSON run summary to gitignored logs/airflow_pipeline_status/)
```

> **Dry-Run vs. Live Execution Distinction:** All Week 4 Day 1 container runs executed strictly with `GEOPULSE_EXECUTION_MODE=dry_run`. This verifies DAG discovery, scheduling, task dependency ordering, input/processed artifact checks, Python syntax checks (`py_compile`), dbt configuration discovery, XCom/metadata persistence in PostgreSQL 15, and status logging. **Actual live PySpark/Apache Sedona batch execution and live `dbt run` / `dbt test` writes against Snowflake were NOT executed as part of Day 1.**

---

## 5. Docker, Airflow & Automated Test Verification Results

### 5.1 Live Docker Compose & Airflow Service Health
- **`docker compose -f orchestration/airflow/docker-compose.yaml ps` (`exit 0`):**
  - `airflow-postgres-1` (`postgres:15-alpine`): **Up (healthy)** (`5432/tcp`)
  - `airflow-airflow-webserver-1` (`apache/airflow:2.10.5-python3.11`): **Up (healthy)** (`0.0.0.0:8080->8080/tcp`)
  - `airflow-airflow-scheduler-1` (`apache/airflow:2.10.5-python3.11`): **Up (healthy)** (`8080/tcp`)
- **Web UI Health Endpoint (`http://localhost:8080/health`):** `metadatabase.status = "healthy"`, `scheduler.status = "healthy"` (UI accessible at `http://localhost:8080`).
- **DAG Discovery & Import Check (`airflow-scheduler`):**
  - `airflow dags list`: `geopulse_daily_pipeline` discovered (`/opt/airflow/dags/geopulse_daily_pipeline.py`, `is_paused=False`).
  - `airflow dags list-import-errors`: `No data found` (`0` import errors).

### 5.2 Executed DAG Run & Five-Task Dry-Run Results
Both scheduled and manually triggered dry-run DAG runs completed cleanly with all five tasks green in the Airflow Grid view and recorded under gitignored `logs/airflow_pipeline_status/`:

- **Verified Manual Dry-Run (`manual__2026-12-05T14:50:39.013566+00:00`):** `overall_status = "SUCCESS"`, `execution_mode = "dry_run"`, `failed_tasks = []`
  1. `validate_input_data` — `success` (`14:51:05` – `14:51:08 UTC`)
  2. `run_pyspark_sedona` — `success` (`14:51:10` – `14:51:11 UTC`)
  3. `validate_processed_data` — `success` (`14:51:12` – `14:51:13 UTC`)
  4. `run_dbt_models` — `success` (`14:51:15` – `14:51:15 UTC`)
  5. `record_pipeline_status` — `success` (`14:51:16` – `14:51:17 UTC`)
- **Verified Scheduled Dry-Run (`scheduled__2026-12-04T00:00:00+00:00`):** `overall_status = "SUCCESS"`, all 5 tasks `success` (`14:50:40` – `14:51:02 UTC`).

### 5.3 Python Unit, Regression & Hygiene Checks
- **Week 4 Day 1 + Regression Suite** (`test_week4_day1_airflow.py`, `test_dbt_structure.py`, `test_gps_validation.py`, `test_hourly_visitor_analytics.py`, `test_week3_cannibalization.py`, `test_week3_day2_api.py`, `test_week3_day3_api.py`, `test_week3_day4_snowflake_filters.py`): **73 / 73 tests passed (`OK`, `exit 0`)**, including all 6 Week 4 Day 1 orchestration tests.
- **`.env` Git-Ignore Verification** (`git check-ignore -v orchestration/airflow/.env`): Confirmed ignored by `.gitignore:22:.env`.
- **`git diff --check` & Secret Scan:** Clean (`0` whitespace issues, `0` exposed credentials, passwords, or Fernet keys).

---

## 6. Start / Stop Reference (Docker Compose)

1. Ensure `orchestration/airflow/.env` exists locally (copied from `.env.example`, never committed).
2. Initialize & start:
   ```bash
   cd orchestration/airflow
   docker compose up -d airflow-init
   docker compose up -d
   ```
3. Stop cleanly when needed:
   ```bash
   cd orchestration/airflow
   docker compose down
   ```

---

## 7. Remaining Limitations (Expected for Day 1 Scope)
- **Live Processing Not Yet Executed via Airflow:** Switching `GEOPULSE_EXECUTION_MODE=live` requires installing Java/PySpark/Sedona and dbt-snowflake inside the worker container runtime (or triggering an external runner) plus supplying Snowflake credentials in `.env`; this is deferred beyond Day 1's dry-run orchestration milestone.
- **Local Secret State:** `orchestration/airflow/.env` contains local-only runtime configuration and remains untracked and ignored by Git.
