"""
Unit Tests for Snowflake Day 4 Ingestion Pipeline and Validation Scripts
Verifies data integrity of standard GPS dataset, SQL COPY INTO scripts,
spatial coordinate ordering, and ingestion pipeline definitions.
"""

import unittest
import csv
import re
import sys
from pathlib import Path

# Add scripts directory to path to import helpers
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
from scripts.ingest_and_validate_day4 import (
    check_staged_file_exists,
    verify_validation_errors,
    parse_copy_results,
)


class TestSnowflakeDay4Ingestion(unittest.TestCase):
    """Test suite verifying Day 4 ingestion pipeline and validation scripts."""

    @classmethod
    def setUpClass(cls):
        cls.base_dir = BASE_DIR
        cls.csv_path = cls.base_dir / "data" / "raw" / "gps_telemetry_standard.csv"
        cls.sql_dir = cls.base_dir / "sql" / "snowflake"
        cls.scripts_dir = cls.base_dir / "scripts"

    def test_standard_csv_dataset_integrity(self):
        self.assertTrue(self.csv_path.exists(), "Standard GPS dataset is missing")
        with open(self.csv_path, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader)
            expected_header = [
                "DeviceID", "Lat", "Long", "Timestamp",
                "HorizontalAccuracy", "Speed_mps", "Heading",
                "MovementState", "NearestPOI", "DwellTimeSec"
            ]
            self.assertEqual(header, expected_header, "CSV header columns do not match expected schema")
            row_count = sum(1 for _ in reader)
            self.assertEqual(row_count, 48879, f"Expected 48,879 records, found {row_count}")

    def test_load_script_copy_into_and_spatial_order(self):
        sql_file = self.sql_dir / "07_load_gps_data.sql"
        self.assertTrue(sql_file.exists(), "07_load_gps_data.sql is missing")
        content = sql_file.read_text(encoding="utf-8").upper()

        # Check temporary validation table
        self.assertIn("CREATE OR REPLACE TEMPORARY TABLE GEOPULSE_DB.RAW.GPS_PINGS_VALIDATION_TMP", content)
        self.assertIn("DEVICE_ID           VARCHAR(100)", content)
        self.assertIn("LATITUDE            FLOAT", content)
        self.assertIn("LONGITUDE           FLOAT", content)
        self.assertIn("DWELL_TIME_SEC      INTEGER", content)

        # Check direct COPY validation on temporary table (no transformations)
        self.assertIn("COPY INTO GEOPULSE_DB.RAW.GPS_PINGS_VALIDATION_TMP", content)
        self.assertIn("VALIDATION_MODE = 'RETURN_ERRORS'", content)

        # Check production load target and ON_ERROR = 'ABORT_STATEMENT'
        self.assertIn("COPY INTO GEOPULSE_DB.RAW.GPS_PINGS_RAW", content)
        self.assertIn("ON_ERROR = 'ABORT_STATEMENT'", content)
        # Check Longitude first ($3), Latitude second ($2)
        self.assertIn("ST_MAKEPOINT(T.$3::FLOAT, T.$2::FLOAT)", content)
        # Check stage reference and PATTERN matching
        self.assertIn("FROM @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE T", content)
        self.assertNotIn("@GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE/GPS_TELEMETRY_STANDARD.CSV", content)
        self.assertIn("PATTERN = '.*GPS_TELEMETRY_STANDARD[.]CSV([.]GZ)?'", content)
        # Check staging merge
        self.assertIn("MERGE INTO GEOPULSE_DB.STAGING.GPS_PINGS_STAGING", content)
        self.assertIn("ON TARGET.DEVICE_ID = SRC.DEVICE_ID", content)
        self.assertIn("WHEN NOT MATCHED", content)

    def test_staged_file_pattern_matching(self):
        """Verifies PATTERN correctly matches gzip-compressed and uncompressed CSVs."""
        pattern = re.compile(r'.*gps_telemetry_standard[.]csv([.]gz)?', re.IGNORECASE)

        # Must match gzip-compressed uploaded file from PUT ... AUTO_COMPRESS=TRUE
        self.assertTrue(pattern.search("gps_telemetry_standard.csv.gz"))
        self.assertTrue(pattern.search("@GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE/gps_telemetry_standard.csv.gz"))
        self.assertTrue(pattern.search("folder/subfolder/gps_telemetry_standard.csv.gz"))

        # Must match uncompressed standard CSV
        self.assertTrue(pattern.search("gps_telemetry_standard.csv"))
        self.assertTrue(pattern.search("@GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE/gps_telemetry_standard.csv"))

        # Must NOT match non-matching file names or extensions
        self.assertIsNone(pattern.search("sample_gps_pings.csv"))
        self.assertIsNone(pattern.search("gps_telemetry_standard.parquet"))
        self.assertIsNone(pattern.search("gps_telemetry_standard.json"))
        self.assertIsNone(pattern.search("other_data.csv.gz"))

    def test_stage_file_reuse_logic(self):
        """Verifies check_staged_file_exists reuses staged files without duplicate upload."""
        # Case 1: Gzipped file in stage
        staged_gz = ["geopulse_raw_stage/gps_telemetry_standard.csv.gz", "geopulse_raw_stage/other.csv"]
        exists, filename = check_staged_file_exists(staged_gz, "gps_telemetry_standard.csv")
        self.assertTrue(exists)
        self.assertIn("gps_telemetry_standard.csv.gz", filename)

        # Case 2: Uncompressed file in stage
        staged_plain = ["geopulse_raw_stage/gps_telemetry_standard.csv"]
        exists, filename = check_staged_file_exists(staged_plain, "gps_telemetry_standard.csv")
        self.assertTrue(exists)
        self.assertIn("gps_telemetry_standard.csv", filename)

        # Case 3: No matching file
        staged_other = ["geopulse_raw_stage/sample_gps_pings.csv", "geopulse_raw_stage/poi_metadata.csv"]
        exists, filename = check_staged_file_exists(staged_other, "gps_telemetry_standard.csv")
        self.assertFalse(exists)
        self.assertIsNone(filename)

        # Case 4: Empty stage
        exists, filename = check_staged_file_exists([], "gps_telemetry_standard.csv")
        self.assertFalse(exists)
        self.assertIsNone(filename)

    def test_validation_failure_handling(self):
        """Verifies verify_validation_errors enforces zero-error pass rule."""
        # 0 errors: should pass silently
        verify_validation_errors([])

        # Errors present: must raise RuntimeError
        mock_errors = [("gps_telemetry_standard.csv.gz", 15, "Invalid timestamp NTZ format")]
        with self.assertRaises(RuntimeError) as ctx:
            verify_validation_errors(mock_errors)
        self.assertIn("Pre-load validation detected 1 parsing errors", str(ctx.exception))

    def test_copy_load_result_auditing(self):
        """Verifies parse_copy_results calculates loaded/parsed counts and handles errors."""
        # Clean load result
        clean_res = [("gps_telemetry_standard.csv.gz", "LOADED", 48879, 48879, 1, 0, None, None, None, None)]
        audit = parse_copy_results(clean_res)
        self.assertEqual(audit["rows_loaded"], 48879)
        self.assertEqual(audit["rows_parsed"], 48879)
        self.assertEqual(audit["errors_seen"], 0)
        self.assertEqual(audit["copy_status"], "LOADED")

        # Erroneous load result under ABORT_STATEMENT
        err_res = [("gps_telemetry_standard.csv.gz", "LOAD_FAILED", 100, 50, 1, 5, "Type error", 10, 2, "LATITUDE")]
        with self.assertRaises(RuntimeError) as ctx:
            parse_copy_results(err_res)
        self.assertIn("Production COPY encountered 5 errors", str(ctx.exception))

    def test_staging_idempotency_and_source_uniqueness(self):
        """Verifies staging MERGE query includes deduplication and idempotency."""
        sql_file = self.sql_dir / "07_load_gps_data.sql"
        content = sql_file.read_text(encoding="utf-8").upper()

        self.assertIn("PARTITION BY DEVICE_ID, PING_TIMESTAMP", content)
        self.assertIn("ORDER BY _INGESTED_AT DESC", content)
        self.assertIn("SRC.DEDUP_RANK = 1", content)
        self.assertIn("WHEN NOT MATCHED", content)

    def test_validate_script_queries(self):
        sql_file = self.sql_dir / "08_validate_loaded_data.sql"
        self.assertTrue(sql_file.exists(), "08_validate_loaded_data.sql is missing")
        content = sql_file.read_text(encoding="utf-8").upper()

        self.assertIn("GPS_PINGS_RAW", content)
        self.assertIn("GPS_PINGS_STAGING", content)
        self.assertIn("ST_DWITHIN", content)
        self.assertIn("ST_DISTANCE", content)
        self.assertIn("TRY_TO_GEOGRAPHY", content)
        self.assertIn("OBJECT_CONSTRUCT", content)
        self.assertIn("'LINESTRING'", content)
        self.assertIn("ARRAY_AGG(ARRAY_CONSTRUCT(LONGITUDE, LATITUDE))", content)
        self.assertIn("ORDER BY PING_TIMESTAMP ASC", content)
        self.assertNotIn("ARRAY_AGG(LOCATION)", content)
        self.assertIn("COUNT_IF(DEVICE_ID IS NULL)", content)
        self.assertIn("COUNT_IF(LOCATION IS NULL)", content)

    def test_spatial_trajectory_construction_query(self):
        """Verifies spatial trajectory construction avoids ARRAY_AGG(GEOGRAPHY) error."""
        script_file = self.scripts_dir / "ingest_and_validate_day4.py"
        content = script_file.read_text(encoding="utf-8")

        # Must not aggregate GEOGRAPHY directly (causes Snowflake 001044 error)
        self.assertNotIn("ARRAY_AGG(LOCATION)", content)
        self.assertNotIn("ST_MAKELINE(ARRAY_AGG", content)

        # Must construct GeoJSON LineString from ordered coordinates
        self.assertIn("TRY_TO_GEOGRAPHY", content)
        self.assertIn("'type', 'LineString'", content)
        self.assertIn("ARRAY_AGG(ARRAY_CONSTRUCT(LONGITUDE, LATITUDE))", content)
        self.assertIn("WITHIN GROUP (ORDER BY PING_TIMESTAMP ASC)", content)
        self.assertIn("ST_ASTEXT(", content)

        # Functional simulation of trajectory coordinate construction
        sample_pings = [
            {"lon": -73.993524, "lat": 40.750942, "ts": "2026-11-12 09:21:49"},
            {"lon": -73.993110, "lat": 40.750912, "ts": "2026-11-12 09:22:16"},
            {"lon": -73.992545, "lat": 40.750879, "ts": "2026-11-12 09:22:49"},
        ]
        # Sort chronologically by timestamp
        sorted_pings = sorted(sample_pings, key=lambda p: p["ts"])
        coords = [[p["lon"], p["lat"]] for p in sorted_pings]
        geojson_linestring = {"type": "LineString", "coordinates": coords}

        self.assertEqual(geojson_linestring["type"], "LineString")
        self.assertEqual(len(geojson_linestring["coordinates"]), 3)
        self.assertEqual(geojson_linestring["coordinates"][0], [-73.993524, 40.750942])
        self.assertEqual(geojson_linestring["coordinates"][-1], [-73.992545, 40.750879])

    def test_ingestion_python_runner_security(self):
        script_file = self.scripts_dir / "ingest_and_validate_day4.py"
        self.assertTrue(script_file.exists(), "ingest_and_validate_day4.py is missing")
        content = script_file.read_text(encoding="utf-8")

        # Confirm zero hardcoded passwords
        self.assertNotIn("password = \"", content.lower())
        self.assertNotIn("password = '", content.lower())
        self.assertIn("ST_MAKEPOINT", content)
        self.assertIn("COPY INTO", content)
        self.assertIn("MERGE INTO", content)

        # Confirm stage pattern and query syntax
        self.assertIn("@GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE t", content)
        self.assertNotIn("@GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE/gps_telemetry_standard.csv", content)
        self.assertIn("PATTERN = '.*gps_telemetry_standard[.]csv([.]gz)?'", content)
        self.assertIn("GPS_PINGS_VALIDATION_TMP", content)
        self.assertIn("ON_ERROR = 'ABORT_STATEMENT'", content)


if __name__ == "__main__":
    unittest.main()
