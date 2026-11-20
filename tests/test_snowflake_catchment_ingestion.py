"""
Unit Tests for Snowflake Catchment Ingestion Pipeline and DDL Scripts
Location: tests/test_snowflake_catchment_ingestion.py

Verifies:
1. CSV dataset integrity for gps_catchment_matches.csv (301,965 rows, 19 columns, 0 nulls).
2. SQL DDL definition in 09_create_catchment_matches_raw_table.sql.
3. SQL COPY INTO and validation logic in 10_load_catchment_matches.sql.
4. Pre-ingestion audit functionality in scripts/ingest_and_validate_catchment_matches.py.
"""

import unittest
import csv
from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from scripts.ingest_and_validate_catchment_matches import audit_local_csv


class TestSnowflakeCatchmentIngestion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base_dir = BASE_DIR
        cls.csv_path = cls.base_dir / "data" / "processed" / "gps_catchment_matches.csv"
        cls.ddl_path = cls.base_dir / "sql" / "snowflake" / "09_create_catchment_matches_raw_table.sql"
        cls.load_path = cls.base_dir / "sql" / "snowflake" / "10_load_catchment_matches.sql"

    def test_catchment_csv_integrity(self):
        """Verifies row count, header columns, and absence of nulls in catchment matches CSV."""
        self.assertTrue(self.csv_path.exists(), "gps_catchment_matches.csv is missing")
        audit = audit_local_csv(self.csv_path)
        self.assertEqual(audit["total_rows"], 301965)
        self.assertEqual(audit["columns_count"], 19)
        self.assertEqual(audit["null_count"], 0)
        self.assertEqual(audit["unique_devices"], 100)
        self.assertEqual(audit["unique_stores"], 10)
        self.assertEqual(audit["store_hours"], 50)
        self.assertEqual(audit["geofence_hits"], 12511)
        self.assertLessEqual(audit["max_distance_meters"], 500.0)

    def test_raw_table_ddl_syntax(self):
        """Verifies SQL DDL script 09 defines RAW table and compatibility view."""
        self.assertTrue(self.ddl_path.exists(), "09_create_catchment_matches_raw_table.sql is missing")
        content = self.ddl_path.read_text(encoding="utf-8").upper()

        self.assertIn("CREATE TABLE IF NOT EXISTS GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW", content)
        self.assertIn("DEVICE_ID", content)
        self.assertIn("PING_TIMESTAMP", content)
        self.assertIn("LATITUDE", content)
        self.assertIn("LONGITUDE", content)
        self.assertIn("MATCHED_POI_ID", content)
        self.assertIn("DISTANCE_TO_STORE_METERS", content)
        self.assertIn("IS_INSIDE_STORE_GEOFENCE", content)
        self.assertIn("CREATE VIEW IF NOT EXISTS GEOPULSE_DB.RAW.RAW_GPS_CATCHMENT_MATCHES", content)

    def test_load_script_syntax_and_validation(self):
        """Verifies SQL loading script 10 includes pre-load validation and production COPY."""
        self.assertTrue(self.load_path.exists(), "10_load_catchment_matches.sql is missing")
        content = self.load_path.read_text(encoding="utf-8").upper()

        self.assertIn("TEMPORARY TABLE IF NOT EXISTS GEOPULSE_DB.RAW.CATCHMENT_MATCHES_VALIDATION_TMP", content)
        self.assertIn("VALIDATION_MODE = 'RETURN_ERRORS'", content)
        self.assertIn("COPY INTO GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW", content)
        self.assertIn("ON_ERROR = 'ABORT_STATEMENT'", content)
        self.assertIn("PATTERN = '.*GPS_CATCHMENT_MATCHES[.]CSV([.]GZ)?'", content)


if __name__ == "__main__":
    unittest.main()
