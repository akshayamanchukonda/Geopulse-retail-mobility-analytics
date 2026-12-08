"""
Week 4 Day 3 Tests: Complete dbt Orchestration, Failure Callbacks & Airflow Docker Config.

Verifies:
1. Topological dbt node selection (stg_catchment_matches+) and dbt CLI binary resolution.
2. Offline dry-run validation via real `dbt parse` and `dbt ls` (no Snowflake connection/writes).
3. Live-mode `dbt build` invocation, missing-profile/password guards, failure propagation, and secret redaction.
4. Credential-free Airflow `on_task_failure_callback` logging & alert file creation.
5. Updated DAG failure callback wiring, retry settings, `record_pipeline_status`, and `/opt/dbt_venv` Docker setup.
"""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.orchestration.pipeline_tasks import (
    DEFAULT_DBT_SELECT,
    _resolve_dbt_binary,
    _resolve_dbt_selection,
    on_task_failure_callback,
    record_pipeline_status,
    run_dbt_models,
)

DAG_PATH = PROJECT_ROOT / "orchestration" / "airflow" / "dags" / "geopulse_daily_pipeline.py"
AIRFLOW_DIR = PROJECT_ROOT / "orchestration" / "airflow"


def _create_minimal_dbt_project(root: Path, with_packages: bool = True, with_profiles: bool = False) -> Path:
    dbt_dir = root / "dbt_geopulse"
    (dbt_dir / "models" / "marts").mkdir(parents=True, exist_ok=True)
    (dbt_dir / "dbt_project.yml").write_text("name: 'geopulse_mobility'\nversion: '1.0.0'\nprofile: 'geopulse'\n", encoding="utf-8")
    shutil.copy2(PROJECT_ROOT / "dbt_geopulse" / "profiles.yml.example", dbt_dir / "profiles.yml.example")
    (dbt_dir / "models" / "marts" / "mart_hourly_store_visitors.sql").write_text("SELECT 1 AS id\n", encoding="utf-8")
    if with_packages:
        (dbt_dir / "packages.yml").write_text("packages:\n  - package: dbt-labs/dbt_utils\n    version: 1.1.1\n", encoding="utf-8")
        (dbt_dir / "dbt_packages" / "dbt_utils").mkdir(parents=True, exist_ok=True)
    if with_profiles:
        shutil.copy2(dbt_dir / "profiles.yml.example", dbt_dir / "profiles.yml")
    return dbt_dir


class TestWeek4Day3DbtSelectionAndBinary(unittest.TestCase):
    def test_selection_defaults_and_env_override(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEOPULSE_DBT_SELECT", None)
            self.assertEqual(_resolve_dbt_selection(), "stg_catchment_matches+")
            os.environ["GEOPULSE_DBT_SELECT"] = "mart_hourly_store_visitors"
            self.assertEqual(_resolve_dbt_selection(), "mart_hourly_store_visitors")
            self.assertEqual(_resolve_dbt_selection("fct_store_cannibalization"), "fct_store_cannibalization")

    def test_dbt_binary_resolution_prefers_env_override_then_active_env(self):
        with mock.patch.dict(os.environ, {"GEOPULSE_DBT_BIN": "/custom/dbt"}, clear=False):
            self.assertEqual(_resolve_dbt_binary(), "/custom/dbt")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEOPULSE_DBT_BIN", None)
            resolved = _resolve_dbt_binary()
            self.assertTrue(resolved)
            self.assertIn("dbt", resolved.lower())


class TestWeek4Day3DbtExecution(unittest.TestCase):
    def test_dry_run_offline_parse_and_ls_discovers_catchment_and_cannibalization_dag(self):
        result = run_dbt_models(project_root=PROJECT_ROOT, dry_run=True)
        self.assertEqual(result["status"], "DRY_RUN_READY")
        self.assertEqual(result["execution_mode"], "dry_run")
        self.assertEqual(result["select"], DEFAULT_DBT_SELECT)
        self.assertFalse(result["snowflake_connections_opened"])
        self.assertEqual(result["parse_exit_code"], 0)
        self.assertEqual(result["ls_exit_code"], 0)
        self.assertGreaterEqual(result["model_count"], 10)

        selected = set(result["selected_nodes"])
        for expected_model in (
            "stg_catchment_matches",
            "int_device_store_visits",
            "int_store_pair_overlap",
            "mart_hourly_store_visitors",
            "fct_hourly_store_overlap",
            "fct_store_cannibalization",
        ):
            self.assertIn(expected_model, selected)
        for expected_test in (
            "assert_hourly_visitors_non_negative",
            "assert_cannibalization_counts_valid",
            "assert_valid_hourly_overlap",
        ):
            self.assertIn(expected_test, selected)
        # Unrelated raw GPS trajectory branch should remain excluded by stg_catchment_matches+
        self.assertNotIn("stg_gps_pings", selected)

    def test_missing_dbt_packages_and_missing_executable_fail_loudly(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            dbt_dir = _create_minimal_dbt_project(tmp_root, with_packages=True)
            shutil.rmtree(dbt_dir / "dbt_packages")
            with self.assertRaises(FileNotFoundError):
                run_dbt_models(project_root=tmp_root, dry_run=True)

            (dbt_dir / "dbt_packages" / "dbt_utils").mkdir(parents=True, exist_ok=True)
            with mock.patch.dict(os.environ, {"GEOPULSE_DBT_BIN": str(tmp_root / "nonexistent_dbt_bin")}, clear=False):
                with self.assertRaises(FileNotFoundError):
                    run_dbt_models(project_root=tmp_root, dry_run=True)

    def test_live_mode_requires_profiles_yml_and_snowflake_password(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            _create_minimal_dbt_project(tmp_root, with_profiles=False)
            with mock.patch.dict(os.environ, {"SNOWFLAKE_PASSWORD": "dummy_pw"}, clear=False):
                with self.assertRaises(FileNotFoundError):
                    run_dbt_models(project_root=tmp_root, dry_run=False)

            shutil.copy2(tmp_root / "dbt_geopulse" / "profiles.yml.example", tmp_root / "dbt_geopulse" / "profiles.yml")
            with mock.patch.dict(os.environ, {"SNOWFLAKE_PASSWORD": ""}, clear=False):
                with self.assertRaises(RuntimeError):
                    run_dbt_models(project_root=tmp_root, dry_run=False)

    def test_live_mode_executes_dbt_build_and_redacts_secrets_on_failure(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            dbt_dir = _create_minimal_dbt_project(tmp_root, with_profiles=True)
            env_vars = {
                "SNOWFLAKE_PASSWORD": "SuperSecretDbtPassword!99",
                "GEOPULSE_DBT_BIN": "dbt",
            }
            with mock.patch.dict(os.environ, env_vars, clear=False):
                with mock.patch("src.orchestration.pipeline_tasks.subprocess.run") as mock_run:
                    mock_run.return_value = subprocess.CompletedProcess(
                        args=["dbt", "build"],
                        returncode=0,
                        stdout="Completed successfully: PASS=72 ERROR=0",
                        stderr="",
                    )
                    res = run_dbt_models(project_root=tmp_root, dry_run=False)
                    self.assertEqual(res["status"], "EXECUTED")
                    self.assertEqual(res["exit_code"], 0)
                    called_cmd = mock_run.call_args.args[0]
                    self.assertEqual(called_cmd[:4], ["dbt", "build", "--select", "stg_catchment_matches+"])
                    self.assertIn(str(dbt_dir), called_cmd)

                with mock.patch("src.orchestration.pipeline_tasks.subprocess.run") as mock_run:
                    mock_run.return_value = subprocess.CompletedProcess(
                        args=["dbt", "build"],
                        returncode=1,
                        stdout="Database Error: password=SuperSecretDbtPassword!99 rejected",
                        stderr="Snowflake auth failure for SuperSecretDbtPassword!99",
                    )
                    with self.assertRaises(RuntimeError) as ctx:
                        run_dbt_models(project_root=tmp_root, dry_run=False)
                    msg = str(ctx.exception)
                    self.assertNotIn("SuperSecretDbtPassword!99", msg)
                    self.assertIn("***REDACTED***", msg)


class TestWeek4Day3FailureCallbacksAndDAG(unittest.TestCase):
    def test_failure_callback_writes_redacted_alert_and_logs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            context = {
                "dag": types.SimpleNamespace(dag_id="geopulse_daily_pipeline"),
                "task_instance": types.SimpleNamespace(
                    task_id="run_dbt_models",
                    try_number=3,
                    log_url="http://localhost:8080/log?token=secret_tok_123",
                ),
                "dag_run": types.SimpleNamespace(run_id="manual__2026-12-07T00:00:00"),
                "exception": RuntimeError("dbt failed with SNOWFLAKE_PASSWORD=MyTopSecretPw77"),
            }
            with mock.patch.dict(os.environ, {"SNOWFLAKE_PASSWORD": "MyTopSecretPw77"}, clear=False):
                with self.assertLogs("pipeline_tasks", level="ERROR") as log_ctx:
                    payload = on_task_failure_callback(context, project_root=tmp_root)

            self.assertEqual(payload["task_id"], "run_dbt_models")
            self.assertNotIn("MyTopSecretPw77", payload["error"])
            self.assertNotIn("secret_tok_123", payload["log_url"])
            self.assertIn("[GEOPULSE_ALERT]", "\n".join(log_ctx.output))

            alert_files = list((tmp_root / "logs" / "airflow_alerts").glob("*.json"))
            self.assertEqual(len(alert_files), 1)
            written = json.loads(alert_files[0].read_text(encoding="utf-8"))
            self.assertEqual(written["alert_type"], "AIRFLOW_TASK_FAILURE")
            self.assertNotIn("MyTopSecretPw77", written["error"])

    def test_record_pipeline_status_propagates_dbt_failure(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            with self.assertRaises(RuntimeError):
                record_pipeline_status(
                    project_root=tmp_root,
                    run_id="test_dbt_fail",
                    upstream_statuses={
                        "validate_input_data": "success",
                        "run_pyspark_sedona": "success",
                        "validate_processed_data": "success",
                        "load_to_snowflake": "success",
                        "run_dbt_models": "failed",
                    },
                )
            status_file = tmp_root / "logs" / "airflow_pipeline_status" / "test_dbt_fail.json"
            payload = json.loads(status_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["overall_status"], "FAILED")
            self.assertEqual(payload["failed_tasks"], ["run_dbt_models"])

    def test_dag_binds_failure_callback_retries_and_six_tasks(self):
        recorded_edges = []
        created_tasks = {}

        class _StubDAG:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class _StubPythonOperator:
            def __init__(self, task_id, python_callable, trigger_rule=None, **_):
                self.task_id = task_id
                self.python_callable = python_callable
                self.trigger_rule = trigger_rule
                created_tasks[task_id] = self

            def __rshift__(self, other):
                recorded_edges.append((self.task_id, other.task_id))
                return other

        airflow_mod = types.ModuleType("airflow")
        airflow_mod.DAG = _StubDAG
        operators_mod = types.ModuleType("airflow.operators")
        python_op_mod = types.ModuleType("airflow.operators.python")
        python_op_mod.PythonOperator = _StubPythonOperator
        utils_mod = types.ModuleType("airflow.utils")
        trigger_mod = types.ModuleType("airflow.utils.trigger_rule")
        trigger_mod.TriggerRule = types.SimpleNamespace(ALL_DONE="all_done")

        stub_modules = {
            "airflow": airflow_mod,
            "airflow.operators": operators_mod,
            "airflow.operators.python": python_op_mod,
            "airflow.utils": utils_mod,
            "airflow.utils.trigger_rule": trigger_mod,
        }
        with mock.patch.dict(sys.modules, stub_modules):
            spec = importlib.util.spec_from_file_location("test_geopulse_dag_day3", str(DAG_PATH))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

        self.assertIs(mod.DEFAULT_ARGS["on_failure_callback"], on_task_failure_callback)
        self.assertIs(mod.dag.kwargs["on_failure_callback"], on_task_failure_callback)
        self.assertEqual(mod.DEFAULT_ARGS["retries"], 2)
        self.assertEqual(len(created_tasks), 6)
        self.assertEqual(
            recorded_edges,
            [
                ("validate_input_data", "run_pyspark_sedona"),
                ("run_pyspark_sedona", "validate_processed_data"),
                ("validate_processed_data", "load_to_snowflake"),
                ("load_to_snowflake", "run_dbt_models"),
                ("run_dbt_models", "record_pipeline_status"),
            ],
        )

    def test_docker_files_configure_isolated_dbt_venv_safely(self):
        dockerfile = (AIRFLOW_DIR / "Dockerfile").read_text(encoding="utf-8")
        compose = (AIRFLOW_DIR / "docker-compose.yaml").read_text(encoding="utf-8")

        self.assertIn("/opt/dbt_venv", dockerfile)
        self.assertIn("dbt-snowflake==1.12.6", dockerfile)
        self.assertIn("GEOPULSE_DBT_BIN=/opt/dbt_venv/bin/dbt", dockerfile)
        self.assertIn("GEOPULSE_DBT_BIN: /opt/dbt_venv/bin/dbt", compose)
        self.assertIn("GEOPULSE_DBT_SELECT: ${GEOPULSE_DBT_SELECT:-stg_catchment_matches+}", compose)


if __name__ == "__main__":
    unittest.main()
