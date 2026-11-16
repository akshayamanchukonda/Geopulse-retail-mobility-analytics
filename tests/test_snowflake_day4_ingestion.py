"""
Unit Tests for Snowflake Day 4 Ingestion Pipeline and Validation Scripts
Verifies data integrity of standard GPS dataset, SQL COPY INTO scripts,
spatial coordinate ordering, and ingestion pipeline definitions.
"""

import unittest
import csv
import re
from pathlib import Path


class TestSnowflakeDay4Ingestion(unittest.TestCase):
    """Test suite verifying Day 4 ingestion pipeline and validation scripts."""

    @classmethod
    def setUpClass(cls):
        cls.base_dir = Path(__file__).resolve().parent.parent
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

        # Check target table
        self.assertIn("COPY INTO GEOPULSE_DB.RAW.GPS_PINGS_RAW", content)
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

    def test_validate_script_queries(self):
        sql_file = self.sql_dir / "08_validate_loaded_data.sql"
        self.assertTrue(sql_file.exists(), "08_validate_loaded_data.sql is missing")
        content = sql_file.read_text(encoding="utf-8").upper()

        self.assertIn("GPS_PINGS_RAW", content)
        self.assertIn("GPS_PINGS_STAGING", content)
        self.assertIn("ST_DWITHIN", content)
        self.assertIn("ST_DISTANCE", content)
        self.assertIn("ST_MAKELINE", content)
        self.assertIn("COUNT_IF(DEVICE_ID IS NULL)", content)
        self.assertIn("COUNT_IF(LOCATION IS NULL)", content)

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


if __name__ == "__main__":
    unittest.main()
