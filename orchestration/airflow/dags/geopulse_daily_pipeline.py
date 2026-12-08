"""
GeoPulse Daily Geospatial Pipeline DAG (Week 4 Day 1–3).
Orchestrates input validation, PySpark/Apache Sedona spatial processing, processed
output verification, idempotent Snowflake RAW loading, topological dbt model/test
execution, failure alert callbacks, and run status recording.
"""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.utils.trigger_rule import TriggerRule

# Ensure repository root is importable both in Docker (/opt/geopulse) and local runs
_DEFAULT_ROOT = Path(os.getenv("GEOPULSE_PROJECT_ROOT") or Path(__file__).resolve().parents[3])
if str(_DEFAULT_ROOT) not in sys.path:
    sys.path.insert(0, str(_DEFAULT_ROOT))

from src.orchestration.pipeline_tasks import (  # noqa: E402
    load_to_snowflake,
    on_task_failure_callback,
    record_pipeline_status,
    run_dbt_models,
    run_pyspark_sedona,
    validate_input_data,
    validate_processed_data,
)


DEFAULT_ARGS = {
    "owner": "geopulse-data-engineering",
    "depends_on_past": False,
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "execution_timeout": timedelta(minutes=30),
    "on_failure_callback": on_task_failure_callback,
}


with DAG(
    dag_id="geopulse_daily_pipeline",
    description="Daily orchestration for GeoPulse GPS validation, PySpark/Sedona spatial joins, Snowflake ingestion, and dbt models.",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2026, 11, 12, tzinfo=timezone.utc),
    schedule="@daily",
    catchup=False,
    max_active_runs=1,
    on_failure_callback=on_task_failure_callback,
    tags=["geopulse", "geospatial", "pyspark", "sedona", "snowflake", "dbt", "daily"],
) as dag:
    t_validate_input = PythonOperator(
        task_id="validate_input_data",
        python_callable=validate_input_data,
    )

    t_run_sedona = PythonOperator(
        task_id="run_pyspark_sedona",
        python_callable=run_pyspark_sedona,
    )

    t_validate_processed = PythonOperator(
        task_id="validate_processed_data",
        python_callable=validate_processed_data,
    )

    t_load_snowflake = PythonOperator(
        task_id="load_to_snowflake",
        python_callable=load_to_snowflake,
    )

    t_run_dbt = PythonOperator(
        task_id="run_dbt_models",
        python_callable=run_dbt_models,
    )

    t_record_status = PythonOperator(
        task_id="record_pipeline_status",
        python_callable=record_pipeline_status,
        trigger_rule=TriggerRule.ALL_DONE,
    )

    t_validate_input >> t_run_sedona >> t_validate_processed >> t_load_snowflake >> t_run_dbt >> t_record_status
