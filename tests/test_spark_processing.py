"""
Unit Tests for PySpark & Local Data Processing Pipeline
Tests schema enforcement, filtering, deduplication, and window function metrics.
"""

import csv
import tempfile
import unittest
from pathlib import Path

from src.processing.spark_processor import GPSDataProcessor


class TestSparkProcessing(unittest.TestCase):
    """Test suite for GPSDataProcessor."""

    def test_pipeline_deduplication_and_enrichment(self):
        """Verify pipeline cleans invalid rows, drops duplicates, and computes trajectory lag metrics."""
        with tempfile.TemporaryDirectory() as tmpdir:
            input_csv = Path(tmpdir) / "raw_input.csv"
            output_dir = Path(tmpdir) / "output"

            rows = [
                # Valid row 1
                {
                    "DeviceID": "DEV_SPARK_01",
                    "Lat": "40.750500",
                    "Long": "-73.988000",
                    "Timestamp": "2026-11-12 09:00:00",
                    "HorizontalAccuracy": "5.0",
                    "Speed_mps": "1.2",
                    "Heading": "90.0",
                    "MovementState": "WALKING",
                    "NearestPOI": "POI_MACYS_01",
                    "DwellTimeSec": "0",
                },
                # Duplicate of row 1 (should be dropped)
                {
                    "DeviceID": "DEV_SPARK_01",
                    "Lat": "40.750500",
                    "Long": "-73.988000",
                    "Timestamp": "2026-11-12 09:00:00",
                    "HorizontalAccuracy": "5.0",
                    "Speed_mps": "1.2",
                    "Heading": "90.0",
                    "MovementState": "WALKING",
                    "NearestPOI": "POI_MACYS_01",
                    "DwellTimeSec": "0",
                },
                # Invalid row (null Lat - should be dropped)
                {
                    "DeviceID": "DEV_SPARK_01",
                    "Lat": "",
                    "Long": "-73.988000",
                    "Timestamp": "2026-11-12 09:00:15",
                    "HorizontalAccuracy": "5.0",
                    "Speed_mps": "1.2",
                    "Heading": "90.0",
                    "MovementState": "WALKING",
                    "NearestPOI": "POI_MACYS_01",
                    "DwellTimeSec": "0",
                },
                # Valid row 2 (30 seconds later, 35 meters away)
                {
                    "DeviceID": "DEV_SPARK_01",
                    "Lat": "40.750500",
                    "Long": "-73.987585",
                    "Timestamp": "2026-11-12 09:00:30",
                    "HorizontalAccuracy": "4.5",
                    "Speed_mps": "1.17",
                    "Heading": "90.0",
                    "MovementState": "WALKING",
                    "NearestPOI": "POI_MACYS_01",
                    "DwellTimeSec": "0",
                },
            ]

            with open(input_csv, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)

            processor = GPSDataProcessor(input_filepath=input_csv, output_dir=output_dir)
            result = processor.process()

            self.assertEqual(result["initial_records"], 4)
            self.assertEqual(result["cleaned_records"], 2)
            self.assertEqual(result["removed_records"], 2)

            # Inspect cleaned CSV
            cleaned_file = Path(result["output_csv"])
            self.assertTrue(cleaned_file.exists())

            with open(cleaned_file, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                cleaned_rows = list(reader)
                self.assertEqual(len(cleaned_rows), 2)

                # Check ping sequence assignment
                self.assertEqual(cleaned_rows[0]["PingSequence"], "1")
                self.assertEqual(cleaned_rows[1]["PingSequence"], "2")

                # Check calculated trajectory speed on second ping
                calc_speed = float(cleaned_rows[1]["CalculatedSpeed_mps"])
                self.assertGreater(calc_speed, 0.5)
                self.assertLess(calc_speed, 2.5)


if __name__ == "__main__":
    unittest.main()
