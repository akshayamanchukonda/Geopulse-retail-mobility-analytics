"""
GeoPulse Day 3: Snowflake Infrastructure Setup Script
Location: scripts/setup_snowflake_day3.py

Executes Day 3 DDL setup safely using Snowflake Python Connector.
Creates/verifies GEOPULSE_DB, RAW & STAGING schemas, GPS_PINGS_RAW,
GPS_PINGS_STAGING, internal stages, and file formats.

Safety & Operational Constraints:
- Authenticates via secure environment variables or ~/.snowflake/connections.toml.
- Never hardcodes or logs passwords or tokens.
- Uses existing COMPUTE_WH warehouse without creating/resuming other warehouses.
- Pre-checks existing objects before creation.
- Uses safe CREATE ... IF NOT EXISTS syntax exclusively.
- Native GEOGRAPHY points constructed with Longitude first, Latitude second.
- NO data loading (COPY INTO / PUT) - strictly Day 4 scope.
"""

import os
import sys
import getpass
from pathlib import Path
from typing import Dict, Any, List, Tuple

try:
    import snowflake.connector
    from snowflake.connector.errors import DatabaseError, OperationalError, ProgrammingError
except ImportError:
    print("[FATAL] snowflake-connector-python is not installed in the active virtual environment.", file=sys.stderr)
    sys.exit(1)


def load_env_file(filepath: Path) -> None:
    """Lightweight .env file loader."""
    if not filepath.exists():
        return
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip("'\"")
                if k not in os.environ:
                    os.environ[k] = v
    except Exception:
        pass


def read_connections_toml() -> Dict[str, str]:
    """Parse ~/.snowflake/connections.toml for default connection settings."""
    cfg_file = Path.home() / ".snowflake" / "connections.toml"
    cfg: Dict[str, str] = {}
    if not cfg_file.exists():
        return cfg
    try:
        with open(cfg_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    cfg[k.strip().lower()] = v.strip().strip("'\"")
    except Exception:
        pass
    return cfg


def get_connection():
    base_dir = Path(__file__).resolve().parent.parent
    load_env_file(base_dir / ".env")
    toml_cfg = read_connections_toml()

    account = (
        os.getenv("SNOWFLAKE_ACCOUNT")
        or toml_cfg.get("account")
        or "MTQYIST-WL54051"
    )
    user = (
        os.getenv("SNOWFLAKE_USER")
        or toml_cfg.get("user")
        or "Akshaya131207"
    )
    role = os.getenv("SNOWFLAKE_ROLE", "ACCOUNTADMIN")
    warehouse = os.getenv("SNOWFLAKE_WAREHOUSE", "COMPUTE_WH")
    password = os.getenv("SNOWFLAKE_PASSWORD")

    print("\n" + "=" * 75, flush=True)
    print("  GEOPULSE SNOWFLAKE INFRASTRUCTURE SETUP – DAY 3", flush=True)
    print("=" * 75, flush=True)
    print(f"  Target Account    : {account}", flush=True)
    print(f"  Target User       : {user}", flush=True)
    print(f"  Target Role       : {role}", flush=True)
    print(f"  Target Warehouse  : {warehouse}", flush=True)
    print("-" * 75, flush=True)

    if not password:
        if sys.stdin.isatty():
            try:
                password = getpass.getpass(f"  Enter password for Snowflake user '{user}': ")
            except Exception:
                password = None

    if not password:
        print("\n[BLOCKED] Snowflake password is not configured.", file=sys.stderr)
        print("          Please provide credentials securely via environment variable or .env file:", file=sys.stderr)
        print("          $env:SNOWFLAKE_PASSWORD = \"YourPassword\"  (PowerShell session)", file=sys.stderr)
        print("          or add SNOWFLAKE_PASSWORD to a local gitignored .env file.\n", file=sys.stderr)
        return None

    try:
        conn = snowflake.connector.connect(
            account=account,
            user=user,
            password=password,
            role=role,
            warehouse=warehouse,
            authenticator="snowflake",
            login_timeout=30,
        )
        return conn
    except DatabaseError as e:
        print(f"\n[FATAL] Snowflake connection failed: {e}", file=sys.stderr)
        return None


def run_sql(cursor, sql: str, description: str = "") -> List[Tuple]:
    if description:
        print(f"  [EXEC] {description}...", flush=True)
    cursor.execute(sql)
    try:
        return cursor.fetchall()
    except Exception:
        return []


def setup_infrastructure(conn) -> bool:
    cur = conn.cursor()
    try:
        # Step 0: Context Verification
        print("\n1. Verifying Session Context...", flush=True)
        ctx = run_sql(cur, "SELECT CURRENT_ACCOUNT(), CURRENT_USER(), CURRENT_ROLE(), CURRENT_WAREHOUSE(), CURRENT_VERSION();")
        if ctx:
            acc, usr, role, wh, ver = ctx[0]
            print(f"     Account   : {acc}")
            print(f"     User      : {usr}")
            print(f"     Role      : {role}")
            print(f"     Warehouse : {wh}")
            print(f"     Version   : {ver}")

        # Step 1: Pre-Check Existing Objects
        print("\n2. Pre-Checking Existing Database Objects...", flush=True)
        dbs = [r[1] for r in run_sql(cur, "SHOW DATABASES LIKE 'GEOPULSE_DB';")]
        db_exists = "GEOPULSE_DB" in dbs
        print(f"     GEOPULSE_DB exists: {db_exists}")

        # Step 2: Database Creation
        print("\n3. Creating Database...", flush=True)
        run_sql(cur, """
        CREATE DATABASE IF NOT EXISTS GEOPULSE_DB
            COMMENT = 'GeoPulse Retail Mobility Analytics Database - Week 1 Ingestion and Spatial Transformations'
            DATA_RETENTION_TIME_IN_DAYS = 1;
        """, "CREATE DATABASE IF NOT EXISTS GEOPULSE_DB")

        run_sql(cur, "USE DATABASE GEOPULSE_DB;")

        # Step 3: Schemas Creation
        print("\n4. Creating Schemas...", flush=True)
        run_sql(cur, """
        CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.RAW
            COMMENT = 'Raw landing zone for external GPS telemetry pings directly loaded from stage';
        """, "CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.RAW")

        run_sql(cur, """
        CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.STAGING
            COMMENT = 'Cleansed staging layer containing GEOGRAPHY points, validated coordinates, and deduplicated records';
        """, "CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.STAGING")

        run_sql(cur, """
        CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.ANALYTICS
            COMMENT = 'Curated dimensional and analytical models for retail mobility reporting and Kepler.gl visualization';
        """, "CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.ANALYTICS")

        # Step 4: File Formats
        print("\n5. Creating File Formats...", flush=True)
        run_sql(cur, """
        CREATE FILE FORMAT IF NOT EXISTS GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE
            TYPE = 'CSV'
            FIELD_DELIMITER = ','
            RECORD_DELIMITER = '\\n'
            SKIP_HEADER = 1
            FIELD_OPTIONALLY_ENCLOSED_BY = '\"'
            TRIM_SPACE = TRUE
            ERROR_ON_COLUMN_COUNT_MISMATCH = FALSE
            NULL_IF = ('', 'NULL', 'null', 'None')
            DATE_FORMAT = 'AUTO'
            TIMESTAMP_FORMAT = 'AUTO'
            COMMENT = 'CSV file format for ingesting synthetic mobile GPS telemetry pings';
        """, "CREATE FILE FORMAT CSV_FORMAT_GEOPULSE")

        run_sql(cur, """
        CREATE FILE FORMAT IF NOT EXISTS GEOPULSE_DB.RAW.PARQUET_FORMAT_GEOPULSE
            TYPE = 'PARQUET'
            COMPRESSION = 'SNAPPY'
            COMMENT = 'Parquet file format for processed columnar telemetry ingestion';
        """, "CREATE FILE FORMAT PARQUET_FORMAT_GEOPULSE")

        # Step 5: Stage Creation
        print("\n6. Creating Stage...", flush=True)
        run_sql(cur, """
        CREATE STAGE IF NOT EXISTS GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE
            DIRECTORY = (ENABLE = TRUE)
            FILE_FORMAT = GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE
            COMMENT = 'Snowflake internal stage for loading raw mobile GPS ping telemetry files';
        """, "CREATE STAGE GEOPULSE_RAW_STAGE")

        # Step 6: Raw GPS Table
        print("\n7. Creating Raw GPS Table...", flush=True)
        run_sql(cur, """
        CREATE TABLE IF NOT EXISTS GEOPULSE_DB.RAW.GPS_PINGS_RAW (
            DEVICE_ID               VARCHAR(100)        NOT NULL COMMENT 'Pseudonymous mobile device identifier',
            LATITUDE                FLOAT               NOT NULL COMMENT 'WGS-84 latitude coordinate in decimal degrees',
            LONGITUDE               FLOAT               NOT NULL COMMENT 'WGS-84 longitude coordinate in decimal degrees',
            PING_TIMESTAMP          TIMESTAMP_NTZ       NOT NULL COMMENT 'Recorded observation timestamp in UTC',
            LOCATION                GEOGRAPHY                    COMMENT 'WGS-84 Geography Point: ST_MAKEPOINT(LONGITUDE, LATITUDE)',
            HORIZONTAL_ACCURACY     FLOAT                        COMMENT 'GPS horizontal accuracy estimate in meters',
            SPEED_MPS               FLOAT                        COMMENT 'Observed instantaneous speed in meters per second',
            HEADING                 FLOAT                        COMMENT 'Azimuth / travel direction in degrees (0.0 to 359.9)',
            MOVEMENT_STATE          VARCHAR(32)                  COMMENT 'Movement state category: DWELLING, WALKING, TRANSITING',
            NEAREST_POI             VARCHAR(64)                  COMMENT 'Closest retail Point of Interest identifier',
            DWELL_TIME_SEC          INTEGER                      COMMENT 'Cumulative dwell duration in seconds at current location',
            _INGESTED_AT            TIMESTAMP_NTZ       DEFAULT CURRENT_TIMESTAMP() COMMENT 'Snowflake UTC timestamp when record was loaded',
            _SOURCE_FILE            VARCHAR(256)                 COMMENT 'Staged file name from which record was ingested',
            _ROW_NUMBER             INTEGER                      COMMENT 'File row number for lineage tracking'
        )
        COMMENT = 'Raw landing table for mobile device GPS pings loaded from Snowflake internal stages';
        """, "CREATE TABLE IF NOT EXISTS GEOPULSE_DB.RAW.GPS_PINGS_RAW")

        run_sql(cur, """
        CREATE VIEW IF NOT EXISTS GEOPULSE_DB.RAW.RAW_GPS_PINGS AS
        SELECT
            DEVICE_ID,
            LATITUDE AS LAT,
            LONGITUDE AS LONG,
            PING_TIMESTAMP AS TIMESTAMP,
            LOCATION,
            HORIZONTAL_ACCURACY,
            SPEED_MPS,
            HEADING,
            MOVEMENT_STATE,
            NEAREST_POI,
            DWELL_TIME_SEC,
            _INGESTED_AT,
            _SOURCE_FILE,
            _ROW_NUMBER
        FROM GEOPULSE_DB.RAW.GPS_PINGS_RAW;
        """, "CREATE VIEW IF NOT EXISTS GEOPULSE_DB.RAW.RAW_GPS_PINGS")

        # Step 7: Staging GPS Table
        print("\n8. Creating Staging GPS Table...", flush=True)
        run_sql(cur, """
        CREATE TABLE IF NOT EXISTS GEOPULSE_DB.STAGING.GPS_PINGS_STAGING (
            DEVICE_ID               VARCHAR(100)        NOT NULL COMMENT 'Pseudonymous mobile device identifier',
            LATITUDE                FLOAT               NOT NULL COMMENT 'Validated WGS-84 latitude coordinate',
            LONGITUDE               FLOAT               NOT NULL COMMENT 'Validated WGS-84 longitude coordinate',
            PING_TIMESTAMP          TIMESTAMP_NTZ       NOT NULL COMMENT 'Validated observation timestamp in UTC',
            LOCATION                GEOGRAPHY           NOT NULL COMMENT 'Validated WGS-84 Geography Point: ST_MAKEPOINT(LONGITUDE, LATITUDE)',
            HORIZONTAL_ACCURACY     FLOAT                        COMMENT 'GPS horizontal accuracy estimate in meters',
            SPEED_MPS               FLOAT                        COMMENT 'Instantaneous speed in meters per second',
            HEADING                 FLOAT                        COMMENT 'Azimuth / travel heading in degrees (0.0 to 359.9)',
            MOVEMENT_STATE          VARCHAR(32)                  COMMENT 'Movement state category: DWELLING, WALKING, TRANSITING',
            NEAREST_POI             VARCHAR(64)                  COMMENT 'Closest retail Point of Interest identifier',
            DWELL_TIME_SEC          INTEGER                      COMMENT 'Cumulative dwell duration in seconds at current location',
            OBSERVATION_DATE        DATE                AS (TO_DATE(PING_TIMESTAMP)),
            OBSERVATION_HOUR        INTEGER             AS (DATE_PART('HOUR', PING_TIMESTAMP)),
            _PROCESSED_AT           TIMESTAMP_NTZ       DEFAULT CURRENT_TIMESTAMP(),
            _SOURCE_FILE            VARCHAR(256),
            CONSTRAINT PK_GPS_PINGS_STAGING PRIMARY KEY (DEVICE_ID, PING_TIMESTAMP)
        )
        CLUSTER BY (DATE(PING_TIMESTAMP), NEAREST_POI)
        COMMENT = 'Cleansed GPS telemetry staging table with native GEOGRAPHY point geometry and temporal clustering';
        """, "CREATE TABLE IF NOT EXISTS GEOPULSE_DB.STAGING.GPS_PINGS_STAGING")

        run_sql(cur, """
        CREATE VIEW IF NOT EXISTS GEOPULSE_DB.STAGING.STG_GPS_PINGS AS
        SELECT
            DEVICE_ID,
            LATITUDE AS LAT,
            LONGITUDE AS LONG,
            PING_TIMESTAMP AS TIMESTAMP,
            LOCATION AS LOCATION_GEO,
            HORIZONTAL_ACCURACY,
            SPEED_MPS,
            HEADING,
            MOVEMENT_STATE,
            NEAREST_POI,
            DWELL_TIME_SEC,
            OBSERVATION_DATE,
            OBSERVATION_HOUR,
            _PROCESSED_AT,
            _SOURCE_FILE
        FROM GEOPULSE_DB.STAGING.GPS_PINGS_STAGING;
        """, "CREATE VIEW IF NOT EXISTS GEOPULSE_DB.STAGING.STG_GPS_PINGS")

        # Step 8: POI Dimension Table
        print("\n9. Creating Retail POI Dimension Table...", flush=True)
        run_sql(cur, """
        CREATE TABLE IF NOT EXISTS GEOPULSE_DB.ANALYTICS.DIM_RETAIL_POI (
            POI_ID                  VARCHAR(64)         NOT NULL,
            POI_NAME                VARCHAR(128)        NOT NULL,
            CATEGORY                VARCHAR(64)         NOT NULL,
            LATITUDE                FLOAT               NOT NULL,
            LONGITUDE               FLOAT               NOT NULL,
            RADIUS_METERS           FLOAT               NOT NULL,
            FLOOR_LEVELS            INTEGER             DEFAULT 1,
            BASE_DWELL_MIN_MINUTES  FLOAT,
            BASE_DWELL_MAX_MINUTES  FLOAT,
            VISIT_PROBABILITY       FLOAT,
            STORE_CENTER            GEOGRAPHY           COMMENT 'ST_MAKEPOINT(LONGITUDE, LATITUDE)',
            STORE_BOUNDARY          GEOGRAPHY           COMMENT 'ST_BUFFER(STORE_CENTER, RADIUS_METERS)',
            CONSTRAINT PK_DIM_RETAIL_POI PRIMARY KEY (POI_ID)
        )
        COMMENT = 'Dimension table representing retail stores, anchor establishments, and geofence polygons';
        """, "CREATE TABLE IF NOT EXISTS GEOPULSE_DB.ANALYTICS.DIM_RETAIL_POI")

        print("\n[SUCCESS] Day 3 Snowflake infrastructure setup completed successfully!", flush=True)
        return True

    finally:
        cur.close()


def main():
    conn = get_connection()
    if conn is None:
        sys.exit(1)

    try:
        success = setup_infrastructure(conn)
        if not success:
            sys.exit(1)
    finally:
        conn.close()
        print("\n[INFO] Snowflake connection closed cleanly.", flush=True)


if __name__ == "__main__":
    main()
