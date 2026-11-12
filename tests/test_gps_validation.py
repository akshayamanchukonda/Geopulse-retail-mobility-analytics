"""
Unit Tests for GPS Data Quality Validation Engine
Tests detection of missing IDs, invalid coordinates, bad timestamps, duplicates, and speed anomalies.
"""

import csv
import tempfile
import unittest
from pathlib import Path

from src.validation.validate_gps_data import GPSDataValidator


class TestGPSValidation(unittest.TestCase):
    """Test suite for GPSDataValidator."""

    def _write_csv(self, filepath: Path, rows: list, fieldnames: list = None) -> None:
        fieldnames = fieldnames or [
            "DeviceID", "Lat", "Long", "Timestamp", "HorizontalAccuracy",
            "Speed_mps", "Heading", "MovementState", "NearestPOI", "DwellTimeSec"
        ]
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in rows:
                writer.writerow(r)

    def test_clean_records_pass_validation(self):
        """Clean valid dataset should pass with zero critical errors."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fpath = Path(tmpdir) / "clean.csv"
            rows = [
                {
                    "DeviceID": "DEV_001",
                    "Lat": "40.750500",
                    "Long": "-73.988000",
                    "Timestamp": "2026-11-12 09:00:00",
                    "HorizontalAccuracy": "4.5",
                    "Speed_mps": "1.2",
                    "Heading": "90.0",
                    "MovementState": "WALKING",
                    "NearestPOI": "POI_MACYS_01",
                    "DwellTimeSec": "0",
                },
                {
                    "DeviceID": "DEV_001",
                    "Lat": "40.750520",
                    "Long": "-73.987600",
                    "Timestamp": "2026-11-12 09:00:30",
                    "HorizontalAccuracy": "4.2",
                    "Speed_mps": "1.1",
                    "Heading": "90.0",
                    "MovementState": "WALKING",
                    "NearestPOI": "POI_MACYS_01",
                    "DwellTimeSec": "0",
                },
            ]
            self._write_csv(fpath, rows)
            validator = GPSDataValidator(fpath)
            metrics = validator.validate()

            self.assertEqual(metrics["total_records"], 2)
            self.assertEqual(metrics["valid_records"], 2)
            self.assertEqual(metrics["invalid_records"], 0)
            self.assertEqual(metrics["errors"]["missing_device_id"], 0)
            self.assertEqual(metrics["errors"]["duplicate_pings"], 0)

    def test_detects_missing_device_id(self):
        """Validator must flag empty or missing DeviceID."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fpath = Path(tmpdir) / "missing_id.csv"
            rows = [
                {
                    "DeviceID": "",
                    "Lat": "40.750500",
                    "Long": "-73.988000",
                    "Timestamp": "2026-11-12 09:00:00",
                }
            ]
            self._write_csv(fpath, rows)
            validator = GPSDataValidator(fpath)
            metrics = validator.validate()
            self.assertEqual(metrics["errors"]["missing_device_id"], 1)
            self.assertEqual(metrics["invalid_records"], 1)

    def test_detects_invalid_coordinate_ranges(self):
        """Validator must flag latitudes outside [-90, 90] and longitudes outside [-180, 180]."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fpath = Path(tmpdir) / "bad_coords.csv"
            rows = [
                {
                    "DeviceID": "DEV_001",
                    "Lat": "105.500000",  # Out of range (> 90)
                    "Long": "-73.988000",
                    "Timestamp": "2026-11-12 09:00:00",
                },
                {
                    "DeviceID": "DEV_002",
                    "Lat": "40.750000",
                    "Long": "-195.000000",  # Out of range (< -180)
                    "Timestamp": "2026-11-12 09:00:00",
                },
            ]
            self._write_csv(fpath, rows)
            validator = GPSDataValidator(fpath)
            metrics = validator.validate()
            self.assertEqual(metrics["errors"]["invalid_lat_range"], 1)
            self.assertEqual(metrics["errors"]["invalid_long_range"], 1)
            self.assertEqual(metrics["invalid_records"], 2)

    def test_detects_duplicate_pings(self):
        """Validator must flag identical (DeviceID, Timestamp) collisions."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fpath = Path(tmpdir) / "duplicates.csv"
            rows = [
                {
                    "DeviceID": "DEV_001",
                    "Lat": "40.750500",
                    "Long": "-73.988000",
                    "Timestamp": "2026-11-12 09:00:00",
                },
                {
                    "DeviceID": "DEV_001",
                    "Lat": "40.750510",
                    "Long": "-73.988010",
                    "Timestamp": "2026-11-12 09:00:00",  # Same device and timestamp
                },
            ]
            self._write_csv(fpath, rows)
            validator = GPSDataValidator(fpath)
            metrics = validator.validate()
            self.assertEqual(metrics["errors"]["duplicate_pings"], 1)

    def test_detects_unrealistic_coordinate_jumps(self):
        """Validator must flag kinematic jumps where speed exceeds plausible threshold (> 45 m/s)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            fpath = Path(tmpdir) / "speed_jumps.csv"
            # 1 degree latitude is ~111,000 meters; in 30 seconds this is 3,700 m/s!
            rows = [
                {
                    "DeviceID": "DEV_001",
                    "Lat": "40.750500",
                    "Long": "-73.988000",
                    "Timestamp": "2026-11-12 09:00:00",
                },
                {
                    "DeviceID": "DEV_001",
                    "Lat": "41.750500",  # Massive jump (~111 km away in 30s)
                    "Long": "-73.988000",
                    "Timestamp": "2026-11-12 09:00:30",
                },
            ]
            self._write_csv(fpath, rows)
            validator = GPSDataValidator(fpath)
            metrics = validator.validate()
            self.assertEqual(metrics["errors"]["unrealistic_coordinate_jumps"], 1)


if __name__ == "__main__":
    unittest.main()
