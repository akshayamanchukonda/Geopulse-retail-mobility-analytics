"""
Test suite for Week 3 Day 1 — Store Cannibalization Analytics
Validates dbt model files, schema definitions, test SQL, and data quality rules.
"""

import os
import re
import unittest

# Repository root
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DBT_DIR = os.path.join(REPO_ROOT, 'dbt_geopulse')
MODELS_DIR = os.path.join(DBT_DIR, 'models')
TESTS_DIR = os.path.join(DBT_DIR, 'tests')


class TestCannibalizationModelFiles(unittest.TestCase):
    """Verify that all required Week 3 Day 1 model files exist and have valid structure."""

    REQUIRED_MODELS = {
        'models/intermediate/int_device_store_visits.sql': {
            'must_contain': [
                "ref('stg_catchment_matches')",
                'CATCHMENT',
                'STRICT_GEOFENCE',
                'visit_classification',
                'device_id',
                'matched_poi_id',
                'visit_date',
                'GROUP BY',
                'is_inside_store_geofence',
            ],
            'must_not_contain': ['SNOWFLAKE_PASSWORD', 'env_var.*PASSWORD'],
        },
        'models/intermediate/int_store_pair_overlap.sql': {
            'must_contain': [
                "ref('int_device_store_visits')",
                'store_a_id',
                'store_b_id',
                'shared_devices',
                'jaccard_overlap_pct',
                'store_a_overlap_pct',
                'store_b_overlap_pct',
                'a.matched_poi_id < b.matched_poi_id',
            ],
            'must_not_contain': ['SNOWFLAKE_PASSWORD'],
        },
        'models/marts/fct_store_cannibalization.sql': {
            'must_contain': [
                "ref('int_store_pair_overlap')",
                "ref('int_device_store_visits')",
                'network_unique_devices',
                'network_multi_store_devices',
                'network_multi_store_pct',
                'stores_visited >= 2',
            ],
            'must_not_contain': ['SNOWFLAKE_PASSWORD'],
        },
        'models/marts/fct_hourly_store_overlap.sql': {
            'must_contain': [
                "ref('stg_catchment_matches')",
                'visit_hour',
                'hourly_shared_devices',
                'store_a_hourly_overlap_pct',
                'store_b_hourly_overlap_pct',
                'a.matched_poi_id < b.matched_poi_id',
            ],
            'must_not_contain': ['SNOWFLAKE_PASSWORD'],
        },
    }

    def test_model_files_exist(self):
        """All 4 cannibalization model SQL files must exist."""
        for rel_path in self.REQUIRED_MODELS:
            full_path = os.path.join(DBT_DIR, rel_path)
            self.assertTrue(
                os.path.isfile(full_path),
                f"Missing model file: {rel_path}"
            )

    def test_model_files_non_empty(self):
        """All model files must have meaningful content (> 100 bytes)."""
        for rel_path in self.REQUIRED_MODELS:
            full_path = os.path.join(DBT_DIR, rel_path)
            size = os.path.getsize(full_path)
            self.assertGreater(size, 100, f"{rel_path} is too small ({size} bytes)")

    def test_model_contains_required_patterns(self):
        """Each model must contain its expected SQL patterns."""
        for rel_path, rules in self.REQUIRED_MODELS.items():
            full_path = os.path.join(DBT_DIR, rel_path)
            with open(full_path, 'r', encoding='utf-8') as f:
                content = f.read()
            for pattern in rules['must_contain']:
                self.assertIn(
                    pattern, content,
                    f"{rel_path} missing required pattern: {pattern}"
                )

    def test_no_credentials_exposed(self):
        """No model file should contain hardcoded credentials."""
        for rel_path, rules in self.REQUIRED_MODELS.items():
            full_path = os.path.join(DBT_DIR, rel_path)
            with open(full_path, 'r', encoding='utf-8') as f:
                content = f.read()
            for pattern in rules.get('must_not_contain', []):
                matches = re.findall(pattern, content, re.IGNORECASE)
                self.assertEqual(
                    len(matches), 0,
                    f"{rel_path} contains forbidden pattern: {pattern}"
                )


class TestCannibalizationTests(unittest.TestCase):
    """Verify that all required dbt test SQL files exist."""

    REQUIRED_TESTS = [
        'assert_no_duplicate_device_store_visits.sql',
        'assert_no_self_overlap_pairs.sql',
        'assert_no_duplicate_store_pairs.sql',
        'assert_overlap_pct_valid_range.sql',
        'assert_cannibalization_counts_valid.sql',
        'assert_valid_hourly_overlap.sql',
    ]

    def test_custom_test_files_exist(self):
        """All 6 custom cannibalization test files must exist."""
        for test_file in self.REQUIRED_TESTS:
            full_path = os.path.join(TESTS_DIR, test_file)
            self.assertTrue(
                os.path.isfile(full_path),
                f"Missing test file: {test_file}"
            )

    def test_custom_tests_reference_models(self):
        """Each test must contain a ref() to the appropriate model."""
        for test_file in self.REQUIRED_TESTS:
            full_path = os.path.join(TESTS_DIR, test_file)
            with open(full_path, 'r', encoding='utf-8') as f:
                content = f.read()
            self.assertRegex(
                content, r"ref\('(int_device_store_visits|int_store_pair_overlap|fct_store_cannibalization|fct_hourly_store_overlap)'\)",
                f"{test_file} must reference a cannibalization model via ref()"
            )


class TestSchemaDefinitions(unittest.TestCase):
    """Verify that schema YML files include the new model definitions."""

    def test_intermediate_schema_has_new_models(self):
        """intermediate_schema.yml must define int_device_store_visits and int_store_pair_overlap."""
        yml_path = os.path.join(MODELS_DIR, 'intermediate', 'intermediate_schema.yml')
        with open(yml_path, 'r', encoding='utf-8') as f:
            content = f.read()
        self.assertIn('int_device_store_visits', content)
        self.assertIn('int_store_pair_overlap', content)
        self.assertIn('device_store_visit_sk', content)
        self.assertIn('store_pair_sk', content)

    def test_mart_schema_has_new_models(self):
        """mart_schema.yml must define fct_store_cannibalization and fct_hourly_store_overlap."""
        yml_path = os.path.join(MODELS_DIR, 'marts', 'mart_schema.yml')
        with open(yml_path, 'r', encoding='utf-8') as f:
            content = f.read()
        self.assertIn('fct_store_cannibalization', content)
        self.assertIn('fct_hourly_store_overlap', content)
        self.assertIn('network_multi_store_pct', content)
        self.assertIn('hourly_overlap_sk', content)


class TestCanonicalStoreOrdering(unittest.TestCase):
    """Verify that store-pair models enforce canonical A < B ordering."""

    def test_overlap_model_uses_less_than(self):
        """int_store_pair_overlap must enforce a.matched_poi_id < b.matched_poi_id."""
        sql_path = os.path.join(MODELS_DIR, 'intermediate', 'int_store_pair_overlap.sql')
        with open(sql_path, 'r', encoding='utf-8') as f:
            content = f.read()
        self.assertIn('a.matched_poi_id < b.matched_poi_id', content)

    def test_hourly_model_uses_less_than(self):
        """fct_hourly_store_overlap must enforce a.matched_poi_id < b.matched_poi_id."""
        sql_path = os.path.join(MODELS_DIR, 'marts', 'fct_hourly_store_overlap.sql')
        with open(sql_path, 'r', encoding='utf-8') as f:
            content = f.read()
        self.assertIn('a.matched_poi_id < b.matched_poi_id', content)


class TestDivisionByZeroProtection(unittest.TestCase):
    """Verify that all percentage calculations handle zero denominators."""

    def test_overlap_model_safe_division(self):
        """int_store_pair_overlap must use CASE WHEN for division."""
        sql_path = os.path.join(MODELS_DIR, 'intermediate', 'int_store_pair_overlap.sql')
        with open(sql_path, 'r', encoding='utf-8') as f:
            content = f.read()
        case_count = content.count('WHEN')
        self.assertGreaterEqual(case_count, 3, "Need at least 3 CASE WHEN guards for division")

    def test_cannibalization_safe_division(self):
        """fct_store_cannibalization must use CASE WHEN for network percentage."""
        sql_path = os.path.join(MODELS_DIR, 'marts', 'fct_store_cannibalization.sql')
        with open(sql_path, 'r', encoding='utf-8') as f:
            content = f.read()
        self.assertIn('WHEN nm.network_unique_devices > 0', content)


class TestExistingModelsPreserved(unittest.TestCase):
    """Verify that existing Week 1 and Week 2 models have not been modified."""

    EXISTING_MODELS = [
        'models/staging/stg_gps_pings.sql',
        'models/staging/stg_catchment_matches.sql',
        'models/intermediate/int_device_movement.sql',
        'models/marts/fct_device_mobility.sql',
        'models/marts/mart_retail_poi_dwell.sql',
        'models/marts/mart_hourly_store_visitors.sql',
    ]

    def test_existing_models_still_exist(self):
        """All pre-existing models must still be present."""
        for rel_path in self.EXISTING_MODELS:
            full_path = os.path.join(DBT_DIR, rel_path)
            self.assertTrue(
                os.path.isfile(full_path),
                f"Existing model missing: {rel_path}"
            )

    def test_sources_yml_preserved(self):
        """sources.yml must still contain existing source tables."""
        yml_path = os.path.join(MODELS_DIR, 'sources.yml')
        with open(yml_path, 'r', encoding='utf-8') as f:
            content = f.read()
        self.assertIn('RAW_GPS_PINGS', content)
        self.assertIn('RAW_GPS_CATCHMENT_MATCHES', content)
        self.assertIn('GPS_CATCHMENT_MATCHES_RAW', content)


class TestSafetyBackup(unittest.TestCase):
    """Verify that the timestamped safety backup exists."""

    def test_backup_directory_exists(self):
        """A week3_day1_* backup directory must exist under backups/."""
        backup_root = os.path.join(REPO_ROOT, 'backups')
        if not os.path.isdir(backup_root):
            self.skipTest("No backups/ directory found")
        dirs = [d for d in os.listdir(backup_root) if d.startswith('week3_day1_')]
        self.assertGreater(len(dirs), 0, "No week3_day1_* backup directory found")


if __name__ == '__main__':
    unittest.main()
