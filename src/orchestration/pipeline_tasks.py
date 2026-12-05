"""
Reusable task callables for the GeoPulse Apache Airflow daily pipeline DAG.
Wraps existing Week 1-3 scripts without duplicating transformation or analytics logic.
Defaults to safe dry-run / validation mode unless GEOPULSE_EXECUTION_MODE=live.
"""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List, Optional


def get_project_root() -> Path:
    """Resolve GeoPulse repository root dynamically from environment or file location."""
    env_root = os.getenv("GEOPULSE_PROJECT_ROOT")
    if env_root:
        candidate = Path(env_root)
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parent.parent.parent


def is_dry_run_mode(dry_run: Optional[bool] = None) -> bool:
    """Return True unless explicitly overridden or GEOPULSE_EXECUTION_MODE=live."""
    if dry_run is not None:
        return bool(dry_run)
    mode = os.getenv("GEOPULSE_EXECUTION_MODE", "dry_run").strip().lower()
    return mode != "live"


def validate_input_data(project_root: Optional[Path] = None, **_: Any) -> Dict[str, Any]:
    """Verify required reference and telemetry inputs are present and non-empty."""
    root = Path(project_root or get_project_root())
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    stores_csv = root / "data" / "reference" / "retail_locations.csv"
    sample_gps_csv = root / "data" / "sample" / "sample_gps_pings.csv"
    raw_gps_csv = root / "data" / "raw" / "gps_telemetry_standard.csv"

    required_files = [stores_csv, sample_gps_csv]
    missing = [str(p) for p in required_files if not p.exists() or p.stat().st_size == 0]
    if missing:
        raise FileNotFoundError(f"Required GeoPulse input files missing or empty: {missing}")

    from src.validation.validate_gps_data import GPSDataValidator

    target_gps = raw_gps_csv if raw_gps_csv.exists() else sample_gps_csv
    validator = GPSDataValidator(target_gps)
    metrics = validator.validate()
    if metrics["valid_records"] <= 0:
        raise ValueError(f"Input GPS validation found zero valid records in {target_gps}")

    result = {
        "status": "PASS",
        "stores_csv": str(stores_csv),
        "validated_gps_csv": str(target_gps),
        "total_records": metrics["total_records"],
        "valid_records": metrics["valid_records"],
        "distinct_devices": metrics["distinct_devices"],
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    return result


def run_pyspark_sedona(
    project_root: Optional[Path] = None,
    dry_run: Optional[bool] = None,
    **_: Any,
) -> Dict[str, Any]:
    """
    Prepare (or in live mode, execute) the existing Apache Sedona spatial join script.
    Preserves Week 2 processed outputs when running in Day 1 safe validation mode.
    """
    root = Path(project_root or get_project_root())
    sedona_script = root / "src" / "processing" / "catchment_join_processor.py"
    spark_script = root / "src" / "processing" / "spark_processor.py"
    for script in (sedona_script, spark_script):
        if not script.exists():
            raise FileNotFoundError(f"Expected PySpark/Sedona script missing: {script}")

    safe_mode = is_dry_run_mode(dry_run)
    python_bin = os.getenv("GEOPULSE_PYTHON_BIN") or sys.executable
    cmd = [python_bin, str(sedona_script)]

    if safe_mode:
        # Syntax-compile existing processing scripts without mutating production datasets
        compile_check = subprocess.run(
            [python_bin, "-m", "py_compile", str(spark_script), str(sedona_script)],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=60,
        )
        if compile_check.returncode != 0:
            raise RuntimeError(
                f"PySpark/Sedona script compile check failed: {compile_check.stderr}"
            )
        return {
            "status": "DRY_RUN_READY",
            "command": cmd,
            "scripts_verified": [str(spark_script), str(sedona_script)],
            "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    proc = subprocess.run(
        cmd,
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=1800,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Sedona processing failed ({proc.returncode}): {proc.stderr[-800:]}")
    return {
        "status": "EXECUTED",
        "command": cmd,
        "returncode": proc.returncode,
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def validate_processed_data(project_root: Optional[Path] = None, **_: Any) -> Dict[str, Any]:
    """Validate existing processed geospatial CSV and GeoJSON outputs."""
    root = Path(project_root or get_project_root())
    catchment_geojson = root / "data" / "processed" / "store_catchments_500m.geojson"
    matches_csv = root / "data" / "processed" / "gps_catchment_matches.csv"
    hourly_csv = root / "data" / "processed" / "reference_hourly_visitors.csv"

    required_outputs = [catchment_geojson, matches_csv, hourly_csv]
    missing = [str(p) for p in required_outputs if not p.exists() or p.stat().st_size == 0]
    if missing:
        raise FileNotFoundError(f"Processed GeoPulse outputs missing or empty: {missing}")

    geo = json.loads(catchment_geojson.read_text(encoding="utf-8"))
    features = geo.get("features") or []
    if geo.get("type") != "FeatureCollection" or len(features) < 10:
        raise ValueError(
            f"Invalid catchment GeoJSON at {catchment_geojson}: expected >=10 features, got {len(features)}"
        )

    with hourly_csv.open("r", encoding="utf-8") as f:
        header = f.readline().strip()
        row_count = sum(1 for _ in f)
    if "store_hourly_sk" not in header or row_count <= 0:
        raise ValueError(f"Invalid hourly visitors CSV at {hourly_csv}")

    return {
        "status": "PASS",
        "catchment_feature_count": len(features),
        "hourly_visitor_rows": row_count,
        "matches_csv_bytes": matches_csv.stat().st_size,
        "validated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_dbt_models(
    project_root: Optional[Path] = None,
    dry_run: Optional[bool] = None,
    **_: Any,
) -> Dict[str, Any]:
    """
    Prepare (or in live mode, run `dbt run && dbt test`) for `dbt_geopulse`.
    Never executes live Snowflake writes during Day 1 safe validation mode.
    """
    root = Path(project_root or get_project_root())
    dbt_dir = root / "dbt_geopulse"
    dbt_project = dbt_dir / "dbt_project.yml"
    profiles_example = dbt_dir / "profiles.yml.example"
    if not dbt_project.exists() or not profiles_example.exists():
        raise FileNotFoundError(f"Missing dbt project configuration in {dbt_dir}")

    model_files = sorted(str(p.relative_to(dbt_dir)) for p in (dbt_dir / "models").rglob("*.sql"))
    if len(model_files) == 0:
        raise ValueError(f"No SQL model files found in {dbt_dir / 'models'}")

    safe_mode = is_dry_run_mode(dry_run)
    dbt_bin = os.getenv("GEOPULSE_DBT_BIN", "dbt")
    if safe_mode:
        return {
            "status": "DRY_RUN_READY",
            "dbt_dir": str(dbt_dir),
            "model_count": len(model_files),
            "planned_commands": [f"{dbt_bin} run", f"{dbt_bin} test"],
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    if not os.getenv("SNOWFLAKE_PASSWORD"):
        raise RuntimeError("SNOWFLAKE_PASSWORD must be configured externally before live dbt execution.")

    for subcmd in ("run", "test"):
        proc = subprocess.run(
            [dbt_bin, subcmd, "--project-dir", str(dbt_dir)],
            cwd=str(dbt_dir),
            capture_output=True,
            text=True,
            timeout=1200,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"dbt {subcmd} failed ({proc.returncode}): {proc.stderr[-800:]}")

    return {
        "status": "EXECUTED",
        "dbt_dir": str(dbt_dir),
        "model_count": len(model_files),
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def record_pipeline_status(
    project_root: Optional[Path] = None,
    upstream_statuses: Optional[Dict[str, Any]] = None,
    **context: Any,
) -> Dict[str, Any]:
    """
    Record pipeline run outcome into gitignored `logs/airflow_pipeline_status/`.
    Works inside Airflow TaskInstance context (`ALL_DONE`) and standalone Python tests.
    """
    root = Path(project_root or get_project_root())
    status_dir = root / "logs" / "airflow_pipeline_status"
    status_dir.mkdir(parents=True, exist_ok=True)

    task_states: Dict[str, str] = {}
    failed_tasks: List[str] = []

    dag_run = context.get("dag_run")
    if dag_run is not None:
        for ti in dag_run.get_task_instances():
            if ti.task_id == "record_pipeline_status":
                continue
            state_str = str(ti.state)
            task_states[ti.task_id] = state_str
            if state_str in {"failed", "upstream_failed"}:
                failed_tasks.append(ti.task_id)
    elif upstream_statuses:
        for k, v in upstream_statuses.items():
            state_str = str(v)
            task_states[k] = state_str
            if state_str.lower() in {"failed", "error"}:
                failed_tasks.append(k)

    overall_status = "FAILED" if failed_tasks else "SUCCESS"
    run_id = context.get("run_id") or f"manual_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    payload = {
        "dag_id": "geopulse_daily_pipeline",
        "run_id": str(run_id),
        "execution_mode": "dry_run" if is_dry_run_mode() else "live",
        "overall_status": overall_status,
        "task_states": task_states,
        "failed_tasks": failed_tasks,
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    safe_run_name = "".join(c if c.isalnum() or c in {"-", "_"} else "_" for c in str(run_id))
    out_path = status_dir / f"{safe_run_name}.json"
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    if failed_tasks:
        raise RuntimeError(f"Pipeline recorded failure in upstream task(s): {failed_tasks}")
    return payload
