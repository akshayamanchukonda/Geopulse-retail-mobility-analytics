"""
Week 4 Day 2 Tests: PySpark/Sedona Orchestration & Controlled Snowflake Loading.

Covers:
1. Input & processed output validation guards (missing files, empty files, invalid schemas/coords).
2. PySpark/Sedona task execution in safe dry-run mode and mocked/isolated live failure handling.
3. SnowflakeCatchmentLoader dry-run SQL planning (zero Snowflake connections/writes).
4. SnowflakeCatchmentLoader live MERGE idempotency, validation abort, secret redaction, and warehouse suspend.
5. Updated 6-task Airflow DAG structure & reproducible Docker configuration.
"""

import csv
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

from src.loader.snowflake_loader import (
    REQUIRED_CATCHMENT_MATCH_COLUMNS,
    SnowflakeCatchmentLoader,
    load_catchment_matches_to_snowflake,
    validate_catchment_matches_csv,
)
from src.orchestration.pipeline_tasks import (
    load_to_snowflake,
    record_pipeline_status,
    run_dbt_models,
    run_pyspark_sedona,
    validate_input_data,
    validate_processed_data,
)


def _write_valid_matches_csv(path: Path, rows: int = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=REQUIRED_CATCHMENT_MATCH_COLUMNS)
        writer.writeheader()
        for idx in range(rows):
            writer.writerow(
                {
                    "DeviceID": f"DEV_TEST_{idx:03d}",
                    "Timestamp": "2026-11-12 10:00:00",
                    "Lat": "40.750800",
                    "Long": "-73.989200",
                    "HorizontalAccuracy": "5.0",
                    "Speed_mps": "1.1",
                    "CalculatedSpeed_mps": "1.1",
                    "StepDistanceMeters": "12.0",
                    "MovementState": "DWELLING",
                    "NearestPOI": "POI_MACYS_01",
                    "DwellTimeSec": "120",
                    "PingSequence": str(idx + 1),
                    "matched_poi_id": "POI_MACYS_01",
                    "matched_poi_name": "Macy's Herald Square",
                    "matched_poi_category": "Department Store",
                    "store_geofence_radius_meters": "45.0",
                    "catchment_radius_meters": "500.0",
                    "distance_to_store_meters": "15.5",
                    "is_inside_store_geofence": "True",
                }
            )


class TestPySparkSedonaOrchestration(unittest.TestCase):
    def test_missing_and_invalid_gps_inputs_fail_loudly(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            missing_gps = tmp / "does_not_exist.csv"
            with self.assertRaises(FileNotFoundError):
                validate_input_data(project_root=PROJECT_ROOT, gps_input_path=missing_gps)
            with self.assertRaises(FileNotFoundError):
                run_pyspark_sedona(project_root=PROJECT_ROOT, dry_run=True, gps_input_path=missing_gps)

            bad_gps = tmp / "bad_gps.csv"
            bad_gps.write_text("DeviceID,Lat,Long,Timestamp\nDEV_1,999.0,-73.98,2026-11-12 10:00:00\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_input_data(project_root=PROJECT_ROOT, gps_input_path=bad_gps)
            with self.assertRaises(ValueError):
                run_pyspark_sedona(project_root=PROJECT_ROOT, dry_run=True, gps_input_path=bad_gps)

    def test_dry_run_pyspark_sedona_does_not_mutate_outputs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "processed_out"
            result = run_pyspark_sedona(
                project_root=PROJECT_ROOT,
                dry_run=True,
                output_dir=out_dir,
            )
            self.assertEqual(result["status"], "DRY_RUN_READY")
            self.assertEqual(len(result["scripts_verified"]), 3)
            self.assertFalse(out_dir.exists())

    def test_live_mode_rejects_empty_spark_and_sedona_outputs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            sample_gps = tmp / "gps.csv"
            sample_gps.write_text(
                "DeviceID,Lat,Long,Timestamp\nDEV_1,40.7508,-73.9892,2026-11-12 10:00:00\n",
                encoding="utf-8",
            )
            out_dir = tmp / "out"
            empty_cleaned = out_dir / "cleaned_gps_telemetry.csv"
            out_dir.mkdir(parents=True, exist_ok=True)
            empty_cleaned.write_text("", encoding="utf-8")

            with mock.patch("src.processing.spark_processor.GPSDataProcessor") as mock_spark_cls:
                mock_spark_cls.return_value.process.return_value = {
                    "cleaned_records": 0,
                    "output_csv": str(empty_cleaned),
                }
                with self.assertRaises(RuntimeError):
                    run_pyspark_sedona(
                        project_root=PROJECT_ROOT,
                        dry_run=False,
                        gps_input_path=sample_gps,
                        output_dir=out_dir,
                    )

            # Non-empty spark output but 0 Sedona matches must also fail loudly
            empty_cleaned.write_text("DeviceID,Lat,Long,Timestamp\nDEV_1,40.7508,-73.9892,2026-11-12 10:00:00\n", encoding="utf-8")
            with mock.patch("src.processing.spark_processor.GPSDataProcessor") as mock_spark_cls, mock.patch(
                "src.processing.catchment_join_processor.CatchmentSpatialJoinProcessor"
            ) as mock_join_cls:
                mock_spark_cls.return_value.process.return_value = {
                    "cleaned_records": 1,
                    "output_csv": str(empty_cleaned),
                }
                mock_join_cls.return_value.execute_pipeline.return_value = {
                    "stores_processed": 10,
                    "total_spatial_matches": 0,
                }
                with self.assertRaises(RuntimeError):
                    run_pyspark_sedona(
                        project_root=PROJECT_ROOT,
                        dry_run=False,
                        gps_input_path=sample_gps,
                        output_dir=out_dir,
                    )

    def test_validate_processed_data_rejects_empty_or_corrupt_outputs(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir)
            geojson_path = out_dir / "store_catchments_500m.geojson"
            matches_path = out_dir / "gps_catchment_matches.csv"

            geojson_path.write_text(
                json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature"}] * 10}),
                encoding="utf-8",
            )
            # Header only -> must fail
            matches_path.write_text(",".join(REQUIRED_CATCHMENT_MATCH_COLUMNS) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_processed_data(project_root=PROJECT_ROOT, output_dir=out_dir)

            _write_valid_matches_csv(matches_path, rows=3)
            res = validate_processed_data(project_root=PROJECT_ROOT, output_dir=out_dir)
            self.assertEqual(res["status"], "PASS")
            self.assertEqual(res["matches_row_count"], 3)
            self.assertEqual(res["catchment_feature_count"], 10)


class TestSnowflakeCatchmentLoader(unittest.TestCase):
    def test_dry_run_generates_idempotent_merge_plan_without_snowflake_calls(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "gps_catchment_matches.csv"
            _write_valid_matches_csv(csv_path, rows=2)

            with mock.patch("src.loader.snowflake_loader.snowflake") as mock_sf:
                result = load_catchment_matches_to_snowflake(csv_path=csv_path, dry_run=True)
                mock_sf.connector.connect.assert_not_called()

            self.assertEqual(result["status"], "DRY_RUN_READY")
            self.assertFalse(result["snowflake_writes_executed"])
            self.assertEqual(result["input_audit"]["total_rows"], 2)
            self.assertEqual(result["idempotency_key"], ["DEVICE_ID", "PING_TIMESTAMP", "MATCHED_POI_ID"])
            joined_sql = "\n".join(result["planned_steps"]).upper()
            self.assertIn("VALIDATION_MODE = 'RETURN_ERRORS'", joined_sql)
            self.assertIn("MERGE INTO GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW", joined_sql)
            self.assertIn("WHEN NOT MATCHED AND SRC.DEDUP_RANK = 1 THEN", joined_sql)

    def test_invalid_matches_csv_fails_validation(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_col_csv = Path(tmpdir) / "missing_cols.csv"
            bad_col_csv.write_text("DeviceID,Timestamp\nD1,2026-11-12 10:00:00\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_catchment_matches_csv(bad_col_csv)

            bad_coord_csv = Path(tmpdir) / "bad_coords.csv"
            _write_valid_matches_csv(bad_coord_csv, rows=1)
            text = bad_coord_csv.read_text(encoding="utf-8").replace("40.750800", "240.0")
            bad_coord_csv.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_catchment_matches_csv(bad_coord_csv)

    def test_live_mode_requires_password_and_runs_idempotent_merge_with_suspend(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "gps_catchment_matches.csv"
            _write_valid_matches_csv(csv_path, rows=2)

            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("SNOWFLAKE_PASSWORD", None)
                with self.assertRaises(RuntimeError):
                    load_catchment_matches_to_snowflake(csv_path=csv_path, dry_run=False)

            mock_cursor = mock.MagicMock()
            # COUNT before=2, validation fetchall=[], merge row=0 (idempotent rerun), COUNT after=2
            mock_cursor.fetchone.side_effect = [(2,), (0,), (2,)]
            mock_cursor.fetchall.return_value = []
            mock_conn = mock.MagicMock()
            mock_conn.cursor.return_value = mock_cursor

            with mock.patch.dict(os.environ, {"SNOWFLAKE_PASSWORD": "dummy_test_secret_value"}, clear=False):
                with mock.patch("src.loader.snowflake_loader.snowflake") as mock_sf:
                    mock_sf.connector.connect.return_value = mock_conn
                    result = load_catchment_matches_to_snowflake(csv_path=csv_path, dry_run=False)

            self.assertEqual(result["status"], "EXECUTED")
            self.assertTrue(result["snowflake_writes_executed"])
            self.assertEqual(result["rows_before"], 2)
            self.assertEqual(result["rows_inserted"], 0)
            self.assertEqual(result["rows_after"], 2)

            executed_sql = "\n".join(str(c.args[0]) for c in mock_cursor.execute.call_args_list)
            self.assertIn("MERGE INTO GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW", executed_sql)
            self.assertIn("ALTER WAREHOUSE COMPUTE_WH SUSPEND;", executed_sql)
            mock_conn.close.assert_called_once()

    def test_live_failure_redacts_secrets_and_still_suspends_warehouse(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "gps_catchment_matches.csv"
            _write_valid_matches_csv(csv_path, rows=1)

            mock_cursor = mock.MagicMock()
            mock_cursor.fetchone.return_value = (0,)
            # Simulate Snowflake validation error row
            mock_cursor.fetchall.return_value = [("bad_row_secret=super_secret_pw_123",)]
            mock_conn = mock.MagicMock()
            mock_conn.cursor.return_value = mock_cursor

            with mock.patch.dict(os.environ, {"SNOWFLAKE_PASSWORD": "super_secret_pw_123"}, clear=False):
                with mock.patch("src.loader.snowflake_loader.snowflake") as mock_sf:
                    mock_sf.connector.connect.return_value = mock_conn
                    with self.assertRaises(RuntimeError) as ctx:
                        SnowflakeCatchmentLoader().load(csv_path=csv_path, dry_run=False)

            self.assertNotIn("super_secret_pw_123", str(ctx.exception))
            executed_sql = "\n".join(str(c.args[0]) for c in mock_cursor.execute.call_args_list)
            self.assertIn("ALTER WAREHOUSE COMPUTE_WH SUSPEND;", executed_sql)
            mock_conn.close.assert_called_once()


class TestUpdatedAirflowDAGAndDocker(unittest.TestCase):
    def test_six_task_dry_run_sequence_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_logs_root = Path(tmpdir)
            (tmp_logs_root / "logs").mkdir(parents=True, exist_ok=True)

            r1 = validate_input_data(project_root=PROJECT_ROOT)
            r2 = run_pyspark_sedona(project_root=PROJECT_ROOT, dry_run=True)
            r3 = validate_processed_data(project_root=PROJECT_ROOT)
            with mock.patch("src.loader.snowflake_loader.snowflake") as mock_sf:
                r4 = load_to_snowflake(project_root=PROJECT_ROOT, dry_run=True)
                mock_sf.connector.connect.assert_not_called()
            r5 = run_dbt_models(project_root=PROJECT_ROOT, dry_run=True)
            r6 = record_pipeline_status(
                project_root=tmp_logs_root,
                run_id="test_day2_dry_run",
                upstream_statuses={
                    "validate_input_data": "success",
                    "run_pyspark_sedona": "success",
                    "validate_processed_data": "success",
                    "load_to_snowflake": "success",
                    "run_dbt_models": "success",
                },
            )

            self.assertEqual(r1["status"], "PASS")
            self.assertEqual(r2["status"], "DRY_RUN_READY")
            self.assertEqual(r3["status"], "PASS")
            self.assertEqual(r4["status"], "DRY_RUN_READY")
            self.assertFalse(r4["snowflake_writes_executed"])
            self.assertEqual(r5["status"], "DRY_RUN_READY")
            self.assertEqual(r6["overall_status"], "SUCCESS")

    def test_docker_reproducible_build_files_present_and_safe(self):
        airflow_dir = PROJECT_ROOT / "orchestration" / "airflow"
        dockerfile = (airflow_dir / "Dockerfile").read_text(encoding="utf-8")
        reqs = (airflow_dir / "requirements-airflow.txt").read_text(encoding="utf-8")
        compose = (airflow_dir / "docker-compose.yaml").read_text(encoding="utf-8")

        self.assertIn("default-jre-headless", dockerfile)
        self.assertIn("constraints-2.10.5/constraints-3.11.txt", dockerfile)
        self.assertIn("pyspark==3.5.4", reqs)
        self.assertIn("apache-sedona==1.9.1", reqs)
        self.assertIn("snowflake-connector-python", reqs)
        self.assertIn("dockerfile: Dockerfile", compose)
        self.assertIn("JAVA_HOME: /usr/lib/jvm/default-java", compose)
        self.assertNotIn("SNOWFLAKE_PASSWORD: \"", compose)

    def test_dag_module_loads_cleanly_and_wires_six_tasks_in_order(self):
        import importlib.util
        import types

        dag_path = PROJECT_ROOT / "orchestration" / "airflow" / "dags" / "geopulse_daily_pipeline.py"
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
            spec = importlib.util.spec_from_file_location("test_geopulse_dag", str(dag_path))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

        self.assertEqual(mod.dag.kwargs["dag_id"], "geopulse_daily_pipeline")
        self.assertEqual(mod.dag.kwargs["schedule"], "@daily")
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
        self.assertEqual(created_tasks["record_pipeline_status"].trigger_rule, "all_done")


if __name__ == "__main__":
    unittest.main()
