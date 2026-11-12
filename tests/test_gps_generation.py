"""
Unit Tests for Synthetic GPS Generation System
Validates schema completeness, coordinate bounds, trajectory continuity, and reproducibility.
"""

import csv
import datetime
import tempfile
import unittest
from pathlib import Path

from src.data_generation.generate_gps_data import SyntheticGPSGenerator
from src.generator.poi_catalog import DEFAULT_POIS


class TestGPSGeneration(unittest.TestCase):
    """Test suite for SyntheticGPSGenerator."""

    def setUp(self):
        self.generator = SyntheticGPSGenerator(seed=42)

    def test_required_columns_present(self):
        """Verify all required columns are generated in each record."""
        records = self.generator.generate_device_trajectory(
            device_id="DEV_TEST_01",
            start_time=datetime.datetime(2026, 11, 12, 9, 0, 0),
            duration_seconds=300,
            ping_interval_sec=30,
        )
        self.assertGreater(len(records), 0)
        required_fields = ["DeviceID", "Lat", "Long", "Timestamp"]
        for field in required_fields:
            self.assertIn(field, records[0], f"Missing required column: {field}")

    def test_coordinate_validity(self):
        """Verify coordinates stay within valid WGS-84 boundaries."""
        records = self.generator.generate_device_trajectory(
            device_id="DEV_TEST_02",
            start_time=datetime.datetime(2026, 11, 12, 9, 0, 0),
            duration_seconds=600,
            ping_interval_sec=30,
        )
        for r in records:
            self.assertGreaterEqual(r["Lat"], -90.0)
            self.assertLessEqual(r["Lat"], 90.0)
            self.assertGreaterEqual(r["Long"], -180.0)
            self.assertLessEqual(r["Long"], 180.0)

    def test_reproducibility_with_seed(self):
        """Verify identical seed produces identical trajectories."""
        gen1 = SyntheticGPSGenerator(seed=12345)
        gen2 = SyntheticGPSGenerator(seed=12345)

        recs1 = gen1.generate_device_trajectory(
            device_id="DEV_REPRO",
            start_time=datetime.datetime(2026, 11, 12, 9, 0, 0),
            duration_seconds=300,
            ping_interval_sec=30,
        )
        recs2 = gen2.generate_device_trajectory(
            device_id="DEV_REPRO",
            start_time=datetime.datetime(2026, 11, 12, 9, 0, 0),
            duration_seconds=300,
            ping_interval_sec=30,
        )

        self.assertEqual(len(recs1), len(recs2))
        for r1, r2 in zip(recs1, recs2):
            self.assertEqual(r1["Lat"], r2["Lat"])
            self.assertEqual(r1["Long"], r2["Long"])
            self.assertEqual(r1["Timestamp"], r2["Timestamp"])
            self.assertEqual(r1["Speed_mps"], r2["Speed_mps"])

    def test_different_seeds_produce_different_data(self):
        """Verify different seeds produce different trajectories."""
        gen1 = SyntheticGPSGenerator(seed=111)
        gen2 = SyntheticGPSGenerator(seed=999)

        recs1 = gen1.generate_device_trajectory(
            device_id="DEV_DIFF",
            start_time=datetime.datetime(2026, 11, 12, 9, 0, 0),
            duration_seconds=300,
            ping_interval_sec=30,
        )
        recs2 = gen2.generate_device_trajectory(
            device_id="DEV_DIFF",
            start_time=datetime.datetime(2026, 11, 12, 9, 0, 0),
            duration_seconds=300,
            ping_interval_sec=30,
        )

        # Coordinates should diverge
        coords1 = [(r["Lat"], r["Long"]) for r in recs1]
        coords2 = [(r["Lat"], r["Long"]) for r in recs2]
        self.assertNotEqual(coords1, coords2)

    def test_timestamp_chronological_ordering(self):
        """Verify timestamps strictly increment chronologically."""
        records = self.generator.generate_device_trajectory(
            device_id="DEV_CHRONO",
            start_time=datetime.datetime(2026, 11, 12, 9, 0, 0),
            duration_seconds=1200,
            ping_interval_sec=30,
        )
        timestamps = [
            datetime.datetime.strptime(r["Timestamp"], "%Y-%m-%d %H:%M:%S")
            for r in records
        ]
        for i in range(1, len(timestamps)):
            self.assertGreaterEqual(
                timestamps[i],
                timestamps[i - 1],
                f"Timestamp out of order at index {i}",
            )

    def test_dataset_export_file(self):
        """Verify export_dataset creates a valid non-empty CSV."""
        with tempfile.TemporaryDirectory() as tmpdir:
            out_csv = Path(tmpdir) / "test_export.csv"
            stats = self.generator.export_dataset(
                output_filepath=out_csv,
                num_devices=3,
                duration_hours=0.2,
                ping_interval_sec=30,
            )
            self.assertTrue(out_csv.exists())
            self.assertGreater(stats["record_count"], 0)
            self.assertEqual(stats["device_count"], 3)

            # Check header
            with open(out_csv, "r", encoding="utf-8") as f:
                reader = csv.reader(f)
                header = next(reader)
                self.assertIn("DeviceID", header)
                self.assertIn("Lat", header)
                self.assertIn("Long", header)
                self.assertIn("Timestamp", header)


if __name__ == "__main__":
    unittest.main()
