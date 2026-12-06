"""
Reusable task callables for the GeoPulse Apache Airflow daily pipeline DAG.
Wraps existing Week 1-3 scripts without duplicating transformation or analytics logic.
Defaults to safe dry-run / validation mode unless GEOPULSE_EXECUTION_MODE=live.
"""

import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List, Optional

from src.utils.logger import get_logger

logger = get_logger("pipeline_tasks")

REQUIRED_STORE_COLUMNS = ("poi_id", "poi_name", "latitude", "longitude", "radius_meters")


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


def _ensure_root_on_sys_path(root: Path) -> None:
    root_str = str(root)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)


def _resolve_gps_input_path(root: Path, gps_input_path: Optional[Path] = None) -> Path:
    """Resolve GPS input file path from argument, env override, raw, or sample dataset."""
    if gps_input_path is not None:
        return Path(gps_input_path)
    env_gps = os.getenv("GEOPULSE_INPUT_GPS_PATH")
    if env_gps:
        return Path(env_gps)
    raw_gps_csv = root / "data" / "raw" / "gps_telemetry_standard.csv"
    sample_gps_csv = root / "data" / "sample" / "sample_gps_pings.csv"
    return raw_gps_csv if raw_gps_csv.exists() else sample_gps_csv


def _validate_retail_locations_csv(stores_csv: Path) -> int:
    """Validate retail store reference CSV schema and non-empty rows."""
    if not stores_csv.exists() or stores_csv.stat().st_size == 0:
        raise FileNotFoundError(f"Required retail store reference file missing or empty: {stores_csv}")

    with stores_csv.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        missing = [c for c in REQUIRED_STORE_COLUMNS if c not in fieldnames]
        if missing:
            raise ValueError(f"Retail locations CSV {stores_csv} missing required columns: {missing}")

        row_count = 0
        for row in reader:
            row_count += 1
            if not (row.get("poi_id") or "").strip():
                raise ValueError(f"Retail locations CSV {stores_csv} has blank poi_id at row {row_count}")
            try:
                lat = float(row["latitude"])
                lon = float(row["longitude"])
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"Retail locations CSV {stores_csv} has invalid coordinates at row {row_count}"
                ) from exc
            if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                raise ValueError(
                    f"Retail locations CSV {stores_csv} has out-of-range coordinates at row {row_count}"
                )

    if row_count <= 0:
        raise ValueError(f"Retail locations CSV contains zero store records: {stores_csv}")
    return row_count


def validate_input_data(
    project_root: Optional[Path] = None,
    gps_input_path: Optional[Path] = None,
    **_: Any,
) -> Dict[str, Any]:
    """Verify required reference and GPS telemetry inputs exist, match schema, and contain valid records."""
    root = Path(project_root or get_project_root())
    _ensure_root_on_sys_path(root)

    stores_csv = root / "data" / "reference" / "retail_locations.csv"
    store_count = _validate_retail_locations_csv(stores_csv)

    target_gps = _resolve_gps_input_path(root, gps_input_path=gps_input_path)
    if not target_gps.exists() or target_gps.stat().st_size == 0:
        raise FileNotFoundError(f"Required GeoPulse GPS input file missing or empty: {target_gps}")

    from src.validation.validate_gps_data import GPSDataValidator

    validator = GPSDataValidator(target_gps)
    metrics = validator.validate()
    if metrics["total_records"] <= 0 or metrics["valid_records"] <= 0:
        raise ValueError(
            f"Input GPS validation found zero valid records in {target_gps} "
            f"(total={metrics['total_records']}, invalid={metrics['invalid_records']})"
        )

    logger.info(
        "Validated inputs: stores=%d, gps_valid=%d/%d (%s)",
        store_count,
        metrics["valid_records"],
        metrics["total_records"],
        target_gps,
    )
    return {
        "status": "PASS",
        "stores_csv": str(stores_csv),
        "stores_count": store_count,
        "validated_gps_csv": str(target_gps),
        "total_records": metrics["total_records"],
        "valid_records": metrics["valid_records"],
        "invalid_records": metrics["invalid_records"],
        "distinct_devices": metrics["distinct_devices"],
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def run_pyspark_sedona(
    project_root: Optional[Path] = None,
    dry_run: Optional[bool] = None,
    gps_input_path: Optional[Path] = None,
    output_dir: Optional[Path] = None,
    **_: Any,
) -> Dict[str, Any]:
    """
    Validate inputs and run (or in dry-run mode, compile-check & verify) the
    existing PySpark cleaning (`GPSDataProcessor`) and Apache Sedona catchment join
    (`CatchmentSpatialJoinProcessor`) workflow.
    """
    root = Path(project_root or get_project_root())
    _ensure_root_on_sys_path(root)

    stores_csv = root / "data" / "reference" / "retail_locations.csv"
    target_gps = _resolve_gps_input_path(root, gps_input_path=gps_input_path)
    resolved_output_dir = Path(output_dir or (root / "data" / "processed"))

    _validate_retail_locations_csv(stores_csv)
    if not target_gps.exists() or target_gps.stat().st_size == 0:
        raise FileNotFoundError(f"Required GPS input missing or empty before processing: {target_gps}")

    from src.validation.validate_gps_data import GPSDataValidator

    input_metrics = GPSDataValidator(target_gps).validate()
    if input_metrics["valid_records"] <= 0:
        raise ValueError(
            f"Refusing PySpark/Sedona processing on invalid GPS input {target_gps}: zero valid records."
        )

    spark_script = root / "src" / "processing" / "spark_processor.py"
    sedona_core = root / "src" / "processing" / "sedona_processor.py"
    sedona_script = root / "src" / "processing" / "catchment_join_processor.py"
    for script in (spark_script, sedona_core, sedona_script):
        if not script.exists():
            raise FileNotFoundError(f"Expected PySpark/Sedona script missing: {script}")

    safe_mode = is_dry_run_mode(dry_run)
    python_bin = os.getenv("GEOPULSE_PYTHON_BIN") or sys.executable

    if safe_mode:
        compile_check = subprocess.run(
            [python_bin, "-m", "py_compile", str(spark_script), str(sedona_core), str(sedona_script)],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=60,
        )
        if compile_check.returncode != 0:
            raise RuntimeError(
                f"PySpark/Sedona script compile check failed: {compile_check.stderr}"
            )

        # Verify task processor modules import cleanly without launching Spark or mutating data/processed
        from src.processing.catchment_join_processor import CatchmentSpatialJoinProcessor
        from src.processing.spark_processor import GPSDataProcessor

        _ = (GPSDataProcessor, CatchmentSpatialJoinProcessor)
        return {
            "status": "DRY_RUN_READY",
            "input_gps_csv": str(target_gps),
            "stores_csv": str(stores_csv),
            "output_dir": str(resolved_output_dir),
            "planned_outputs": {
                "cleaned_gps_csv": str(resolved_output_dir / "cleaned_gps_telemetry.csv"),
                "catchments_csv": str(resolved_output_dir / "store_catchments_500m.csv"),
                "catchments_geojson": str(resolved_output_dir / "store_catchments_500m.geojson"),
                "matches_csv": str(resolved_output_dir / "gps_catchment_matches.csv"),
            },
            "scripts_verified": [str(spark_script), str(sedona_core), str(sedona_script)],
            "executed_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    from src.processing.catchment_join_processor import CatchmentSpatialJoinProcessor
    from src.processing.spark_processor import GPSDataProcessor

    resolved_output_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Starting PySpark GPSDataProcessor on %s -> %s", target_gps, resolved_output_dir)
    spark_processor = GPSDataProcessor(input_filepath=target_gps, output_dir=resolved_output_dir)
    spark_result = spark_processor.process()

    cleaned_csv = Path(spark_result["output_csv"])
    if spark_result.get("cleaned_records", 0) <= 0 or not cleaned_csv.exists() or cleaned_csv.stat().st_size == 0:
        raise RuntimeError(
            f"PySpark cleaning produced empty output: {spark_result}"
        )

    logger.info(
        "Starting Apache Sedona CatchmentSpatialJoinProcessor (%s cleaned rows)",
        spark_result["cleaned_records"],
    )
    join_processor = CatchmentSpatialJoinProcessor(
        stores_csv_path=stores_csv,
        gps_csv_path=cleaned_csv,
        output_dir=resolved_output_dir,
    )
    join_summary = join_processor.execute_pipeline()

    if join_summary.get("stores_processed", 0) <= 0 or join_summary.get("total_spatial_matches", 0) <= 0:
        raise RuntimeError(
            f"Apache Sedona spatial join produced empty output: {join_summary}"
        )

    for key in ("catchment_csv_path", "catchment_geojson_path", "matches_csv_path"):
        out_path = Path(join_summary[key])
        if not out_path.exists() or out_path.stat().st_size == 0:
            raise RuntimeError(f"Expected Sedona output missing or empty ({key}): {out_path}")

    return {
        "status": "EXECUTED",
        "spark_cleaning": spark_result,
        "sedona_join": join_summary,
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def validate_processed_data(
    project_root: Optional[Path] = None,
    output_dir: Optional[Path] = None,
    **_: Any,
) -> Dict[str, Any]:
    """Validate processed geospatial CSV, GeoJSON, and catchment match outputs."""
    root = Path(project_root or get_project_root())
    _ensure_root_on_sys_path(root)

    target_dir = Path(output_dir or (root / "data" / "processed"))
    catchment_geojson = target_dir / "store_catchments_500m.geojson"
    matches_csv = target_dir / "gps_catchment_matches.csv"
    hourly_csv = target_dir / "reference_hourly_visitors.csv"

    for required in (catchment_geojson, matches_csv):
        if not required.exists() or required.stat().st_size == 0:
            raise FileNotFoundError(f"Processed GeoPulse output missing or empty: {required}")

    geo = json.loads(catchment_geojson.read_text(encoding="utf-8"))
    features = geo.get("features") or []
    if geo.get("type") != "FeatureCollection" or len(features) < 10:
        raise ValueError(
            f"Invalid catchment GeoJSON at {catchment_geojson}: expected >=10 features, got {len(features)}"
        )

    from src.loader.snowflake_loader import validate_catchment_matches_csv

    matches_audit = validate_catchment_matches_csv(matches_csv)

    hourly_rows = None
    if output_dir is None or hourly_csv.exists():
        if not hourly_csv.exists() or hourly_csv.stat().st_size == 0:
            raise FileNotFoundError(f"Processed GeoPulse output missing or empty: {hourly_csv}")
        with hourly_csv.open("r", encoding="utf-8") as f:
            header = f.readline().strip()
            hourly_rows = sum(1 for _ in f)
        if "store_hourly_sk" not in header or hourly_rows <= 0:
            raise ValueError(f"Invalid hourly visitors CSV at {hourly_csv}")

    return {
        "status": "PASS",
        "catchment_feature_count": len(features),
        "matches_row_count": matches_audit["total_rows"],
        "matches_unique_devices": matches_audit["unique_devices"],
        "matches_unique_stores": matches_audit["unique_stores"],
        "matches_csv_bytes": matches_audit["file_size_bytes"],
        "hourly_visitor_rows": hourly_rows,
        "validated_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def load_to_snowflake(
    project_root: Optional[Path] = None,
    dry_run: Optional[bool] = None,
    matches_csv_path: Optional[Path] = None,
    **_: Any,
) -> Dict[str, Any]:
    """
    Validate processed catchment spatial matches and execute idempotent Snowflake
    loading (or safe dry-run plan generation without writes when in dry-run mode).
    """
    root = Path(project_root or get_project_root())
    _ensure_root_on_sys_path(root)

    from src.loader.snowflake_loader import load_catchment_matches_to_snowflake

    target_csv = Path(matches_csv_path or (root / "data" / "processed" / "gps_catchment_matches.csv"))
    return load_catchment_matches_to_snowflake(csv_path=target_csv, dry_run=dry_run)


def run_dbt_models(
    project_root: Optional[Path] = None,
    dry_run: Optional[bool] = None,
    **_: Any,
) -> Dict[str, Any]:
    """
    Prepare (or in live mode, run `dbt run && dbt test`) for `dbt_geopulse`.
    Never executes live Snowflake writes during safe dry-run validation mode.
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
