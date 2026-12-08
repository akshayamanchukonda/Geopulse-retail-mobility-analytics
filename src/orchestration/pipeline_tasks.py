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
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional

from src.utils.logger import get_logger

logger = get_logger("pipeline_tasks")

DEFAULT_DBT_SELECT = "stg_catchment_matches+"
DBT_CLI_TIMEOUT_SECONDS = 1200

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


def _redact_text(text: Any) -> str:
    """Redact credentials, passwords, tokens, and keys from subprocess or exception output."""
    if text is None:
        return ""
    raw = str(text)
    if not raw:
        return ""
    _ensure_root_on_sys_path(get_project_root())
    try:
        from backend.snowflake_client import redact_sensitive_text

        cleaned = redact_sensitive_text(raw)
    except Exception:
        cleaned = raw

    for env_key in (
        "SNOWFLAKE_PASSWORD",
        "SNOWFLAKE_PRIVATE_KEY",
        "MAPBOX_API_KEY",
        "AIRFLOW__CORE__FERNET_KEY",
        "_AIRFLOW_WWW_USER_PASSWORD",
    ):
        secret_val = os.getenv(env_key)
        if secret_val:
            cleaned = cleaned.replace(secret_val, "***REDACTED***")
    return cleaned


def _resolve_dbt_binary() -> str:
    """Resolve the dbt CLI binary from GEOPULSE_DBT_BIN, active Python env, or PATH."""
    explicit_bin = (os.getenv("GEOPULSE_DBT_BIN") or "").strip()
    if explicit_bin:
        return explicit_bin

    exe_name = "dbt.exe" if os.name == "nt" else "dbt"
    venv_sibling = Path(sys.executable).resolve().parent / exe_name
    if venv_sibling.exists():
        return str(venv_sibling)

    container_dbt = Path("/opt/dbt_venv/bin/dbt")
    if container_dbt.exists():
        return str(container_dbt)

    which_dbt = shutil.which("dbt")
    return which_dbt or "dbt"


def _resolve_dbt_selection(select: Optional[str] = None) -> str:
    """Resolve the topological dbt node selection for daily pipeline execution."""
    if select and select.strip():
        return select.strip()
    env_select = (os.getenv("GEOPULSE_DBT_SELECT") or "").strip()
    return env_select or DEFAULT_DBT_SELECT


def _build_dbt_subprocess_env(
    home_dir: Optional[Path] = None,
    profiles_dir: Optional[Path] = None,
) -> Dict[str, str]:
    """Build sanitized subprocess environment for dbt CLI execution."""
    env = os.environ.copy()
    env["DBT_SEND_ANONYMOUS_USAGE_STATS"] = "false"
    if profiles_dir is not None:
        env["DBT_PROFILES_DIR"] = str(profiles_dir)
    if home_dir is not None:
        home_dir.mkdir(parents=True, exist_ok=True)
        env["HOME"] = str(home_dir)
        env["USERPROFILE"] = str(home_dir)
    return env


def _parse_dbt_ls_nodes(stdout: str) -> List[str]:
    """Extract selected model/test node names from `dbt ls --output name` output."""
    nodes: List[str] = []
    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # dbt prints timestamped log lines (e.g. '17:49:00  Running with dbt=...')
        if len(line) >= 8 and line[2] == ":" and line[5] == ":":
            continue
        if line.startswith(("Running with dbt=", "Registered adapter:", "Found ")):
            continue
        nodes.append(line)
    return nodes


def _run_dbt_cli(
    cmd: List[str],
    cwd: Path,
    env: Dict[str, str],
    timeout: int = DBT_CLI_TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess:
    """Execute a dbt CLI command with secret-redacted failure reporting."""
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            f"dbt CLI executable not found ({cmd[0]}). Install dbt-snowflake or configure GEOPULSE_DBT_BIN."
        ) from exc

    if proc.returncode != 0:
        combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part).strip()
        redacted = _redact_text(combined[-1200:] if combined else f"exit code {proc.returncode}")
        logger.error("dbt CLI failed (exit=%s): %s", proc.returncode, redacted)
        raise RuntimeError(f"dbt CLI failed (exit={proc.returncode}): {redacted}")
    return proc


def run_dbt_models(
    project_root: Optional[Path] = None,
    dry_run: Optional[bool] = None,
    select: Optional[str] = None,
    profiles_dir: Optional[Path] = None,
    target: Optional[str] = None,
    **_: Any,
) -> Dict[str, Any]:
    """
    Validate (`dbt parse` + `dbt ls`) in dry-run mode or execute topological
    `dbt build --select <selection>` in live mode against Snowflake.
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

    packages_yml = dbt_dir / "packages.yml"
    if packages_yml.exists() and not (dbt_dir / "dbt_packages" / "dbt_utils").exists():
        raise FileNotFoundError(
            f"Missing installed dbt packages under {dbt_dir / 'dbt_packages' / 'dbt_utils'}. Run `dbt deps`."
        )

    safe_mode = is_dry_run_mode(dry_run)
    dbt_bin = _resolve_dbt_binary()
    selection = _resolve_dbt_selection(select)

    if safe_mode:
        with tempfile.TemporaryDirectory(prefix="geopulse_dbt_dryrun_") as tmpdir:
            tmp = Path(tmpdir)
            tmp_home = tmp / "home"
            tmp_target = tmp / "target"
            tmp_logs = tmp / "logs"

            explicit_profiles = Path(profiles_dir) if profiles_dir is not None else None
            if explicit_profiles is not None and (explicit_profiles / "profiles.yml").exists():
                effective_profiles = explicit_profiles
                profiles_source = str(explicit_profiles / "profiles.yml")
            elif (dbt_dir / "profiles.yml").exists():
                effective_profiles = dbt_dir
                profiles_source = "dbt_geopulse/profiles.yml"
            else:
                effective_profiles = tmp / "profiles"
                effective_profiles.mkdir(parents=True, exist_ok=True)
                shutil.copy2(profiles_example, effective_profiles / "profiles.yml")
                profiles_source = "temporary_copy_of_profiles.yml.example"

            env = _build_dbt_subprocess_env(home_dir=tmp_home, profiles_dir=effective_profiles)
            common_flags = [
                "--project-dir",
                str(dbt_dir),
                "--profiles-dir",
                str(effective_profiles),
                "--target-path",
                str(tmp_target),
                "--log-path",
                str(tmp_logs),
            ]
            if target:
                common_flags.extend(["--target", target])

            parse_cmd = [dbt_bin, "parse", *common_flags, "--no-write-json"]
            parse_proc = _run_dbt_cli(parse_cmd, cwd=dbt_dir, env=env)

            ls_cmd = [
                dbt_bin,
                "ls",
                "--select",
                selection,
                *common_flags,
                "--output",
                "name",
                "--resource-type",
                "model",
                "--resource-type",
                "test",
            ]
            ls_proc = _run_dbt_cli(ls_cmd, cwd=dbt_dir, env=env)
            selected_nodes = _parse_dbt_ls_nodes(ls_proc.stdout)
            if not selected_nodes:
                raise RuntimeError(f"dbt ls returned no selected nodes for selector '{selection}'")

        planned_build = f"{dbt_bin} build --select {selection} --project-dir {dbt_dir}"
        logger.info(
            "dbt dry-run offline validation passed (select=%s, selected_nodes=%s)",
            selection,
            len(selected_nodes),
        )
        return {
            "status": "DRY_RUN_READY",
            "execution_mode": "dry_run",
            "dbt_dir": str(dbt_dir),
            "dbt_bin": dbt_bin,
            "select": selection,
            "model_count": len(model_files),
            "selected_node_count": len(selected_nodes),
            "selected_nodes": selected_nodes,
            "profiles_source": profiles_source,
            "snowflake_connections_opened": False,
            "parse_exit_code": parse_proc.returncode,
            "ls_exit_code": ls_proc.returncode,
            "planned_commands": [planned_build],
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        }

    # Live execution requires explicit credentials and profiles.yml (never profiles.yml.example).
    env_profiles = (os.getenv("DBT_PROFILES_DIR") or "").strip()
    effective_profiles = Path(profiles_dir or env_profiles or dbt_dir)
    if not (effective_profiles / "profiles.yml").exists():
        raise FileNotFoundError(
            f"Live dbt execution requires profiles.yml in {effective_profiles} (do not rely on profiles.yml.example)."
        )
    if not os.getenv("SNOWFLAKE_PASSWORD"):
        raise RuntimeError("SNOWFLAKE_PASSWORD must be configured externally before live dbt execution.")

    env = _build_dbt_subprocess_env(profiles_dir=effective_profiles)
    build_cmd = [
        dbt_bin,
        "build",
        "--select",
        selection,
        "--project-dir",
        str(dbt_dir),
        "--profiles-dir",
        str(effective_profiles),
    ]
    if target:
        build_cmd.extend(["--target", target])

    proc = _run_dbt_cli(build_cmd, cwd=dbt_dir, env=env)
    output_tail = _redact_text((proc.stdout or "")[-1200:])
    logger.info("dbt build succeeded (select=%s, exit=%s)", selection, proc.returncode)
    return {
        "status": "EXECUTED",
        "execution_mode": "live",
        "dbt_dir": str(dbt_dir),
        "dbt_bin": dbt_bin,
        "select": selection,
        "model_count": len(model_files),
        "command": " ".join(build_cmd),
        "exit_code": proc.returncode,
        "output_tail": output_tail,
        "executed_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def on_task_failure_callback(
    context: Dict[str, Any],
    project_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Credential-free Airflow task failure callback.
    Logs a redacted [GEOPULSE_ALERT] line and persists a structured JSON alert artifact
    under gitignored `logs/airflow_alerts/`.
    """
    root = Path(project_root or get_project_root())
    alerts_dir = root / "logs" / "airflow_alerts"
    alerts_dir.mkdir(parents=True, exist_ok=True)

    ti = context.get("task_instance") or context.get("ti")
    dag = context.get("dag")
    dag_run = context.get("dag_run")
    task = context.get("task")

    dag_id = str(getattr(dag, "dag_id", None) or getattr(dag_run, "dag_id", None) or "geopulse_daily_pipeline")
    task_id = str(getattr(ti, "task_id", None) or getattr(task, "task_id", None) or context.get("task_id") or "unknown_task")
    run_id = str(getattr(dag_run, "run_id", None) or context.get("run_id") or "manual")
    try_number = getattr(ti, "try_number", context.get("try_number"))
    log_url = _redact_text(getattr(ti, "log_url", None) or context.get("log_url") or "")
    redacted_error = _redact_text(context.get("exception") or context.get("reason") or "Task failed")

    payload = {
        "alert_type": "AIRFLOW_TASK_FAILURE",
        "dag_id": dag_id,
        "task_id": task_id,
        "run_id": run_id,
        "try_number": try_number,
        "execution_mode": "dry_run" if is_dry_run_mode() else "live",
        "error": redacted_error,
        "log_url": log_url,
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    safe_run = "".join(c if c.isalnum() or c in {"-", "_"} else "_" for c in run_id)
    safe_task = "".join(c if c.isalnum() or c in {"-", "_"} else "_" for c in task_id)
    ts_compact = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_path = alerts_dir / f"{safe_run}_{safe_task}_{ts_compact}.json"
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    logger.error(
        "[GEOPULSE_ALERT] dag=%s task=%s run_id=%s try=%s alert_file=%s error=%s",
        dag_id,
        task_id,
        run_id,
        try_number,
        out_path,
        redacted_error,
    )
    return payload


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
