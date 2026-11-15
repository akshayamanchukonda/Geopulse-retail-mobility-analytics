"""
Unit Tests for Snowflake Day 3 Infrastructure Scripts and Verification Logic
Validates that SQL scripts, DDL structures, schemas, and table definitions
satisfy all Week 1 Day 3 GeoPulse requirements.
"""

import unittest
from pathlib import Path


class TestSnowflakeDay3Structure(unittest.TestCase):
    """Test suite verifying Day 3 Snowflake DDL and Python infrastructure scripts."""

    @classmethod
    def setUpClass(cls):
        cls.base_dir = Path(__file__).resolve().parent.parent
        cls.sql_dir = cls.base_dir / "sql" / "snowflake"
        cls.scripts_dir = cls.base_dir / "scripts"

    def test_database_script_exists_and_idempotent(self):
        sql_file = self.sql_dir / "01_create_database.sql"
        self.assertTrue(sql_file.exists(), "01_create_database.sql is missing")
        content = sql_file.read_text(encoding="utf-8").upper()
        self.assertIn("CREATE DATABASE IF NOT EXISTS GEOPULSE_DB", content)

    def test_schema_script_defines_raw_and_staging(self):
        sql_file = self.sql_dir / "02_create_schema.sql"
        self.assertTrue(sql_file.exists(), "02_create_schema.sql is missing")
        content = sql_file.read_text(encoding="utf-8").upper()
        self.assertIn("CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.RAW", content)
        self.assertIn("CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.STAGING", content)

    def test_raw_gps_table_structure(self):
        sql_file = self.sql_dir / "03_create_raw_table.sql"
        self.assertTrue(sql_file.exists(), "03_create_raw_table.sql is missing")
        content = sql_file.read_text(encoding="utf-8").upper()
        self.assertIn("CREATE TABLE IF NOT EXISTS GEOPULSE_DB.RAW.GPS_PINGS_RAW", content)
        self.assertIn("DEVICE_ID", content)
        self.assertIn("VARCHAR(100)", content)
        self.assertIn("LATITUDE", content)
        self.assertIn("FLOAT", content)
        self.assertIn("LONGITUDE", content)
        self.assertIn("PING_TIMESTAMP", content)
        self.assertIn("TIMESTAMP_NTZ", content)
        self.assertIn("LOCATION", content)
        self.assertIn("GEOGRAPHY", content)

    def test_staging_gps_table_structure_and_st_makepoint(self):
        sql_file = self.sql_dir / "04_create_geography_points.sql"
        self.assertTrue(sql_file.exists(), "04_create_geography_points.sql is missing")
        content = sql_file.read_text(encoding="utf-8").upper()
        self.assertIn("CREATE TABLE IF NOT EXISTS GEOPULSE_DB.STAGING.GPS_PINGS_STAGING", content)
        self.assertIn("DEVICE_ID", content)
        self.assertIn("VARCHAR(100)", content)
        self.assertIn("LATITUDE", content)
        self.assertIn("LONGITUDE", content)
        self.assertIn("PING_TIMESTAMP", content)
        self.assertIn("LOCATION", content)
        self.assertIn("GEOGRAPHY", content)
        # Verify Longitude first, Latitude second in ST_MAKEPOINT
        self.assertIn("ST_MAKEPOINT(LONGITUDE, LATITUDE)", content)

    def test_day3_consolidated_script(self):
        sql_file = self.sql_dir / "day3_setup_all.sql"
        self.assertTrue(sql_file.exists(), "day3_setup_all.sql is missing")
        content = sql_file.read_text(encoding="utf-8").upper()
        self.assertIn("USE WAREHOUSE COMPUTE_WH", content)
        self.assertIn("CREATE DATABASE IF NOT EXISTS GEOPULSE_DB", content)
        self.assertIn("CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.RAW", content)
        self.assertIn("CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.STAGING", content)
        self.assertIn("GPS_PINGS_RAW", content)
        self.assertIn("GPS_PINGS_STAGING", content)
        self.assertIn("GEOPULSE_RAW_STAGE", content)
        self.assertIn("CSV_FORMAT_GEOPULSE", content)

    def test_setup_and_verify_scripts_exist_with_safe_auth(self):
        setup_script = self.scripts_dir / "setup_snowflake_day3.py"
        verify_script = self.scripts_dir / "verify_snowflake_day3.py"
        self.assertTrue(setup_script.exists(), "setup_snowflake_day3.py is missing")
        self.assertTrue(verify_script.exists(), "verify_snowflake_day3.py is missing")

        setup_content = setup_script.read_text(encoding="utf-8")
        verify_content = verify_script.read_text(encoding="utf-8")

        # Zero hardcoded passwords
        self.assertNotIn("password = \"", setup_content.lower())
        self.assertNotIn("password = '", setup_content.lower())
        self.assertNotIn("password = \"", verify_content.lower())
        self.assertNotIn("password = '", verify_content.lower())

        # Checks for GEOGRAPHY verification logic
        self.assertIn("GEOGRAPHY", verify_content)
        self.assertIn("GPS_PINGS_RAW", verify_content)
        self.assertIn("GPS_PINGS_STAGING", verify_content)


if __name__ == "__main__":
    unittest.main()
