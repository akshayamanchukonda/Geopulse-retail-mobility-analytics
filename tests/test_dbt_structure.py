"""
Unit Tests for dbt Project Configuration and Model Files
Validates YAML structure, SQL model presence, source configurations, and Jinja DAG dependencies.
"""

import unittest
from pathlib import Path

from config.settings import DBT_DIR


class TestDBTStructure(unittest.TestCase):
    """Test suite verifying dbt project integrity."""

    def test_dbt_project_file_exists(self):
        project_file = DBT_DIR / "dbt_project.yml"
        self.assertTrue(project_file.exists(), "dbt_project.yml is missing")
        with open(project_file, "r", encoding="utf-8") as f:
            content = f.read()
            self.assertIn("name:", content)
            self.assertIn("profile:", content)
            self.assertIn("geopulse", content)

    def test_sources_configuration(self):
        sources_file = DBT_DIR / "models" / "sources.yml"
        self.assertTrue(sources_file.exists(), "sources.yml is missing")
        with open(sources_file, "r", encoding="utf-8") as f:
            content = f.read()
            self.assertIn("geopulse_raw", content)
            self.assertIn("RAW_GPS_PINGS", content)

    def test_sql_models_exist_and_reference_dag(self):
        stg_file = DBT_DIR / "models" / "staging" / "stg_gps_pings.sql"
        int_file = DBT_DIR / "models" / "intermediate" / "int_device_movement.sql"
        mart_file = DBT_DIR / "models" / "marts" / "fct_device_mobility.sql"

        self.assertTrue(stg_file.exists(), "stg_gps_pings.sql is missing")
        self.assertTrue(int_file.exists(), "int_device_movement.sql is missing")
        self.assertTrue(mart_file.exists(), "fct_device_mobility.sql is missing")

        # Check DAG dependencies
        with open(stg_file, "r", encoding="utf-8") as f:
            stg_sql = f.read()
            self.assertIn("source('geopulse_raw', 'RAW_GPS_PINGS')", stg_sql)
            self.assertIn("ST_MAKEPOINT", stg_sql)

        with open(int_file, "r", encoding="utf-8") as f:
            int_sql = f.read()
            self.assertIn("ref('stg_gps_pings')", int_sql)
            self.assertIn("ST_DISTANCE", int_sql)

        with open(mart_file, "r", encoding="utf-8") as f:
            mart_sql = f.read()
            self.assertIn("ref('int_device_movement')", mart_sql)
            self.assertIn("location_geo", mart_sql)


if __name__ == "__main__":
    unittest.main()
