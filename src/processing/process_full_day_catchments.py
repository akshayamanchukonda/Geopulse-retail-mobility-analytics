"""
GeoPulse Full-Day Spatial Join Pipeline
Processes full-day GPS telemetry (08:00 - 21:00) against the 10 Herald Square
store catchment polygons (500m radius) using Apache Sedona and PySpark.
Saves results to data/processed/gps_catchment_matches_full_day.csv.
"""

import sys
import time
from pathlib import Path
from typing import Dict, Any

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import PROCESSED_DATA_DIR, RAW_DATA_DIR, REFERENCE_DATA_DIR
from src.processing.catchment_join_processor import CatchmentSpatialJoinProcessor
from src.utils.logger import get_logger

logger = get_logger("process_full_day_catchments")


def run_full_day_spatial_join() -> Dict[str, Any]:
    full_day_raw_csv = RAW_DATA_DIR / "gps_telemetry_full_day.csv"
    if not full_day_raw_csv.exists():
        raise FileNotFoundError(f"Full-day raw telemetry not found at: {full_day_raw_csv}")

    # Check original Week 2 Day 2 matches file to guarantee preservation
    orig_matches_csv = PROCESSED_DATA_DIR / "gps_catchment_matches.csv"
    orig_size_before = orig_matches_csv.stat().st_size if orig_matches_csv.exists() else 0

    logger.info("Initializing CatchmentSpatialJoinProcessor for full-day dataset...")
    processor = CatchmentSpatialJoinProcessor(
        gps_csv_path=full_day_raw_csv,
        output_filename="gps_catchment_matches_full_day.csv",
    )

    start_time = time.time()
    summary = processor.execute_pipeline()
    duration_sec = round(time.time() - start_time, 2)

    # Verify original file was preserved
    if orig_matches_csv.exists():
        orig_size_after = orig_matches_csv.stat().st_size
        assert orig_size_before == orig_size_after, "SAFETY VIOLATION: Original matches file was modified!"

    # Validate output file
    out_csv = PROCESSED_DATA_DIR / "gps_catchment_matches_full_day.csv"
    assert out_csv.exists(), f"Output CSV not created: {out_csv}"

    import pandas as pd
    df = pd.read_csv(out_csv)
    total_matches = len(df)
    null_count = df.isna().sum().sum()
    max_dist = df["distance_to_store_meters"].max()
    min_dist = df["distance_to_store_meters"].min()
    geofence_hits = (df["is_inside_store_geofence"] == True).sum()
    distinct_devices = df["DeviceID"].nunique()
    distinct_stores = df["matched_poi_id"].nunique()

    df["dt"] = pd.to_datetime(df["Timestamp"])
    hours = sorted(df["dt"].dt.hour.unique().tolist())

    assert null_count == 0, f"Found {null_count} nulls in output!"
    assert max_dist <= 500.0, f"Distance exceeded 500m catchment limit: {max_dist}"

    validation_result = {
        "status": "SUCCESS",
        "duration_seconds": duration_sec,
        "input_file": str(full_day_raw_csv),
        "output_file": str(out_csv),
        "total_matches": total_matches,
        "distinct_devices": distinct_devices,
        "distinct_stores": distinct_stores,
        "geofence_hits": int(geofence_hits),
        "min_distance_m": float(min_dist),
        "max_distance_m": float(max_dist),
        "null_count": int(null_count),
        "hours_covered": hours,
        "original_file_preserved": True,
    }

    logger.info(f"Full-day spatial join completed: {total_matches:,} matches in {duration_sec}s.")
    return validation_result


if __name__ == "__main__":
    res = run_full_day_spatial_join()
    print("\n" + "=" * 65)
    print("GEOPULSE FULL-DAY SPATIAL JOIN BENCHMARK RESULTS")
    print("=" * 65)
    for k, v in res.items():
        print(f"  {k:<26}: {v}")
    print("=" * 65 + "\n")
