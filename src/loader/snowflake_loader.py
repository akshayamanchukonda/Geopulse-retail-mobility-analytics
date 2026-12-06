"""
Snowflake Loader Module for GeoPulse.

Preserves Week 1 `SnowflakeLoader` compatibility export and adds controlled,
idempotent automated loading for processed catchment spatial join outputs
(`GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW`) with strict dry-run safety.
"""

import csv
from datetime import datetime, timezone
import math
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.snowflake_client import (
    _resolve_snowflake_connection_settings,
    get_snowflake_status,
    redact_sensitive_text,
    snowflake,
)
from config.settings import BASE_DIR, PROCESSED_DATA_DIR, SNOWFLAKE_CONFIG
from scripts.stage_and_load_snowflake import SnowflakeLoader
from src.utils.logger import get_logger

logger = get_logger("geopulse_snowflake_loader")

REQUIRED_CATCHMENT_MATCH_COLUMNS: List[str] = [
    "DeviceID",
    "Timestamp",
    "Lat",
    "Long",
    "HorizontalAccuracy",
    "Speed_mps",
    "CalculatedSpeed_mps",
    "StepDistanceMeters",
    "MovementState",
    "NearestPOI",
    "DwellTimeSec",
    "PingSequence",
    "matched_poi_id",
    "matched_poi_name",
    "matched_poi_category",
    "store_geofence_radius_meters",
    "catchment_radius_meters",
    "distance_to_store_meters",
    "is_inside_store_geofence",
]


def _is_dry_run(dry_run: Optional[bool] = None) -> bool:
    """Return True unless explicitly overridden or GEOPULSE_EXECUTION_MODE=live."""
    if dry_run is not None:
        return bool(dry_run)
    return os.getenv("GEOPULSE_EXECUTION_MODE", "dry_run").strip().lower() != "live"


def validate_catchment_matches_csv(csv_path: Path) -> Dict[str, Any]:
    """
    Validate processed `gps_catchment_matches.csv` schema, non-emptiness,
    coordinate boundaries, and key fields before staging or loading.
    """
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Processed catchment matches CSV not found: {path}")
    file_size = path.stat().st_size
    if file_size == 0:
        raise ValueError(f"Processed catchment matches CSV is empty: {path}")

    devices = set()
    stores = set()
    geofence_hits = 0
    total_rows = 0
    invalid_rows = 0

    with path.open("r", newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = reader.fieldnames or []
        missing_cols = [c for c in REQUIRED_CATCHMENT_MATCH_COLUMNS if c not in fieldnames]
        if missing_cols:
            raise ValueError(
                f"Catchment matches CSV {path} is missing required columns: {missing_cols}"
            )

        for row in reader:
            total_rows += 1
            device_id = (row.get("DeviceID") or "").strip()
            ts_str = (row.get("Timestamp") or "").strip()
            poi_id = (row.get("matched_poi_id") or "").strip()
            if not device_id or not ts_str or not poi_id:
                invalid_rows += 1
                continue

            try:
                lat = float(row["Lat"])
                lon = float(row["Long"])
                dist = float(row["distance_to_store_meters"])
            except (TypeError, ValueError):
                invalid_rows += 1
                continue

            if (
                not (math.isfinite(lat) and -90.0 <= lat <= 90.0)
                or not (math.isfinite(lon) and -180.0 <= lon <= 180.0)
                or not (math.isfinite(dist) and dist >= 0.0)
            ):
                invalid_rows += 1
                continue

            devices.add(device_id)
            stores.add(poi_id)
            if (row.get("is_inside_store_geofence") or "").strip().lower() in ("true", "1"):
                geofence_hits += 1

    if total_rows == 0:
        raise ValueError(f"Catchment matches CSV contains header only with zero data rows: {path}")
    if invalid_rows > 0:
        raise ValueError(
            f"Catchment matches CSV {path} failed quality checks: {invalid_rows} invalid row(s) detected."
        )

    return {
        "file_path": str(path),
        "file_size_bytes": file_size,
        "columns_count": len(fieldnames),
        "total_rows": total_rows,
        "unique_devices": len(devices),
        "unique_stores": len(stores),
        "geofence_hits": geofence_hits,
    }


class SnowflakeCatchmentLoader:
    """
    Controlled, idempotent Snowflake loader for `gps_catchment_matches.csv`.
    Reuses existing Snowflake connection settings, stage, file format, and target table.
    """

    def __init__(self, settings: Optional[Dict[str, Any]] = None) -> None:
        resolved = _resolve_snowflake_connection_settings()
        if settings:
            resolved.update(settings)
        self.settings = resolved
        self.database = resolved["database"]
        self.schema_raw = SNOWFLAKE_CONFIG.get("schema_raw") or "RAW"
        self.warehouse = resolved["warehouse"]
        self.stage_name = f"@{self.database}.{self.schema_raw}.GEOPULSE_RAW_STAGE"
        self.file_format = f"{self.database}.{self.schema_raw}.CSV_FORMAT_GEOPULSE"
        self.target_table = f"{self.database}.{self.schema_raw}.GPS_CATCHMENT_MATCHES_RAW"
        self.temp_table = f"{self.database}.{self.schema_raw}.CATCHMENT_MATCHES_LOAD_TMP"

    def build_put_command(self, csv_path: Path) -> str:
        """Build internal stage PUT statement using POSIX-style path separators."""
        abs_path = str(Path(csv_path).resolve()).replace("\\", "/")
        return f"PUT file://{abs_path} {self.stage_name} AUTO_COMPRESS=TRUE OVERWRITE=TRUE;"

    def build_temp_stage_ddl(self) -> str:
        """Build session-scoped temporary staging table DDL mirroring CSV columns."""
        return (
            f"CREATE OR REPLACE TEMPORARY TABLE {self.temp_table} (\n"
            "    DEVICE_ID VARCHAR(100),\n"
            "    PING_TIMESTAMP TIMESTAMP_NTZ,\n"
            "    LATITUDE FLOAT,\n"
            "    LONGITUDE FLOAT,\n"
            "    HORIZONTAL_ACCURACY FLOAT,\n"
            "    SPEED_MPS FLOAT,\n"
            "    CALCULATED_SPEED_MPS FLOAT,\n"
            "    STEP_DISTANCE_METERS FLOAT,\n"
            "    MOVEMENT_STATE VARCHAR(32),\n"
            "    NEAREST_POI VARCHAR(64),\n"
            "    DWELL_TIME_SEC INTEGER,\n"
            "    PING_SEQUENCE INTEGER,\n"
            "    MATCHED_POI_ID VARCHAR(64),\n"
            "    MATCHED_POI_NAME VARCHAR(128),\n"
            "    MATCHED_POI_CATEGORY VARCHAR(64),\n"
            "    STORE_GEOFENCE_RADIUS_METERS FLOAT,\n"
            "    CATCHMENT_RADIUS_METERS FLOAT,\n"
            "    DISTANCE_TO_STORE_METERS FLOAT,\n"
            "    IS_INSIDE_STORE_GEOFENCE BOOLEAN,\n"
            "    _SOURCE_FILE VARCHAR(256),\n"
            "    _ROW_NUMBER INTEGER\n"
            ");"
        )

    def _build_copy_select(self, staged_filename: str) -> str:
        stage_ref = f"{self.stage_name}/{staged_filename}"
        return (
            f"COPY INTO {self.temp_table} (\n"
            "    DEVICE_ID, PING_TIMESTAMP, LATITUDE, LONGITUDE, HORIZONTAL_ACCURACY,\n"
            "    SPEED_MPS, CALCULATED_SPEED_MPS, STEP_DISTANCE_METERS, MOVEMENT_STATE,\n"
            "    NEAREST_POI, DWELL_TIME_SEC, PING_SEQUENCE, MATCHED_POI_ID,\n"
            "    MATCHED_POI_NAME, MATCHED_POI_CATEGORY, STORE_GEOFENCE_RADIUS_METERS,\n"
            "    CATCHMENT_RADIUS_METERS, DISTANCE_TO_STORE_METERS, IS_INSIDE_STORE_GEOFENCE,\n"
            "    _SOURCE_FILE, _ROW_NUMBER\n"
            ")\n"
            "FROM (\n"
            "    SELECT\n"
            "        t.$1::VARCHAR(100), t.$2::TIMESTAMP_NTZ, t.$3::FLOAT, t.$4::FLOAT, t.$5::FLOAT,\n"
            "        t.$6::FLOAT, t.$7::FLOAT, t.$8::FLOAT, t.$9::VARCHAR(32), t.$10::VARCHAR(64),\n"
            "        t.$11::INTEGER, t.$12::INTEGER, t.$13::VARCHAR(64), t.$14::VARCHAR(128),\n"
            "        t.$15::VARCHAR(64), t.$16::FLOAT, t.$17::FLOAT, t.$18::FLOAT, t.$19::BOOLEAN,\n"
            "        METADATA$FILENAME, METADATA$FILE_ROW_NUMBER\n"
            f"    FROM {stage_ref} t\n"
            ")\n"
            f"FILE_FORMAT = (FORMAT_NAME = '{self.file_format}')"
        )

    def build_validation_copy_sql(self, staged_filename: str) -> str:
        """Build pre-load validation COPY INTO statement against temp table."""
        return (
            f"COPY INTO {self.temp_table}\n"
            f"FROM {self.stage_name}\n"
            f"FILE_FORMAT = (FORMAT_NAME = '{self.file_format}')\n"
            f"PATTERN = '.*{staged_filename}([.]gz)?'\n"
            "VALIDATION_MODE = 'RETURN_ERRORS';"
        )

    def build_temp_copy_sql(self, staged_filename: str) -> str:
        """Build atomic COPY INTO temporary table statement with abort-on-error."""
        return (
            f"{self._build_copy_select(staged_filename)}\n"
            "ON_ERROR = 'ABORT_STATEMENT'\n"
            "PURGE = FALSE;"
        )

    def build_idempotent_merge_sql(self) -> str:
        """
        Build duplicate-safe MERGE INTO statement keyed on
        (DEVICE_ID, PING_TIMESTAMP, MATCHED_POI_ID) matching stg_catchment_matches.sql.
        """
        return (
            f"MERGE INTO {self.target_table} AS target\n"
            "USING (\n"
            "    SELECT\n"
            "        DEVICE_ID, PING_TIMESTAMP, LATITUDE, LONGITUDE, HORIZONTAL_ACCURACY,\n"
            "        SPEED_MPS, CALCULATED_SPEED_MPS, STEP_DISTANCE_METERS, MOVEMENT_STATE,\n"
            "        NEAREST_POI, DWELL_TIME_SEC, PING_SEQUENCE, MATCHED_POI_ID,\n"
            "        MATCHED_POI_NAME, MATCHED_POI_CATEGORY, STORE_GEOFENCE_RADIUS_METERS,\n"
            "        CATCHMENT_RADIUS_METERS, DISTANCE_TO_STORE_METERS, IS_INSIDE_STORE_GEOFENCE,\n"
            "        _SOURCE_FILE, _ROW_NUMBER,\n"
            "        ROW_NUMBER() OVER (\n"
            "            PARTITION BY DEVICE_ID, PING_TIMESTAMP, MATCHED_POI_ID\n"
            "            ORDER BY DISTANCE_TO_STORE_METERS ASC, _ROW_NUMBER DESC\n"
            "        ) AS dedup_rank\n"
            f"    FROM {self.temp_table}\n"
            "    WHERE DEVICE_ID IS NOT NULL\n"
            "      AND PING_TIMESTAMP IS NOT NULL\n"
            "      AND MATCHED_POI_ID IS NOT NULL\n"
            "      AND LATITUDE BETWEEN -90.0 AND 90.0\n"
            "      AND LONGITUDE BETWEEN -180.0 AND 180.0\n"
            ") AS src\n"
            "ON target.DEVICE_ID = src.DEVICE_ID\n"
            "   AND target.PING_TIMESTAMP = src.PING_TIMESTAMP\n"
            "   AND target.MATCHED_POI_ID = src.MATCHED_POI_ID\n"
            "WHEN NOT MATCHED AND src.dedup_rank = 1 THEN\n"
            "    INSERT (\n"
            "        DEVICE_ID, PING_TIMESTAMP, LATITUDE, LONGITUDE, HORIZONTAL_ACCURACY,\n"
            "        SPEED_MPS, CALCULATED_SPEED_MPS, STEP_DISTANCE_METERS, MOVEMENT_STATE,\n"
            "        NEAREST_POI, DWELL_TIME_SEC, PING_SEQUENCE, MATCHED_POI_ID,\n"
            "        MATCHED_POI_NAME, MATCHED_POI_CATEGORY, STORE_GEOFENCE_RADIUS_METERS,\n"
            "        CATCHMENT_RADIUS_METERS, DISTANCE_TO_STORE_METERS, IS_INSIDE_STORE_GEOFENCE,\n"
            "        _SOURCE_FILE, _ROW_NUMBER\n"
            "    )\n"
            "    VALUES (\n"
            "        src.DEVICE_ID, src.PING_TIMESTAMP, src.LATITUDE, src.LONGITUDE, src.HORIZONTAL_ACCURACY,\n"
            "        src.SPEED_MPS, src.CALCULATED_SPEED_MPS, src.STEP_DISTANCE_METERS, src.MOVEMENT_STATE,\n"
            "        src.NEAREST_POI, src.DWELL_TIME_SEC, src.PING_SEQUENCE, src.MATCHED_POI_ID,\n"
            "        src.MATCHED_POI_NAME, src.MATCHED_POI_CATEGORY, src.STORE_GEOFENCE_RADIUS_METERS,\n"
            "        src.CATCHMENT_RADIUS_METERS, src.DISTANCE_TO_STORE_METERS, src.IS_INSIDE_STORE_GEOFENCE,\n"
            "        src._SOURCE_FILE, src._ROW_NUMBER\n"
            "    );"
        )

    def _ensure_target_table_exists(self, cursor: Any) -> None:
        ddl_path = BASE_DIR / "sql" / "snowflake" / "09_create_catchment_matches_raw_table.sql"
        if ddl_path.exists():
            ddl_sql = ddl_path.read_text(encoding="utf-8")
            for statement in ddl_sql.split(";"):
                stmt = statement.strip()
                upper = stmt.upper()
                if not stmt or upper.startswith("DESCRIBE") or upper.startswith("USE "):
                    continue
                cursor.execute(stmt)

    def load(self, csv_path: Optional[Path] = None, dry_run: Optional[bool] = None) -> Dict[str, Any]:
        """
        Validate processed CSV and perform either safe dry-run planning or
        controlled idempotent Snowflake MERGE loading.
        """
        target_csv = Path(csv_path or (PROCESSED_DATA_DIR / "gps_catchment_matches.csv"))
        audit = validate_catchment_matches_csv(target_csv)
        safe_mode = _is_dry_run(dry_run)
        staged_filename = target_csv.name

        put_sql = self.build_put_command(target_csv)
        temp_ddl = self.build_temp_stage_ddl()
        val_sql = self.build_validation_copy_sql(staged_filename)
        copy_sql = self.build_temp_copy_sql(staged_filename)
        merge_sql = self.build_idempotent_merge_sql()

        if safe_mode:
            logger.info(
                "Snowflake loader running in DRY_RUN mode: validated %s rows for %s (0 cloud writes).",
                audit["total_rows"],
                self.target_table,
            )
            return {
                "status": "DRY_RUN_READY",
                "target_table": self.target_table,
                "stage": self.stage_name,
                "warehouse": self.warehouse,
                "idempotency_key": ["DEVICE_ID", "PING_TIMESTAMP", "MATCHED_POI_ID"],
                "snowflake_writes_executed": False,
                "input_audit": audit,
                "connection_diagnostics": get_snowflake_status(),
                "planned_steps": [put_sql, temp_ddl, val_sql, copy_sql, merge_sql],
                "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            }

        if snowflake is None:
            raise RuntimeError("snowflake-connector-python is not installed; cannot run live Snowflake load.")

        password = os.getenv("SNOWFLAKE_PASSWORD")
        if not password:
            raise RuntimeError(
                "SNOWFLAKE_PASSWORD must be configured externally before live Snowflake loading."
            )

        conn = None
        cur = None
        try:
            conn_kwargs: Dict[str, Any] = {
                "account": self.settings["account"],
                "user": self.settings["user"],
                "password": password,
                "warehouse": self.warehouse,
                "database": self.database,
                "authenticator": self.settings.get("authenticator", "snowflake"),
                "client_session_keep_alive": False,
                "login_timeout": 25,
                "network_timeout": 60,
            }
            if self.settings.get("role"):
                conn_kwargs["role"] = self.settings["role"]

            conn = snowflake.connector.connect(**conn_kwargs)
            cur = conn.cursor()
            cur.execute(f"USE WAREHOUSE {self.warehouse};")
            cur.execute(f"USE DATABASE {self.database};")
            cur.execute(f"USE SCHEMA {self.schema_raw};")

            self._ensure_target_table_exists(cur)
            cur.execute(f"SELECT COUNT(*) FROM {self.target_table};")
            rows_before = int(cur.fetchone()[0])

            cur.execute(put_sql)
            cur.execute(temp_ddl)
            cur.execute(val_sql)
            val_errors = cur.fetchall()
            if val_errors:
                raise RuntimeError(
                    f"Snowflake pre-load validation failed with {len(val_errors)} error(s)."
                )

            cur.execute(copy_sql)
            cur.execute(merge_sql)
            merge_row = cur.fetchone()
            rows_inserted = int(merge_row[0]) if merge_row else 0

            cur.execute(f"SELECT COUNT(*) FROM {self.target_table};")
            rows_after = int(cur.fetchone()[0])

            return {
                "status": "EXECUTED",
                "target_table": self.target_table,
                "stage": self.stage_name,
                "warehouse": self.warehouse,
                "snowflake_writes_executed": True,
                "input_audit": audit,
                "rows_before": rows_before,
                "rows_inserted": rows_inserted,
                "rows_after": rows_after,
                "executed_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as exc:
            safe_msg = redact_sensitive_text(f"{type(exc).__name__}: {exc}")
            logger.error("Snowflake catchment load failed: %s", safe_msg)
            raise RuntimeError(f"Snowflake catchment load failed: {safe_msg}") from exc
        finally:
            if cur is not None:
                try:
                    cur.execute(f"ALTER WAREHOUSE {self.warehouse} SUSPEND;")
                except Exception:
                    pass
                try:
                    cur.close()
                except Exception:
                    pass
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass


def load_catchment_matches_to_snowflake(
    csv_path: Optional[Path] = None,
    dry_run: Optional[bool] = None,
    settings: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Convenience entry point to run validated idempotent Snowflake catchment loading."""
    loader = SnowflakeCatchmentLoader(settings=settings)
    return loader.load(csv_path=csv_path, dry_run=dry_run)


__all__ = [
    "REQUIRED_CATCHMENT_MATCH_COLUMNS",
    "SnowflakeCatchmentLoader",
    "SnowflakeLoader",
    "load_catchment_matches_to_snowflake",
    "validate_catchment_matches_csv",
]
