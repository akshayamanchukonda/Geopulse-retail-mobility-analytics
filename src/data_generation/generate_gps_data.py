"""
Synthetic Mobile Device GPS Data Generator
Simulates realistic urban retail mobility patterns around a commercial shopping corridor.
Generates chronologically ordered, kinematically plausible GPS trajectories.
"""

import argparse
import csv
import datetime
import math
import os
import random
import sys
from pathlib import Path
from typing import Dict, Generator, List, Optional, Tuple, Any

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from config.settings import (
    STUDY_AREA_CENTER_LAT,
    STUDY_AREA_CENTER_LON,
    DEFAULT_RANDOM_SEED,
    DEFAULT_DEVICE_COUNT,
    DEFAULT_DURATION_HOURS,
    RAW_DATA_DIR,
    SAMPLE_DATA_DIR,
    SCALE_PRESETS,
    GEO_BBOX,
)
from src.generator.poi_catalog import POICatalog, RetailPOI, DEFAULT_POIS
from src.utils.geo_utils import (
    haversine_distance_meters,
    destination_point,
    calculate_bearing,
    is_valid_coordinate,
)
from src.utils.logger import get_logger

logger = get_logger("gps_generator")

# Movement states
STATE_DWELLING = "DWELLING"
STATE_WALKING = "WALKING"
STATE_TRANSITING = "TRANSITING"


class SyntheticGPSGenerator:
    """
    High-performance synthetic GPS data generator modeling urban foot-traffic and mobility.
    """

    def __init__(
        self,
        seed: int = DEFAULT_RANDOM_SEED,
        pois: Optional[List[RetailPOI]] = None,
        center_lat: float = STUDY_AREA_CENTER_LAT,
        center_lon: float = STUDY_AREA_CENTER_LON,
    ):
        self.seed = seed
        self.rng = random.Random(seed)
        self.catalog = POICatalog(pois or DEFAULT_POIS)
        self.center_lat = center_lat
        self.center_lon = center_lon

        # Transit and boundary entry/exit points
        self.entry_points = [
            (40.749800, -73.987900, "Subway_Station_Hub"),
            (40.749100, -73.988400, "Parking_Garage"),
            (40.746000, -73.990500, "Avenue_South_Entry"),
            (40.755000, -73.986000, "Avenue_North_Entry"),
            (40.751000, -73.994000, "Street_West_Entry"),
            (40.750000, -73.982000, "Street_East_Entry"),
        ]

    def _select_device_persona(self) -> Dict[str, Any]:
        """Assign realistic behavioral persona and itinerary to a device."""
        roll = self.rng.random()
        if roll < 0.50:
            # Multi-store dedicated shopper
            num_stops = self.rng.randint(2, 4)
            visited_pois = self.rng.sample(self.catalog.pois, k=num_stops)
            return {
                "persona": "DEDICATED_SHOPPER",
                "stops": visited_pois,
                "walk_speed_mps": self.rng.uniform(1.1, 1.4),
                "device_os": self.rng.choice(["iOS", "Android"]),
            }
        elif roll < 0.80:
            # Quick errand / single stop visitor
            visited_pois = [self.rng.choice(self.catalog.pois)]
            return {
                "persona": "QUICK_ERRAND",
                "stops": visited_pois,
                "walk_speed_mps": self.rng.uniform(1.2, 1.6),
                "device_os": self.rng.choice(["iOS", "Android"]),
            }
        else:
            # Passerby / Commuter moving along perimeter avenue
            return {
                "persona": "COMMUTER_PASSERBY",
                "stops": [],
                "walk_speed_mps": self.rng.uniform(1.3, 1.8),
                "device_os": self.rng.choice(["iOS", "Android"]),
            }

    def generate_device_trajectory(
        self,
        device_id: str,
        start_time: datetime.datetime,
        duration_seconds: float,
        ping_interval_sec: int = 30,
        inject_anomalies: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Generate continuous sequential GPS telemetry records for a single device.
        """
        records: List[Dict[str, Any]] = []
        persona_info = self._select_device_persona()
        current_time = start_time

        # Start position at an entry hub or near first stop
        entry = self.rng.choice(self.entry_points)
        cur_lat = entry[0] + self.rng.gauss(0, 0.00015)
        cur_lon = entry[1] + self.rng.gauss(0, 0.00015)

        stops = list(persona_info["stops"])
        stop_index = 0
        current_state = STATE_TRANSITING if persona_info["persona"] == "COMMUTER_PASSERBY" else STATE_WALKING
        current_target_poi: Optional[RetailPOI] = stops[0] if stops else None
        dwell_remaining_sec = 0.0
        cumulative_dwell_sec = 0.0
        last_heading = self.rng.uniform(0, 360)

        end_time = start_time + datetime.timedelta(seconds=duration_seconds)

        while current_time < end_time:
            # 1. State Machine & Movement Logic
            if current_state == STATE_DWELLING:
                dwell_remaining_sec -= ping_interval_sec
                cumulative_dwell_sec += ping_interval_sec
                speed_mps = max(0.0, self.rng.gauss(0.15, 0.10))
                # Multipath GPS jitter inside building (2 to 5 meters)
                jitter_bearing = self.rng.uniform(0, 360)
                jitter_dist = max(0.2, self.rng.gauss(2.0, 1.2))
                cur_lat, cur_lon = destination_point(cur_lat, cur_lon, jitter_bearing, jitter_dist)
                accuracy_m = round(self.rng.uniform(8.0, 16.0), 2)  # Reduced accuracy indoors

                if dwell_remaining_sec <= 0:
                    # Finished dwell, switch to walking towards next stop or exit
                    stop_index += 1
                    cumulative_dwell_sec = 0.0
                    if stop_index < len(stops):
                        current_target_poi = stops[stop_index]
                        current_state = STATE_WALKING
                    else:
                        current_target_poi = None
                        current_state = STATE_TRANSITING

            elif current_state == STATE_WALKING and current_target_poi is not None:
                dist_to_target = haversine_distance_meters(
                    cur_lat, cur_lon, current_target_poi.latitude, current_target_poi.longitude
                )

                if dist_to_target <= current_target_poi.radius_meters:
                    # Arrived at POI -> Transition to DWELLING
                    current_state = STATE_DWELLING
                    dwell_minutes = self.rng.uniform(
                        current_target_poi.base_dwell_min_minutes,
                        current_target_poi.base_dwell_max_minutes,
                    )
                    dwell_remaining_sec = dwell_minutes * 60.0
                    cumulative_dwell_sec = 0.0
                    speed_mps = 0.0
                    accuracy_m = round(self.rng.uniform(6.0, 12.0), 2)
                else:
                    # Move towards target POI
                    speed_mps = round(self.rng.gauss(persona_info["walk_speed_mps"], 0.15), 2)
                    speed_mps = max(0.5, speed_mps)
                    step_distance = speed_mps * ping_interval_sec

                    # Calculate bearing towards target with slight angular deviation
                    bearing = calculate_bearing(
                        cur_lat, cur_lon, current_target_poi.latitude, current_target_poi.longitude
                    )
                    steered_bearing = (bearing + self.rng.gauss(0, 5.0)) % 360.0
                    last_heading = steered_bearing

                    cur_lat, cur_lon = destination_point(cur_lat, cur_lon, steered_bearing, step_distance)
                    accuracy_m = round(self.rng.uniform(3.5, 8.0), 2)
                    cumulative_dwell_sec = 0.0

            else:
                # STATE_TRANSITING (Passerby or departing)
                speed_mps = round(self.rng.gauss(persona_info["walk_speed_mps"], 0.2), 2)
                speed_mps = max(0.6, speed_mps)
                step_distance = speed_mps * ping_interval_sec

                # Steer towards center if approaching boundary envelope
                if (
                    cur_lat < GEO_BBOX["min_lat"] + 0.0015
                    or cur_lat > GEO_BBOX["max_lat"] - 0.0015
                    or cur_lon < GEO_BBOX["min_lon"] + 0.0015
                    or cur_lon > GEO_BBOX["max_lon"] - 0.0015
                ):
                    bearing_to_center = calculate_bearing(cur_lat, cur_lon, self.center_lat, self.center_lon)
                    steered_bearing = (bearing_to_center + self.rng.gauss(0, 10.0)) % 360.0
                else:
                    steered_bearing = (last_heading + self.rng.gauss(0, 3.0)) % 360.0

                last_heading = steered_bearing
                cur_lat, cur_lon = destination_point(cur_lat, cur_lon, steered_bearing, step_distance)
                accuracy_m = round(self.rng.uniform(3.0, 7.0), 2)
                cumulative_dwell_sec = 0.0

            # Find nearest POI for spatial tagging
            nearest_poi, _ = self.catalog.find_nearest_poi(cur_lat, cur_lon)

            # Record creation with required fields
            record = {
                "DeviceID": device_id,
                "Lat": round(cur_lat, 6),
                "Long": round(cur_lon, 6),
                "Timestamp": current_time.strftime("%Y-%m-%d %H:%M:%S"),
                "HorizontalAccuracy": accuracy_m,
                "Speed_mps": round(speed_mps, 2),
                "Heading": round(last_heading, 1),
                "MovementState": current_state,
                "NearestPOI": nearest_poi.poi_id,
                "DwellTimeSec": int(cumulative_dwell_sec),
            }

            # Optional anomaly injection for validation testing
            if inject_anomalies and self.rng.random() < 0.002:
                anomaly_type = self.rng.choice(["null_id", "out_of_bounds", "corrupt_time", "jump"])
                if anomaly_type == "null_id":
                    record["DeviceID"] = ""
                elif anomaly_type == "out_of_bounds":
                    record["Lat"] = 145.123456
                elif anomaly_type == "corrupt_time":
                    record["Timestamp"] = "INVALID_TIMESTAMP"
                elif anomaly_type == "jump":
                    record["Long"] = -140.988000  # Sudden massive coordinate jump

            records.append(record)

            # Increment time with slight natural variance
            step_dt = max(10, int(self.rng.gauss(ping_interval_sec, 3)))
            current_time += datetime.timedelta(seconds=step_dt)

        return records

    def generate_dataset_stream(
        self,
        num_devices: int,
        duration_hours: float,
        ping_interval_sec: int = 30,
        start_time: Optional[datetime.datetime] = None,
        inject_anomalies: bool = False,
        target_records: Optional[int] = None,
    ) -> Generator[Dict[str, Any], None, None]:
        """
        Stream generated records device by device for memory-efficient large-scale generation.
        """
        base_time = start_time or datetime.datetime(2026, 11, 12, 9, 0, 0)
        duration_sec = duration_hours * 3600.0
        generated_count = 0

        # Calculate records per device if target_records is specified
        if target_records is not None and target_records > 0:
            pings_per_device = max(1, target_records // max(1, num_devices))
            duration_sec = pings_per_device * ping_interval_sec

        logger.info(
            f"Starting synthetic generation: devices={num_devices}, "
            f"duration={duration_hours:.1f}h, interval={ping_interval_sec}s, seed={self.seed}"
        )

        for dev_idx in range(1, num_devices + 1):
            device_id = f"DEV_{dev_idx:06d}"
            # Slightly staggered start times across first 30 minutes
            device_start = base_time + datetime.timedelta(seconds=self.rng.randint(0, 1800))

            dev_records = self.generate_device_trajectory(
                device_id=device_id,
                start_time=device_start,
                duration_seconds=duration_sec,
                ping_interval_sec=ping_interval_sec,
                inject_anomalies=inject_anomalies,
            )

            for rec in dev_records:
                yield rec
                generated_count += 1
                if target_records and generated_count >= target_records:
                    return

    def export_dataset(
        self,
        output_filepath: Path,
        num_devices: int,
        duration_hours: float,
        ping_interval_sec: int = 30,
        start_time: Optional[datetime.datetime] = None,
        inject_anomalies: bool = False,
        target_records: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Generate and export dataset to disk in CSV format with streaming writes.
        """
        output_filepath.parent.mkdir(parents=True, exist_ok=True)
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

        row_count = 0
        device_ids_seen = set()

        with open(output_filepath, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()

            for record in self.generate_dataset_stream(
                num_devices=num_devices,
                duration_hours=duration_hours,
                ping_interval_sec=ping_interval_sec,
                start_time=start_time,
                inject_anomalies=inject_anomalies,
                target_records=target_records,
            ):
                writer.writerow(record)
                row_count += 1
                if record["DeviceID"]:
                    device_ids_seen.add(record["DeviceID"])

                if row_count % 100000 == 0:
                    logger.info(f"Generated {row_count:,} records so far...")

        file_size_bytes = output_filepath.stat().st_size
        file_size_mb = file_size_bytes / (1024 * 1024)

        logger.info(
            f"Generation complete: {row_count:,} records exported to {output_filepath} "
            f"({file_size_mb:.2f} MB, {len(device_ids_seen)} distinct devices)"
        )

        return {
            "filepath": str(output_filepath),
            "record_count": row_count,
            "device_count": len(device_ids_seen),
            "file_size_mb": round(file_size_mb, 2),
            "seed": self.seed,
        }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="GeoPulse Synthetic Mobile GPS Data Generator (Week 1)"
    )
    parser.add_argument(
        "--preset",
        choices=["sample", "standard", "large"],
        default=None,
        help="Scale preset: sample (1.8k), standard (48k), large (~1M records)",
    )
    parser.add_argument(
        "--devices",
        type=int,
        default=DEFAULT_DEVICE_COUNT,
        help=f"Number of simulated devices (default: {DEFAULT_DEVICE_COUNT})",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=DEFAULT_DURATION_HOURS,
        help=f"Duration in hours (default: {DEFAULT_DURATION_HOURS})",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=30,
        help="Ping interval in seconds (default: 30)",
    )
    parser.add_argument(
        "--target-records",
        type=int,
        default=None,
        help="Explicit record count limit (e.g., 1000000)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_RANDOM_SEED,
        help=f"Reproducibility random seed (default: {DEFAULT_RANDOM_SEED})",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output CSV file path",
    )
    parser.add_argument(
        "--inject-anomalies",
        action="store_true",
        help="Inject small proportion of anomalies for validation testing",
    )
    return parser.parse_args()


def main():
    args = parse_args()

    # Apply scale preset if provided
    devices = args.devices
    duration = args.duration
    interval = args.interval
    target_records = args.target_records

    if args.preset and args.preset in SCALE_PRESETS:
        preset_cfg = SCALE_PRESETS[args.preset]
        devices = preset_cfg["num_devices"]
        duration = preset_cfg["duration_hours"]
        interval = preset_cfg["ping_interval_sec"]
        if args.preset == "large":
            target_records = 1000000

    # Determine output file path
    if args.output:
        out_path = Path(args.output)
    elif args.preset == "sample":
        out_path = SAMPLE_DATA_DIR / "sample_gps_pings.csv"
    elif args.preset == "large":
        out_path = RAW_DATA_DIR / "gps_telemetry_large.csv"
    else:
        out_path = RAW_DATA_DIR / "gps_telemetry_standard.csv"

    generator = SyntheticGPSGenerator(seed=args.seed)
    stats = generator.export_dataset(
        output_filepath=out_path,
        num_devices=devices,
        duration_hours=duration,
        ping_interval_sec=interval,
        inject_anomalies=args.inject_anomalies,
        target_records=target_records,
    )

    print("\n" + "=" * 60)
    print("GEOPULSE GPS GENERATION SUMMARY")
    print("=" * 60)
    for k, v in stats.items():
        print(f"  {k:<18}: {v}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
