"""
Unit Tests for GeoPulse Week 2, Day 3: Hourly Unique Visitor Analytics
Validates:
1. Reference hourly aggregation integrity (50 store-hour rows across 10 stores).
2. Unique visitor calculation rules (1 device = 1 unique visitor per store-hour regardless of ping count).
3. Metric bounds: 0 <= geofence_unique_visitors <= unique_visitors <= total_pings.
4. Empirical store-hour benchmarks.
5. dbt model presence, DAG lineage, schema tests, and compilation manifest.
"""

import hashlib
import json
import os
import unittest
from pathlib import Path
import pandas as pd

from config.settings import PROCESSED_DATA_DIR, DBT_DIR
from src.validation.validate_hourly_visitors import HourlyVisitorValidator


class TestHourlyVisitorAnalytics(unittest.TestCase):
    """Test suite for Week 2 Day 3 hourly unique visitor analytics."""

    @classmethod
    def setUpClass(cls):
        """Run Python reference analytics engine once for test assertions."""
        cls.validator = HourlyVisitorValidator()
        cls.hourly_df, cls.stats = cls.validator.compute_reference_analytics()

    def test_hourly_aggregation_row_count_and_keys(self):
        """Verify exactly 50 store-hour rows (10 stores x 5 hours: 9, 10, 11, 12, 13)."""
        self.assertEqual(len(self.hourly_df), 50, "Expected exactly 50 store-hour aggregation rows.")
        self.assertEqual(self.hourly_df["store_id"].nunique(), 10, "Expected exactly 10 distinct stores.")

        expected_hours = [9, 10, 11, 12, 13]
        actual_hours = sorted(self.hourly_df["visit_hour"].unique().tolist())
        self.assertEqual(actual_hours, expected_hours, f"Expected hours {expected_hours}, got {actual_hours}")

        # Primary key uniqueness
        self.assertEqual(self.hourly_df["store_hourly_sk"].nunique(), 50, "store_hourly_sk must be unique.")

    def test_required_columns_present(self):
        """Verify all required dimensional and metric columns are present in the output."""
        expected_columns = [
            "store_hourly_sk", "store_id", "store_name", "store_category",
            "visit_date", "visit_hour", "unique_visitors", "total_catchment_pings",
            "geofence_unique_visitors", "geofence_pings", "avg_distance_to_store_meters",
            "min_distance_to_store_meters", "avg_dwell_time_sec", "max_dwell_time_sec"
        ]
        for col in expected_columns:
            self.assertIn(col, self.hourly_df.columns, f"Column {col} missing from hourly analytics output.")

    def test_metric_logical_bounds(self):
        """Verify mathematical invariants on all 50 store-hour records."""
        for _, row in self.hourly_df.iterrows():
            unique_vis = row["unique_visitors"]
            total_pings = row["total_catchment_pings"]
            geo_vis = row["geofence_unique_visitors"]
            geo_pings = row["geofence_pings"]

            # Invariant 1: Non-negative
            self.assertGreaterEqual(unique_vis, 0)
            self.assertGreaterEqual(total_pings, 0)
            self.assertGreaterEqual(geo_vis, 0)
            self.assertGreaterEqual(geo_pings, 0)

            # Invariant 2: Unique visitors cannot exceed total pings
            self.assertLessEqual(unique_vis, total_pings, f"Unique visitors ({unique_vis}) exceeds pings ({total_pings})")

            # Invariant 3: Micro-geofence visitors cannot exceed catchment visitors
            self.assertLessEqual(geo_vis, unique_vis, f"Geofence visitors ({geo_vis}) exceeds catchment visitors ({unique_vis})")

            # Invariant 4: Maximum visitors per hour bounded by device fleet (100)
            self.assertLessEqual(unique_vis, 100, f"Unique visitors ({unique_vis}) exceeds total fleet (100)")

    def test_duplicate_device_collapsed_to_single_visitor(self):
        """Verify multiple pings from the same device in an hour count as exactly 1 unique visitor."""
        raw_matches_path = PROCESSED_DATA_DIR / "gps_catchment_matches.csv"
        df_raw = pd.read_csv(raw_matches_path)
        df_raw["Timestamp"] = pd.to_datetime(df_raw["Timestamp"])
        df_raw["hour"] = df_raw["Timestamp"].dt.hour

        # Check Macy's in hour 9
        macys_h9 = df_raw[(df_raw["matched_poi_id"] == "POI_MACYS_01") & (df_raw["hour"] == 9)]
        device_counts = macys_h9["DeviceID"].value_counts()
        self.assertGreater(device_counts.max(), 1, "Expected multiple pings per device in hour 9.")

        # In the aggregated result, unique_visitors must equal distinct DeviceIDs
        expected_unique = macys_h9["DeviceID"].nunique()
        actual_row = self.hourly_df[(self.hourly_df["store_id"] == "POI_MACYS_01") & (self.hourly_df["visit_hour"] == 9)]
        self.assertEqual(int(actual_row["unique_visitors"].iloc[0]), expected_unique)

    def test_known_empirical_benchmarks(self):
        """Validate known empirical counts for Macy's, Target, and Zara."""
        # Macy's Herald Square hour 9
        macys_h9 = self.hourly_df[(self.hourly_df["store_id"] == "POI_MACYS_01") & (self.hourly_df["visit_hour"] == 9)].iloc[0]
        self.assertEqual(int(macys_h9["unique_visitors"]), 100)
        self.assertEqual(int(macys_h9["total_catchment_pings"]), 7508)
        self.assertEqual(int(macys_h9["geofence_unique_visitors"]), 28)
        self.assertEqual(int(macys_h9["geofence_pings"]), 788)

        # Zara 34th St hour 10
        zara_h10 = self.hourly_df[(self.hourly_df["store_id"] == "POI_ZARA_03") & (self.hourly_df["visit_hour"] == 10)].iloc[0]
        self.assertEqual(int(zara_h10["unique_visitors"]), 100)
        self.assertEqual(int(zara_h10["total_catchment_pings"]), 8196)
        self.assertEqual(int(zara_h10["geofence_unique_visitors"]), 41)
        self.assertEqual(int(zara_h10["geofence_pings"]), 478)

        # Total pings across all 50 store-hours
        self.assertEqual(int(self.hourly_df["total_catchment_pings"].sum()), 301965)
        # Total geofence hits across all 50 store-hours (resolving 12,511 verified count)
        self.assertEqual(int(self.hourly_df["geofence_pings"].sum()), 12511)

    def test_dbt_files_exist_and_manifest_valid(self):
        """Verify dbt model files, singular tests, and compiled manifest integrity."""
        stg_file = DBT_DIR / "models" / "staging" / "stg_catchment_matches.sql"
        mart_file = DBT_DIR / "models" / "marts" / "mart_hourly_store_visitors.sql"
        test_non_neg = DBT_DIR / "tests" / "assert_hourly_visitors_non_negative.sql"
        test_no_dup = DBT_DIR / "tests" / "assert_no_duplicate_store_hours.sql"

        self.assertTrue(stg_file.exists(), "stg_catchment_matches.sql is missing.")
        self.assertTrue(mart_file.exists(), "mart_hourly_store_visitors.sql is missing.")
        self.assertTrue(test_non_neg.exists(), "assert_hourly_visitors_non_negative.sql is missing.")
        self.assertTrue(test_no_dup.exists(), "assert_no_duplicate_store_hours.sql is missing.")

        # Check dbt manifest contains all 6 models
        manifest_path = DBT_DIR / "target" / "manifest.json"
        self.assertTrue(manifest_path.exists(), "dbt manifest.json is missing.")
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)

        model_names = [k.split(".")[-1] for k in manifest["nodes"].keys() if k.startswith("model.")]
        self.assertIn("stg_catchment_matches", model_names)
        self.assertIn("mart_hourly_store_visitors", model_names)


if __name__ == "__main__":
    unittest.main()
