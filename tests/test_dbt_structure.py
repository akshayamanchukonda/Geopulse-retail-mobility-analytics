"""
Unit Tests for dbt Project Configuration and Model Files
Validates YAML structure, SQL model presence, source configurations, macros, and Jinja DAG dependencies.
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
            self.assertIn("GPS_PINGS_RAW", content)

    def test_sql_models_exist_and_reference_dag(self):
        stg_file = DBT_DIR / "models" / "staging" / "stg_gps_pings.sql"
        int_file = DBT_DIR / "models" / "intermediate" / "int_device_movement.sql"
        mart_file = DBT_DIR / "models" / "marts" / "fct_device_mobility.sql"
        retail_mart_file = DBT_DIR / "models" / "marts" / "mart_retail_poi_dwell.sql"

        self.assertTrue(stg_file.exists(), "stg_gps_pings.sql is missing")
        self.assertTrue(int_file.exists(), "int_device_movement.sql is missing")
        self.assertTrue(mart_file.exists(), "fct_device_mobility.sql is missing")
        self.assertTrue(retail_mart_file.exists(), "mart_retail_poi_dwell.sql is missing")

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

        with open(retail_mart_file, "r", encoding="utf-8") as f:
            retail_mart_sql = f.read()
            self.assertIn("ref('fct_device_mobility')", retail_mart_sql)
            self.assertIn("poi_daily_sk", retail_mart_sql)

    def test_schema_yaml_definitions(self):
        stg_yaml = DBT_DIR / "models" / "staging" / "staging_schema.yml"
        int_yaml = DBT_DIR / "models" / "intermediate" / "intermediate_schema.yml"
        mart_yaml = DBT_DIR / "models" / "marts" / "mart_schema.yml"

        self.assertTrue(stg_yaml.exists(), "staging_schema.yml is missing")
        self.assertTrue(int_yaml.exists(), "intermediate_schema.yml is missing")
        self.assertTrue(mart_yaml.exists(), "mart_schema.yml is missing")

        with open(mart_yaml, "r", encoding="utf-8") as f:
            content = f.read()
            self.assertIn("fct_device_mobility", content)
            self.assertIn("mart_retail_poi_dwell", content)

    def test_singular_sql_tests_exist(self):
        tests_dir = DBT_DIR / "tests"
        self.assertTrue(tests_dir.exists(), "tests directory is missing")

        expected_tests = [
            "assert_valid_coordinates.sql",
            "assert_no_duplicate_pings.sql",
            "assert_chronological_timestamps.sql",
            "assert_kinematic_speed_bounds.sql",
            "assert_valid_geography_location.sql",
        ]

        for test_name in expected_tests:
            test_path = tests_dir / test_name
            self.assertTrue(test_path.exists(), f"Singular test {test_name} is missing")
            with open(test_path, "r", encoding="utf-8") as f:
                content = f.read()
                self.assertIn("SELECT", content)

    def test_generate_schema_name_macro_exists(self):
        macro_file = DBT_DIR / "macros" / "generate_schema_name.sql"
        self.assertTrue(macro_file.exists(), "macros/generate_schema_name.sql is missing")
        with open(macro_file, "r", encoding="utf-8") as f:
            content = f.read()
            self.assertIn("generate_schema_name", content)
            self.assertIn("custom_schema_name", content)


if __name__ == "__main__":
    unittest.main()
