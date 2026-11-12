"""
GPS Telemetry Data Quality Validation Engine
Validates raw and processed GPS records against schema requirements,
coordinate ranges, temporal monotonicity, uniqueness, and kinematic limits.
"""

import argparse
import csv
import datetime
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from config.settings import GEO_BBOX, REPORTS_DIR
from src.utils.geo_utils import haversine_distance_meters, is_valid_coordinate
from src.utils.logger import get_logger

logger = get_logger("data_validator")

# Critical kinematic jump threshold: 45 m/s (~162 km/h) in urban pedestrian retail corridor
MAX_PLAUSIBLE_SPEED_MPS = 45.0


class GPSDataValidator:
    """
    Validates CSV GPS datasets against completeness, accuracy, uniqueness,
    and kinematic plausibility rules.
    """

    REQUIRED_COLUMNS = ["DeviceID", "Lat", "Long", "Timestamp"]

    def __init__(
        self,
        filepath: Path,
        max_speed_mps: float = MAX_PLAUSIBLE_SPEED_MPS,
        bbox: Optional[Dict[str, float]] = None,
    ):
        self.filepath = Path(filepath)
        self.max_speed_mps = max_speed_mps
        self.bbox = bbox or GEO_BBOX

    def validate(self) -> Dict[str, Any]:
        """
        Execute streaming validation pass across the dataset.
        Returns a comprehensive dictionary of validation metrics and errors.
        """
        if not self.filepath.exists():
            raise FileNotFoundError(f"File not found for validation: {self.filepath}")

        metrics = {
            "file_name": self.filepath.name,
            "total_records": 0,
            "valid_records": 0,
            "invalid_records": 0,
            "distinct_devices": 0,
            "date_range_start": None,
            "date_range_end": None,
            "errors": {
                "missing_device_id": 0,
                "missing_lat": 0,
                "missing_long": 0,
                "missing_timestamp": 0,
                "invalid_lat_range": 0,
                "invalid_long_range": 0,
                "invalid_timestamp_format": 0,
                "duplicate_pings": 0,
                "out_of_chronological_order": 0,
                "unrealistic_coordinate_jumps": 0,
                "outside_study_bbox": 0,
            },
            "sample_anomalies": [],
        }

        # Tracking state across stream
        devices_seen = set()
        seen_pings = set()  # (device_id, timestamp_str)
        device_last_ping: Dict[str, Tuple[datetime.datetime, float, float]] = {}

        earliest_time = None
        latest_time = None

        with open(self.filepath, mode="r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)

            # Check header
            if not reader.fieldnames:
                raise ValueError(f"Empty or headerless CSV file: {self.filepath}")

            missing_headers = [col for col in self.REQUIRED_COLUMNS if col not in reader.fieldnames]
            if missing_headers:
                raise ValueError(f"Missing required columns in CSV header: {missing_headers}")

            for row_idx, row in enumerate(reader, start=1):
                metrics["total_records"] += 1
                row_errors: List[str] = []

                # 1. Null / Missing DeviceID
                device_id = (row.get("DeviceID") or "").strip()
                if not device_id:
                    row_errors.append("missing_device_id")
                    metrics["errors"]["missing_device_id"] += 1
                else:
                    devices_seen.add(device_id)

                # 2. Coordinates Parsing & Boundaries
                lat_str = (row.get("Lat") or "").strip()
                long_str = (row.get("Long") or "").strip()
                lat: Optional[float] = None
                lon: Optional[float] = None

                if not lat_str:
                    row_errors.append("missing_lat")
                    metrics["errors"]["missing_lat"] += 1
                else:
                    try:
                        lat = float(lat_str)
                        if not (-90.0 <= lat <= 90.0):
                            row_errors.append("invalid_lat_range")
                            metrics["errors"]["invalid_lat_range"] += 1
                    except ValueError:
                        row_errors.append("invalid_lat_type")
                        metrics["errors"]["invalid_lat_range"] += 1

                if not long_str:
                    row_errors.append("missing_long")
                    metrics["errors"]["missing_long"] += 1
                else:
                    try:
                        lon = float(long_str)
                        if not (-180.0 <= lon <= 180.0):
                            row_errors.append("invalid_long_range")
                            metrics["errors"]["invalid_long_range"] += 1
                    except ValueError:
                        row_errors.append("invalid_long_type")
                        metrics["errors"]["invalid_long_range"] += 1

                # Study Bounding Box Check (Informational/Warning)
                if lat is not None and lon is not None:
                    if not (
                        self.bbox["min_lat"] <= lat <= self.bbox["max_lat"]
                        and self.bbox["min_lon"] <= lon <= self.bbox["max_lon"]
                    ):
                        metrics["errors"]["outside_study_bbox"] += 1

                # 3. Timestamp Parsing
                ts_str = (row.get("Timestamp") or "").strip()
                ts_dt: Optional[datetime.datetime] = None

                if not ts_str:
                    row_errors.append("missing_timestamp")
                    metrics["errors"]["missing_timestamp"] += 1
                else:
                    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S"):
                        try:
                            ts_dt = datetime.datetime.strptime(ts_str, fmt)
                            break
                        except ValueError:
                            pass
                    if ts_dt is None:
                        row_errors.append("invalid_timestamp_format")
                        metrics["errors"]["invalid_timestamp_format"] += 1
                    else:
                        if earliest_time is None or ts_dt < earliest_time:
                            earliest_time = ts_dt
                        if latest_time is None or ts_dt > latest_time:
                            latest_time = ts_dt

                # 4. Uniqueness / Duplicate Check (DeviceID, Timestamp)
                if device_id and ts_str:
                    ping_key = (device_id, ts_str)
                    if ping_key in seen_pings:
                        row_errors.append("duplicate_ping")
                        metrics["errors"]["duplicate_pings"] += 1
                    else:
                        seen_pings.add(ping_key)

                # 5. Chronological Order & Kinematic Plausibility (Per Device)
                if device_id and ts_dt is not None and lat is not None and lon is not None:
                    if device_id in device_last_ping:
                        prev_time, prev_lat, prev_lon = device_last_ping[device_id]
                        time_delta_sec = (ts_dt - prev_time).total_seconds()

                        if time_delta_sec < 0:
                            row_errors.append("out_of_chronological_order")
                            metrics["errors"]["out_of_chronological_order"] += 1
                        elif time_delta_sec > 0:
                            dist_m = haversine_distance_meters(prev_lat, prev_lon, lat, lon)
                            speed = dist_m / time_delta_sec
                            if speed > self.max_speed_mps:
                                row_errors.append("unrealistic_coordinate_jump")
                                metrics["errors"]["unrealistic_coordinate_jumps"] += 1

                    device_last_ping[device_id] = (ts_dt, lat, lon)

                # Final classification
                if row_errors:
                    metrics["invalid_records"] += 1
                    if len(metrics["sample_anomalies"]) < 10:
                        metrics["sample_anomalies"].append(
                            {"row_number": row_idx, "errors": row_errors, "data": row}
                        )
                else:
                    metrics["valid_records"] += 1

        metrics["distinct_devices"] = len(devices_seen)
        metrics["date_range_start"] = (
            earliest_time.strftime("%Y-%m-%d %H:%M:%S") if earliest_time else None
        )
        metrics["date_range_end"] = (
            latest_time.strftime("%Y-%m-%d %H:%M:%S") if latest_time else None
        )

        return metrics

    def generate_report(self, output_report_path: Optional[Path] = None) -> Path:
        """Run validation and save JSON report."""
        report_data = self.validate()
        if output_report_path is None:
            clean_name = self.filepath.stem
            output_report_path = REPORTS_DIR / f"validation_report_{clean_name}.json"

        output_report_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_report_path, "w", encoding="utf-8") as f:
            json.dump(report_data, f, indent=2)

        return output_report_path


def print_validation_summary(metrics: Dict[str, Any]) -> None:
    """Print a clean CLI summary table."""
    total = metrics["total_records"]
    valid = metrics["valid_records"]
    invalid = metrics["invalid_records"]
    valid_pct = (valid / total * 100.0) if total > 0 else 0.0

    print("\n" + "=" * 65)
    print("GEOPULSE GPS TELEMETRY DATA QUALITY VALIDATION REPORT")
    print("=" * 65)
    print(f"File Name                 : {metrics['file_name']}")
    print(f"Total Records Inspected   : {total:,}")
    print(f"Valid Records             : {valid:,} ({valid_pct:.2f}%)")
    print(f"Invalid / Flagged Records : {invalid:,}")
    print(f"Distinct Device IDs       : {metrics['distinct_devices']:,}")
    print(f"Temporal Window           : {metrics['date_range_start']} -> {metrics['date_range_end']}")
    print("-" * 65)
    print("VALIDATION ERROR BREAKDOWN:")
    for err_name, count in metrics["errors"].items():
        status = "[PASS]" if count == 0 else f"[FLAGGED: {count:,}]"
        print(f"  - {err_name:<28}: {count:<8} {status}")
    print("=" * 65 + "\n")


def main():
    parser = argparse.ArgumentParser(description="GeoPulse GPS Data Quality Validation")
    parser.add_argument("file", type=str, help="Path to GPS CSV file to validate")
    parser.add_argument("--report", type=str, default=None, help="Output JSON report path")
    args = parser.parse_args()

    validator = GPSDataValidator(Path(args.file))
    metrics = validator.validate()
    print_validation_summary(metrics)

    report_path = validator.generate_report(Path(args.report) if args.report else None)
    logger.info(f"Detailed JSON report saved to: {report_path}")

    # Return non-zero if critical invalid records found
    critical_errors = (
        metrics["errors"]["missing_device_id"]
        + metrics["errors"]["missing_lat"]
        + metrics["errors"]["missing_long"]
        + metrics["errors"]["invalid_lat_range"]
        + metrics["errors"]["invalid_long_range"]
        + metrics["errors"]["invalid_timestamp_format"]
        + metrics["errors"]["duplicate_pings"]
    )
    if critical_errors > 0:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
