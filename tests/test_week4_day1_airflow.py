"""
Week 4 Day 1 Apache Airflow & Orchestration Tests for GeoPulse.
Verifies the DAG syntax, task definitions, dependencies, daily schedule, retry settings,
external credential safeguards, and safe dry-run execution of all pipeline tasks
without modifying Week 1-3 datasets or running production Snowflake writes.
"""

import ast
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.orchestration.pipeline_tasks import (
    is_dry_run_mode,
    record_pipeline_status,
    run_dbt_models,
    run_pyspark_sedona,
    validate_input_data,
    validate_processed_data,
)


DAG_PATH = PROJECT_ROOT / "orchestration" / "airflow" / "dags" / "geopulse_daily_pipeline.py"
COMPOSE_PATH = PROJECT_ROOT / "orchestration" / "airflow" / "docker-compose.yaml"
ENV_EXAMPLE_PATH = PROJECT_ROOT / "orchestration" / "airflow" / ".env.example"


class TestAirflowDAGDefinition(unittest.TestCase):
    def test_airflow_artifacts_and_no_namespace_shadowing(self):
        self.assertTrue(DAG_PATH.exists(), f"Missing DAG file: {DAG_PATH}")
        self.assertTrue(COMPOSE_PATH.exists(), f"Missing Docker Compose file: {COMPOSE_PATH}")
        self.assertTrue(ENV_EXAMPLE_PATH.exists(), f"Missing Airflow .env.example: {ENV_EXAMPLE_PATH}")
        # Ensure no top-level 'airflow/' directory shadows real `import airflow`
        self.assertFalse((PROJECT_ROOT / "airflow").exists())

    def test_dag_ast_structure_schedule_retries_and_dependencies(self):
        source = DAG_PATH.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(DAG_PATH))
        self.assertIsNotNone(tree)

        self.assertIn('dag_id="geopulse_daily_pipeline"', source)
        self.assertIn('schedule="@daily"', source)
        self.assertIn("catchup=False", source)
        self.assertIn('"retries": 2', source)
        self.assertIn("execution_timeout", source)
        self.assertIn("TriggerRule.ALL_DONE", source)

        expected_tasks = [
            "validate_input_data",
            "run_pyspark_sedona",
            "validate_processed_data",
            "load_to_snowflake",
            "run_dbt_models",
            "record_pipeline_status",
        ]
        for task_id in expected_tasks:
            self.assertIn(f'task_id="{task_id}"', source)

        self.assertIn(
            "t_validate_input >> t_run_sedona >> t_validate_processed >> t_load_snowflake >> t_run_dbt >> t_record_status",
            source,
        )

    def test_docker_compose_uses_pinned_airflow_and_external_secrets(self):
        compose_text = COMPOSE_PATH.read_text(encoding="utf-8")
        self.assertIn("apache/airflow:2.10.5-python3.11", compose_text)
        self.assertIn("env_file:", compose_text)
        self.assertIn("GEOPULSE_EXECUTION_MODE: ${GEOPULSE_EXECUTION_MODE:-dry_run}", compose_text)
        # Ensure real credentials are never hardcoded
        self.assertNotIn("SNOWFLAKE_PASSWORD: \"", compose_text)


class TestPipelineTaskCallablesSafeExecution(unittest.TestCase):
    def test_dry_run_default_is_safe(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEOPULSE_EXECUTION_MODE", None)
            self.assertTrue(is_dry_run_mode())
        self.assertFalse(is_dry_run_mode(dry_run=False))

    def test_end_to_end_safe_dry_run_pipeline_sequence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_logs_root = Path(tmpdir)
            (tmp_logs_root / "logs").mkdir(parents=True, exist_ok=True)

            r1 = validate_input_data(project_root=PROJECT_ROOT)
            self.assertEqual(r1["status"], "PASS")
            self.assertGreater(r1["valid_records"], 0)

            r2 = run_pyspark_sedona(project_root=PROJECT_ROOT, dry_run=True)
            self.assertEqual(r2["status"], "DRY_RUN_READY")
            self.assertGreaterEqual(len(r2["scripts_verified"]), 2)

            r3 = validate_processed_data(project_root=PROJECT_ROOT)
            self.assertEqual(r3["status"], "PASS")
            self.assertGreaterEqual(r3["catchment_feature_count"], 10)
            self.assertGreater(r3["hourly_visitor_rows"], 0)

            r4 = run_dbt_models(project_root=PROJECT_ROOT, dry_run=True)
            self.assertEqual(r4["status"], "DRY_RUN_READY")
            self.assertGreaterEqual(r4["model_count"], 8)

            # Record status into temporary root so repo logs aren't cluttered during unittest
            r5 = record_pipeline_status(
                project_root=tmp_logs_root,
                run_id="test_day1_dry_run",
                upstream_statuses={
                    "validate_input_data": "success",
                    "run_pyspark_sedona": "success",
                    "validate_processed_data": "success",
                    "run_dbt_models": "success",
                },
            )
            self.assertEqual(r5["overall_status"], "SUCCESS")
            status_file = tmp_logs_root / "logs" / "airflow_pipeline_status" / "test_day1_dry_run.json"
            self.assertTrue(status_file.exists())
            parsed = json.loads(status_file.read_text(encoding="utf-8"))
            self.assertEqual(parsed["dag_id"], "geopulse_daily_pipeline")

    def test_record_pipeline_status_flags_upstream_failure(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_logs_root = Path(tmpdir)
            with self.assertRaises(RuntimeError):
                record_pipeline_status(
                    project_root=tmp_logs_root,
                    run_id="test_failed_run",
                    upstream_statuses={
                        "validate_input_data": "success",
                        "run_pyspark_sedona": "failed",
                    },
                )
            failed_file = tmp_logs_root / "logs" / "airflow_pipeline_status" / "test_failed_run.json"
            self.assertTrue(failed_file.exists())
            self.assertEqual(json.loads(failed_file.read_text(encoding="utf-8"))["overall_status"], "FAILED")


if __name__ == "__main__":
    unittest.main()
