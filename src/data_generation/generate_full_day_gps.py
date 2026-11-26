"""
GeoPulse Full-Day Synthetic GPS Telemetry Generator
Generates realistic mobile device trajectories covering a 13-hour operating window (08:00 to 21:00)
for the Herald Square Retail Corridor, modeling realistic morning and evening foot-traffic dynamics.
"""

import argparse
import csv
import datetime
import math
import os
import random
import sys
from pathlib import Path
from typing import Dict, List, Any, Optional

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import (
    DEFAULT_RANDOM_SEED,
    RAW_DATA_DIR,
    STUDY_AREA_CENTER_LAT,
    STUDY_AREA_CENTER_LON,
)
from src.data_generation.generate_gps_data import SyntheticGPSGenerator
from src.generator.poi_catalog import DEFAULT_POIS, RetailPOI
from src.utils.logger import get_logger

logger = get_logger("generate_full_day_gps")

OUTPUT_FULL_DAY_CSV = RAW_DATA_DIR / "gps_telemetry_full_day.csv"


class FullDayGPSGenerator:
    """
    Simulates retail mobility across a full operating day (08:00 - 21:00),
    incorporating empirical urban foot-traffic distributions:
    - Morning commute & early retail (08:00 - 11:00)
    - Midday lunch & errand peak (11:00 - 14:00)
    - Afternoon shopping lull (14:00 - 17:00)
    - Evening commute & peak shopping rush (17:00 - 20:00)
    - Evening wind-down (20:00 - 21:00)
    """

    def __init__(self, seed: int = DEFAULT_RANDOM_SEED):
        self.seed = seed
        self.rng = random.Random(seed)
        self.base_generator = SyntheticGPSGenerator(seed=seed)
        self.sim_date = datetime.date(2026, 11, 12)

    def generate_full_day_dataset(
        self,
        output_path: Path = OUTPUT_FULL_DAY_CSV,
        num_devices: int = 250,
        ping_interval_sec: int = 30,
    ) -> Dict[str, Any]:
        """
        Generates and streams full-day trajectories with realistic time-of-day arrival cohorts.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)

        fieldnames = [
            "DeviceID",
            "Lat",
            "Long",
            "Timestamp",
            "HorizontalAccuracy",
            "Speed_mps",
            "Heading",
            "MovementState",
            "NearestPOI",
            "DwellTimeSec",
        ]

        # Define time window distribution weights for device arrivals:
        # 1. Morning window (08:00 - 10:30): ~20% of devices
        # 2. Midday peak (11:00 - 13:30): ~28% of devices
        # 3. Afternoon transition (14:00 - 16:30): ~16% of devices
        # 4. Evening peak (17:00 - 19:30): ~32% of devices
        # 5. Wind-down (19:30 - 20:30): ~4% of devices
        cohort_configs = [
            {
                "name": "morning",
                "start_hour": 8,
                "start_minute_range": (0, 150),  # 08:00 to 10:30
                "weight": 0.20,
                "duration_min_range": (30, 75),
            },
            {
                "name": "midday",
                "start_hour": 11,
                "start_minute_range": (0, 150),  # 11:00 to 13:30
                "weight": 0.28,
                "duration_min_range": (35, 80),
            },
            {
                "name": "afternoon",
                "start_hour": 14,
                "start_minute_range": (0, 150),  # 14:00 to 16:30
                "weight": 0.16,
                "duration_min_range": (25, 65),
            },
            {
                "name": "evening",
                "start_hour": 17,
                "start_minute_range": (0, 150),  # 17:00 to 19:30
                "weight": 0.32,
                "duration_min_range": (40, 90),
            },
            {
                "name": "wind_down",
                "start_hour": 19,
                "start_minute_range": (30, 80),  # 19:30 to 20:20
                "weight": 0.04,
                "duration_min_range": (20, 40),
            },
        ]

        # Allocate devices across cohorts deterministically
        device_plans: List[Dict[str, Any]] = []
        dev_counter = 1

        for cohort in cohort_configs:
            cohort_dev_count = int(round(num_devices * cohort["weight"]))
            for _ in range(cohort_dev_count):
                dev_id = f"DEV_FD_{dev_counter:06d}"
                dev_counter += 1
                start_min_offset = self.rng.randint(*cohort["start_minute_range"])
                trip_start = datetime.datetime.combine(
                    self.sim_date,
                    datetime.time(cohort["start_hour"], 0, 0)
                ) + datetime.timedelta(minutes=start_min_offset)

                duration_min = self.rng.randint(*cohort["duration_min_range"])
                duration_sec = duration_min * 60

                # Ensure trajectory doesn't exceed 21:00:00
                sim_cutoff = datetime.datetime.combine(self.sim_date, datetime.time(21, 0, 0))
                if trip_start + datetime.timedelta(seconds=duration_sec) > sim_cutoff:
                    duration_sec = max(300, int((sim_cutoff - trip_start).total_seconds()))

                device_plans.append({
                    "device_id": dev_id,
                    "cohort": cohort["name"],
                    "start_time": trip_start,
                    "duration_sec": duration_sec,
                })

        # Add 15 repeat commuter devices that travel both in the morning (08:15-09:00) and evening (17:30-18:30)
        for i in range(1, 16):
            commuter_id = f"DEV_FD_COMMUTER_{i:03d}"
            # Morning leg
            m_start = datetime.datetime.combine(self.sim_date, datetime.time(8, 15, 0)) + datetime.timedelta(minutes=self.rng.randint(0, 45))
            device_plans.append({
                "device_id": commuter_id,
                "cohort": "morning_commute",
                "start_time": m_start,
                "duration_sec": self.rng.randint(25, 45) * 60,
            })
            # Evening return leg
            e_start = datetime.datetime.combine(self.sim_date, datetime.time(17, 30, 0)) + datetime.timedelta(minutes=self.rng.randint(0, 50))
            device_plans.append({
                "device_id": commuter_id,
                "cohort": "evening_commute",
                "start_time": e_start,
                "duration_sec": self.rng.randint(30, 55) * 60,
            })

        logger.info(f"Planned {len(device_plans)} trips across {dev_counter} distinct devices.")

        # Generate all trajectories and sort chronologically for realistic streaming
        all_records: List[Dict[str, Any]] = []
        for plan in device_plans:
            recs = self.base_generator.generate_device_trajectory(
                device_id=plan["device_id"],
                start_time=plan["start_time"],
                duration_seconds=plan["duration_sec"],
                ping_interval_sec=ping_interval_sec,
                inject_anomalies=False,
            )
            all_records.extend(recs)

        # Sort all records by Timestamp ascending
        all_records.sort(key=lambda r: r["Timestamp"])

        # Write to output CSV
        distinct_devices = set()
        hour_counts: Dict[int, int] = {h: 0 for h in range(8, 22)}

        with open(output_path, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for r in all_records:
                writer.writerow(r)
                distinct_devices.add(r["DeviceID"])
                dt = datetime.datetime.strptime(r["Timestamp"], "%Y-%m-%d %H:%M:%S")
                if dt.hour in hour_counts:
                    hour_counts[dt.hour] += 1

        file_size_mb = output_path.stat().st_size / (1024 * 1024)
        total_records = len(all_records)

        # Compute period totals
        morning_records = sum(hour_counts[h] for h in [8, 9, 10])
        midday_records = sum(hour_counts[h] for h in [11, 12, 13])
        evening_records = sum(hour_counts[h] for h in [17, 18, 19, 20])

        stats = {
            "output_path": str(output_path),
            "total_records": total_records,
            "distinct_devices": len(distinct_devices),
            "file_size_mb": round(file_size_mb, 2),
            "seed": self.seed,
            "min_timestamp": all_records[0]["Timestamp"] if all_records else "",
            "max_timestamp": all_records[-1]["Timestamp"] if all_records else "",
            "hourly_distribution": hour_counts,
            "morning_records": morning_records,
            "midday_records": midday_records,
            "evening_records": evening_records,
        }

        logger.info(
            f"Full-day dataset exported to {output_path}: {total_records:,} records, "
            f"{len(distinct_devices)} devices, {file_size_mb:.2f} MB"
        )
        return stats


def main():
    parser = argparse.ArgumentParser(description="GeoPulse Full-Day GPS Generator")
    parser.add_argument("--output", type=str, default=str(OUTPUT_FULL_DAY_CSV))
    parser.add_argument("--devices", type=int, default=250)
    parser.add_argument("--interval", type=int, default=30)
    parser.add_argument("--seed", type=int, default=DEFAULT_RANDOM_SEED)
    args = parser.parse_args()

    generator = FullDayGPSGenerator(seed=args.seed)
    stats = generator.generate_full_day_dataset(
        output_path=Path(args.output),
        num_devices=args.devices,
        ping_interval_sec=args.interval,
    )

    print("\n" + "=" * 60)
    print("GEOPULSE FULL-DAY GPS GENERATION SUMMARY")
    print("=" * 60)
    print(f"  Output File         : {stats['output_path']}")
    print(f"  Total Records       : {stats['total_records']:,}")
    print(f"  Distinct Devices    : {stats['distinct_devices']:,}")
    print(f"  File Size           : {stats['file_size_mb']} MB")
    print(f"  Time Window         : {stats['min_timestamp']} --> {stats['max_timestamp']}")
    print(f"  Morning (08-11) Pings: {stats['morning_records']:,}")
    print(f"  Midday (11-14) Pings : {stats['midday_records']:,}")
    print(f"  Evening (17-21) Pings: {stats['evening_records']:,}")
    print("  Hourly Distribution :")
    for h, cnt in stats["hourly_distribution"].items():
        bar = "#" * int(cnt / 400)
        print(f"    Hour {h:02d}:00: {cnt:6,d} pings | {bar}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
