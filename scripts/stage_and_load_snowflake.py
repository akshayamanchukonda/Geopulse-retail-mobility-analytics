"""
Snowflake Staging and Loading Utility for GeoPulse
Prepares PUT commands, stage validation, COPY INTO, and spatial MERGE workflows.
Operates in safe dry-run mode by default. Never executes paid cloud operations without explicit approval.
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Dict, Optional, Any

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import SNOWFLAKE_CONFIG, RAW_DATA_DIR, SAMPLE_DATA_DIR
from src.utils.logger import get_logger

logger = get_logger("snowflake_loader")


class SnowflakeLoader:
    """
    Manages the staging and bulk ingestion workflow for GeoPulse GPS data in Snowflake.
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or SNOWFLAKE_CONFIG

    def generate_put_command(self, local_filepath: Path) -> str:
        """Generate SnowSQL PUT command to stage local file."""
        abs_path = str(local_filepath.resolve()).replace("\\", "/")
        stage_name = self.config["stage_name"]
        return f"PUT file://{abs_path} {stage_name} AUTO_COMPRESS=TRUE OVERWRITE=TRUE;"

    def generate_copy_into_command(self, staged_filename: str, dry_run_validate: bool = False) -> str:
        """Generate Snowflake COPY INTO command."""
        val_clause = "VALIDATION_MODE = 'RETURN_ERRORS'" if dry_run_validate else "ON_ERROR = 'CONTINUE'\nPURGE = FALSE"
        stage_name = self.config["stage_name"]
        return f"""COPY INTO {self.config['database']}.{self.config['schema_raw']}.RAW_GPS_PINGS (
    DEVICE_ID,
    LAT,
    LONG,
    TIMESTAMP,
    HORIZONTAL_ACCURACY,
    SPEED_MPS,
    HEADING,
    MOVEMENT_STATE,
    NEAREST_POI,
    DWELL_TIME_SEC,
    _SOURCE_FILE,
    _ROW_NUMBER
)
FROM (
    SELECT
        t.$1::VARCHAR(64),
        t.$2::NUMBER(10, 6),
        t.$3::NUMBER(10, 6),
        t.$4::TIMESTAMP_NTZ,
        t.$5::FLOAT,
        t.$6::FLOAT,
        t.$7::FLOAT,
        t.$8::VARCHAR(32),
        t.$9::VARCHAR(64),
        t.$10::INTEGER,
        METADATA$FILENAME,
        METADATA$FILE_ROW_NUMBER
    FROM {stage_name}/{staged_filename} t
)
FILE_FORMAT = (FORMAT_NAME = '{self.config['database']}.{self.config['schema_raw']}.CSV_FORMAT_GEOPULSE')
{val_clause};"""

    def generate_geography_merge_command(self) -> str:
        """Generate STAGING ELT MERGE statement converting Lat/Long to ST_MAKEPOINT(Long, Lat)."""
        return f"""MERGE INTO {self.config['database']}.{self.config['schema_staging']}.STG_GPS_PINGS AS target
USING (
    SELECT
        DEVICE_ID,
        LAT,
        LONG,
        TIMESTAMP,
        ST_MAKEPOINT(LONG, LAT) AS LOCATION_GEO,
        HORIZONTAL_ACCURACY,
        SPEED_MPS,
        HEADING,
        MOVEMENT_STATE,
        NEAREST_POI,
        DWELL_TIME_SEC,
        _SOURCE_FILE,
        ROW_NUMBER() OVER (PARTITION BY DEVICE_ID, TIMESTAMP ORDER BY _INGESTED_AT DESC) AS dedup_rank
    FROM {self.config['database']}.{self.config['schema_raw']}.RAW_GPS_PINGS
    WHERE LAT BETWEEN -90.0 AND 90.0
      AND LONG BETWEEN -180.0 AND 180.0
      AND DEVICE_ID IS NOT NULL
      AND TIMESTAMP IS NOT NULL
) AS src
ON target.DEVICE_ID = src.DEVICE_ID AND target.TIMESTAMP = src.TIMESTAMP
WHEN NOT MATCHED AND src.dedup_rank = 1 THEN
    INSERT (DEVICE_ID, LAT, LONG, TIMESTAMP, LOCATION_GEO, HORIZONTAL_ACCURACY, SPEED_MPS, HEADING, MOVEMENT_STATE, NEAREST_POI, DWELL_TIME_SEC, _SOURCE_FILE)
    VALUES (src.DEVICE_ID, src.LAT, src.LONG, src.TIMESTAMP, src.LOCATION_GEO, src.HORIZONTAL_ACCURACY, src.SPEED_MPS, src.HEADING, src.MOVEMENT_STATE, src.NEAREST_POI, src.DWELL_TIME_SEC, src._SOURCE_FILE);"""

    def run_dry_run(self, local_filepath: Path) -> None:
        """Print complete SQL workflow without executing against cloud."""
        if not local_filepath.exists():
            raise FileNotFoundError(f"File not found: {local_filepath}")

        staged_name = local_filepath.name
        put_cmd = self.generate_put_command(local_filepath)
        val_copy = self.generate_copy_into_command(staged_name, dry_run_validate=True)
        prod_copy = self.generate_copy_into_command(staged_name, dry_run_validate=False)
        merge_cmd = self.generate_geography_merge_command()

        print("\n" + "=" * 70)
        print("GEOPULSE SNOWFLAKE LOADING WORKFLOW (DRY-RUN / LOCAL MODE)")
        print("=" * 70)
        print(f"Target Database   : {self.config['database']}")
        print(f"Target Stage      : {self.config['stage_name']}")
        print(f"Input File        : {local_filepath} ({local_filepath.stat().st_size / (1024*1024):.2f} MB)")
        print("\n--- STEP 1: SNOWSQL STAGING COMMAND ---")
        print(put_cmd)
        print("\n--- STEP 2: COPY INTO VALIDATION (DRY RUN) ---")
        print(val_copy)
        print("\n--- STEP 3: PRODUCTION COPY INTO RAW TABLE ---")
        print(prod_copy)
        print("\n--- STEP 4: SPATIAL STAGING MERGE (ST_MAKEPOINT) ---")
        print(merge_cmd)
        print("\n" + "=" * 70)
        print("NOTE: Cloud execution was bypassed in accordance with project safety rules.")
        print("To execute against Snowflake, verify credentials in .env and run with --execute.")
        print("=" * 70 + "\n")


def main():
    parser = argparse.ArgumentParser(description="GeoPulse Snowflake Staging & Loading Workflow")
    parser.add_argument("--file", type=str, default=None, help="Path to local GPS CSV file")
    parser.add_argument("--execute", action="store_true", help="Execute against live Snowflake (requires credentials & approval)")
    args = parser.parse_args()

    input_file = Path(args.file) if args.file else (SAMPLE_DATA_DIR / "sample_gps_pings.csv")
    if not input_file.exists():
        input_file = RAW_DATA_DIR / "gps_telemetry_standard.csv"

    loader = SnowflakeLoader()
    if args.execute:
        logger.warning("Live Snowflake execution requested. Checking credentials...")
        if not loader.config.get("password"):
            print("ERROR: SNOWFLAKE_PASSWORD is not set in environment or .env file. Aborting cloud execution.")
            sys.exit(1)
        print("Snowflake credentials found. Awaiting explicit user approval before paid cloud operations.")
    else:
        loader.run_dry_run(input_file)


if __name__ == "__main__":
    main()
