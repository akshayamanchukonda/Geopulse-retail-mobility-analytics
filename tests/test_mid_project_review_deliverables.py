"""
Unit Tests for Mid-Project Review Deliverables
Validates full-day GPS synthesis, Sedona spatial matches, diurnal traffic spikes,
1-million-point scalability artifacts, and strict preservation of existing Week 1 & 2 data.
"""

import os
import unittest
from pathlib import Path
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class TestMidProjectReviewDeliverables(unittest.TestCase):
    """Integrity and correctness tests for the Mid-Project Review deliverables."""

    def test_original_week1_and_week2_datasets_preserved(self):
        """Verify that existing Week 1 and Week 2 files were never modified or corrupted."""
        sample_csv = PROJECT_ROOT / "data" / "sample" / "sample_gps_pings.csv"
        standard_csv = PROJECT_ROOT / "data" / "raw" / "gps_telemetry_standard.csv"
        large_csv = PROJECT_ROOT / "data" / "raw" / "gps_telemetry_large.csv"
        matches_csv = PROJECT_ROOT / "data" / "processed" / "gps_catchment_matches.csv"
        ref_csv = PROJECT_ROOT / "data" / "processed" / "reference_hourly_visitors.csv"

        self.assertTrue(sample_csv.exists(), "sample_gps_pings.csv missing")
        self.assertTrue(standard_csv.exists(), "gps_telemetry_standard.csv missing")
        self.assertTrue(large_csv.exists(), "gps_telemetry_large.csv missing")
        self.assertTrue(matches_csv.exists(), "gps_catchment_matches.csv missing")
        self.assertTrue(ref_csv.exists(), "reference_hourly_visitors.csv missing")

        # Check line counts without reading all into memory
        with open(sample_csv, "r", encoding="utf-8") as f:
            self.assertEqual(sum(1 for _ in f) - 1, 1846)

        with open(standard_csv, "r", encoding="utf-8") as f:
            self.assertEqual(sum(1 for _ in f) - 1, 48879)

        with open(ref_csv, "r", encoding="utf-8") as f:
            self.assertEqual(sum(1 for _ in f) - 1, 50)

    def test_full_day_raw_telemetry(self):
        """Verify schema, completeness, time coverage and coordinate bounds of full-day telemetry."""
        full_day_csv = PROJECT_ROOT / "data" / "raw" / "gps_telemetry_full_day.csv"
        self.assertTrue(full_day_csv.exists(), "gps_telemetry_full_day.csv missing")

        df = pd.read_csv(full_day_csv)
        self.assertGreater(len(df), 30000)
        self.assertEqual(df.isna().sum().sum(), 0, "Found null values in full-day raw telemetry")

        # Coordinates
        self.assertTrue((df["Lat"] >= 40.70).all() and (df["Lat"] <= 40.80).all())
        self.assertTrue((df["Long"] >= -74.05).all() and (df["Long"] <= -73.90).all())

        # Time coverage
        df["dt"] = pd.to_datetime(df["Timestamp"])
        hours = set(df["dt"].dt.hour)
        for h in [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20]:
            self.assertIn(h, hours, f"Hour {h} missing from full-day telemetry")

    def test_full_day_spatial_matches(self):
        """Verify spatial join correctness for full-day matches."""
        matches_csv = PROJECT_ROOT / "data" / "processed" / "gps_catchment_matches_full_day.csv"
        self.assertTrue(matches_csv.exists(), "gps_catchment_matches_full_day.csv missing")

        df = pd.read_csv(matches_csv)
        self.assertGreater(len(df), 200000)
        self.assertEqual(df.isna().sum().sum(), 0, "Found nulls in spatial matches")
        self.assertLessEqual(df["distance_to_store_meters"].max(), 500.0)
        self.assertGreaterEqual(df["distance_to_store_meters"].min(), 0.0)

        # Distinct anchors
        self.assertEqual(df["matched_poi_id"].nunique(), 10)

        # Micro-geofence hits exist
        geofence_hits = (df["is_inside_store_geofence"] == True).sum()
        self.assertGreater(geofence_hits, 1000)

    def test_traffic_period_comparison_and_spikes(self):
        """Verify morning vs evening foot-traffic surge and independent COUNT DISTINCT."""
        comp_csv = PROJECT_ROOT / "data" / "processed" / "store_traffic_period_comparison.csv"
        self.assertTrue(comp_csv.exists(), "store_traffic_period_comparison.csv missing")

        df = pd.read_csv(comp_csv)
        self.assertEqual(len(df), 10)

        for _, row in df.iterrows():
            m_vis = row["morning_unique_visitors"]
            mid_vis = row["midday_unique_visitors"]
            e_vis = row["evening_unique_visitors"]

            self.assertGreater(m_vis, 0)
            self.assertGreater(mid_vis, 0)
            self.assertGreater(e_vis, 0)

            # Evening peak surge (catchment)
            self.assertGreater(e_vis, m_vis, f"Store {row['store_name']} did not show evening surge")
            self.assertEqual(row["peak_traffic_period"], "Evening")

            # Evening peak surge (in-store geofence)
            m_geo = row["morning_geofence_visitors"]
            e_geo = row["evening_geofence_visitors"]
            self.assertGreater(e_geo, m_geo, f"Store {row['store_name']} did not show in-store evening surge")

    def test_1m_telemetry_record_count(self):
        """Verify exactly 1,000,000 records in gps_telemetry_1m.csv."""
        csv_1m = PROJECT_ROOT / "data" / "raw" / "gps_telemetry_1m.csv"
        self.assertTrue(csv_1m.exists(), "gps_telemetry_1m.csv missing")

        # Fast line count verification
        with open(csv_1m, "r", encoding="utf-8") as f:
            header = f.readline()
            self.assertIn("DeviceID", header)
            count = sum(1 for _ in f)

        self.assertEqual(count, 1000000, f"Expected 1,000,000 records, got {count}")


if __name__ == "__main__":
    unittest.main()
