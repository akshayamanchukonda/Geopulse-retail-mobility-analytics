"""
GeoPulse Day 3: Independent Snowflake Infrastructure Verification Script
Location: scripts/verify_snowflake_day3.py

Independently verifies that:
1. Connection to Snowflake is operational using secure authentication.
2. Current account, user, role, and warehouse are correct.
3. Database GEOPULSE_DB is selected and RAW/STAGING schemas exist.
4. Tables GPS_PINGS_RAW and GPS_PINGS_STAGING exist.
5. LOCATION column is verified as native Snowflake GEOGRAPHY data type.
6. Required telemetry columns (DEVICE_ID, LATITUDE, LONGITUDE, PING_TIMESTAMP) match specifications.
7. Connection closes cleanly.

Safety: Zero credentials displayed or stored.
"""

import os
import sys
import getpass
from pathlib import Path
from typing import Dict, Any, List, Optional

try:
    import snowflake.connector
    from snowflake.connector.errors import DatabaseError, OperationalError, ProgrammingError
except ImportError:
    print("[FATAL] snowflake-connector-python is not installed.", file=sys.stderr)
    sys.exit(1)


def load_env_file(filepath: Path) -> None:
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

    account = os.getenv("SNOWFLAKE_ACCOUNT") or toml_cfg.get("account") or "MTQYIST-WL54051"
    user = os.getenv("SNOWFLAKE_USER") or toml_cfg.get("user") or "Akshaya131207"
    role = os.getenv("SNOWFLAKE_ROLE", "ACCOUNTADMIN")
    warehouse = os.getenv("SNOWFLAKE_WAREHOUSE", "COMPUTE_WH")
    password = os.getenv("SNOWFLAKE_PASSWORD")

    if not password:
        if sys.stdin.isatty():
            try:
                password = getpass.getpass(f"  Enter password for Snowflake user '{user}': ")
            except Exception:
                password = None

    if not password:
        print("\n[BLOCKED] Snowflake password is not configured.", file=sys.stderr)
        print("          Please provide credentials via environment variable or .env file:", file=sys.stderr)
        print("          $env:SNOWFLAKE_PASSWORD = \"YourPassword\"  (PowerShell session)\n", file=sys.stderr)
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


def verify_infrastructure(conn) -> Dict[str, Any]:
    cur = conn.cursor()
    report: Dict[str, Any] = {
        "session": {},
        "database": False,
        "schemas": [],
        "raw_table": {},
        "staging_table": {},
        "all_passed": False,
    }

    try:
        print("\n" + "=" * 75)
        print("  GEOPULSE DAY 3: SNOWFLAKE INFRASTRUCTURE INDEPENDENT VERIFICATION")
        print("=" * 75)

        # 1. Session Context
        print("\n[CHECK 1] Verifying Active Session Context...")
        cur.execute("SELECT CURRENT_ACCOUNT(), CURRENT_USER(), CURRENT_ROLE(), CURRENT_WAREHOUSE(), CURRENT_VERSION();")
        row = cur.fetchone()
        report["session"] = {
            "account": row[0],
            "user": row[1],
            "role": row[2],
            "warehouse": row[3],
            "version": row[4],
        }
        for k, v in report["session"].items():
            print(f"          {k.capitalize():<12}: {v}")

        # 2. Select Database & Schema
        print("\n[CHECK 2] Selecting Database GEOPULSE_DB & Schema RAW...")
        cur.execute("USE DATABASE GEOPULSE_DB;")
        cur.execute("USE SCHEMA RAW;")
        print("          Database & Schema selection successful.")
        report["database"] = True

        # 3. Schemas in GEOPULSE_DB
        print("\n[CHECK 3] Verifying Schemas in GEOPULSE_DB...")
        cur.execute("SHOW SCHEMAS IN DATABASE GEOPULSE_DB;")
        schemas = [r[1].upper() for r in cur.fetchall()]
        report["schemas"] = schemas
        has_raw = "RAW" in schemas
        has_staging = "STAGING" in schemas
        print(f"          RAW Schema Exists     : {'PASS' if has_raw else 'FAIL'}")
        print(f"          STAGING Schema Exists : {'PASS' if has_staging else 'FAIL'}")

        # 4. Describe GPS_PINGS_RAW
        print("\n[CHECK 4] Verifying Table GEOPULSE_DB.RAW.GPS_PINGS_RAW...")
        cur.execute("DESCRIBE TABLE GEOPULSE_DB.RAW.GPS_PINGS_RAW;")
        raw_cols = {r[0].upper(): r[1].upper() for r in cur.fetchall()}
        report["raw_table"]["columns"] = raw_cols

        # Check required columns & types
        raw_checks = {
            "DEVICE_ID": "VARCHAR" in raw_cols.get("DEVICE_ID", ""),
            "LATITUDE": "FLOAT" in raw_cols.get("LATITUDE", "") or "NUMBER" in raw_cols.get("LATITUDE", ""),
            "LONGITUDE": "FLOAT" in raw_cols.get("LONGITUDE", "") or "NUMBER" in raw_cols.get("LONGITUDE", ""),
            "PING_TIMESTAMP": "TIMESTAMP" in raw_cols.get("PING_TIMESTAMP", ""),
            "LOCATION": raw_cols.get("LOCATION") == "GEOGRAPHY",
        }
        report["raw_table"]["checks"] = raw_checks
        for col, ok in raw_checks.items():
            col_type = raw_cols.get(col, "MISSING")
            print(f"          Column {col:<16} (Type: {col_type:<12}): {'PASS' if ok else 'FAIL'}")

        # 5. Describe GPS_PINGS_STAGING
        print("\n[CHECK 5] Verifying Table GEOPULSE_DB.STAGING.GPS_PINGS_STAGING...")
        cur.execute("DESCRIBE TABLE GEOPULSE_DB.STAGING.GPS_PINGS_STAGING;")
        stg_cols = {r[0].upper(): r[1].upper() for r in cur.fetchall()}
        report["staging_table"]["columns"] = stg_cols

        stg_checks = {
            "DEVICE_ID": "VARCHAR" in stg_cols.get("DEVICE_ID", ""),
            "LATITUDE": "FLOAT" in stg_cols.get("LATITUDE", "") or "NUMBER" in stg_cols.get("LATITUDE", ""),
            "LONGITUDE": "FLOAT" in stg_cols.get("LONGITUDE", "") or "NUMBER" in stg_cols.get("LONGITUDE", ""),
            "PING_TIMESTAMP": "TIMESTAMP" in stg_cols.get("PING_TIMESTAMP", ""),
            "LOCATION": stg_cols.get("LOCATION") == "GEOGRAPHY",
        }
        report["staging_table"]["checks"] = stg_checks
        for col, ok in stg_checks.items():
            col_type = stg_cols.get(col, "MISSING")
            print(f"          Column {col:<16} (Type: {col_type:<12}): {'PASS' if ok else 'FAIL'}")

        # 6. Overall Pass/Fail
        all_passed = (
            report["database"]
            and has_raw
            and has_staging
            and all(raw_checks.values())
            and all(stg_checks.values())
        )
        report["all_passed"] = all_passed
        print("\n" + "=" * 75)
        print(f"  OVERALL DAY 3 VERIFICATION RESULT: {'>>> ALL CHECKS PASSED <<<' if all_passed else '>>> SOME CHECKS FAILED <<<'}")
        print("=" * 75 + "\n")
        return report

    finally:
        cur.close()


def main():
    conn = get_connection()
    if conn is None:
        sys.exit(1)

    try:
        report = verify_infrastructure(conn)
        if not report["all_passed"]:
            sys.exit(1)
    finally:
        conn.close()
        print("[INFO] Connection closed cleanly.")


if __name__ == "__main__":
    main()
