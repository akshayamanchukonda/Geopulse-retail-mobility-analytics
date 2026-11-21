"""
GeoPulse Hourly Visitor Analytics — Validation & Reference Module (Week 2, Day 3)
Calculates and verifies hourly unique visitors per store catchment independently in Python,
benchmarking the dbt mart_hourly_store_visitors transformation.
"""

import sys
from pathlib import Path
from typing import Dict, Any, Tuple, List, Optional
import pandas as pd

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import PROCESSED_DATA_DIR
from src.utils.logger import get_logger

logger = get_logger("validate_hourly_visitors")


class HourlyVisitorValidator:
    """
    Independent Python reference engine for calculating unique visitors per store-hour.
    Matches the SQL logic of stg_catchment_matches and mart_hourly_store_visitors.
    """

    def __init__(self, matches_csv_path: Path = None):
        self.matches_csv_path = Path(matches_csv_path or (PROCESSED_DATA_DIR / "gps_catchment_matches.csv"))

    def compute_reference_analytics(self) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """
        Loads spatial join matches, applies cleansing and deduplication,
        and aggregates into store-hourly metrics.
        """
        if not self.matches_csv_path.exists():
            raise FileNotFoundError(f"Matches CSV not found: {self.matches_csv_path}")

        logger.info(f"Loading spatial join matches from: {self.matches_csv_path}")
        df = pd.read_csv(self.matches_csv_path)
        total_raw_rows = len(df)
        logger.info(f"Loaded {total_raw_rows:,} raw spatial join matches.")

        # Coordinate and null validation (matching stg_catchment_matches WHERE clause)
        valid_mask = (
            df["DeviceID"].notna() &
            df["Timestamp"].notna() &
            df["matched_poi_id"].notna() &
            df["Lat"].between(-90.0, 90.0) &
            df["Long"].between(-180.0, 180.0)
        )
        df_clean = df[valid_mask].copy()

        # Parse timestamps and extract calendar date and hourly bucket
        df_clean["Timestamp"] = pd.to_datetime(df_clean["Timestamp"])
        df_clean["visit_date"] = df_clean["Timestamp"].dt.date
        df_clean["visit_hour"] = df_clean["Timestamp"].dt.hour

        # Deduplication per (DeviceID, Timestamp, matched_poi_id)
        df_dedup = df_clean.drop_duplicates(subset=["DeviceID", "Timestamp", "matched_poi_id"])
        dedup_count = len(df_dedup)

        # Aggregate by store and hour
        # Unique visitor definition: COUNT(DISTINCT DeviceID)
        hourly_df = df_dedup.groupby(
            ["matched_poi_id", "matched_poi_name", "matched_poi_category", "visit_date", "visit_hour"],
            as_index=False
        ).apply(self._aggregate_store_hour).reset_index(drop=True)

        # Generate surrogate primary key MD5(store_id_YYYYMMDD_HH)
        import hashlib
        def make_sk(row):
            key = f"{row['matched_poi_id']}_{row['visit_date'].strftime('%Y%m%d')}_{row['visit_hour']:02d}"
            return hashlib.md5(key.encode("utf-8")).hexdigest()

        hourly_df["store_hourly_sk"] = hourly_df.apply(make_sk, axis=1)

        # Order columns to match dbt mart
        column_order = [
            "store_hourly_sk",
            "matched_poi_id",
            "matched_poi_name",
            "matched_poi_category",
            "visit_date",
            "visit_hour",
            "unique_visitors",
            "total_catchment_pings",
            "geofence_unique_visitors",
            "geofence_pings",
            "avg_distance_to_store_meters",
            "min_distance_to_store_meters",
            "avg_dwell_time_sec",
            "max_dwell_time_sec"
        ]
        hourly_df = hourly_df[column_order].rename(columns={
            "matched_poi_id": "store_id",
            "matched_poi_name": "store_name",
            "matched_poi_category": "store_category"
        })

        # Summary statistics
        stats = {
            "total_raw_rows": total_raw_rows,
            "deduplicated_rows": dedup_count,
            "total_store_hour_rows": len(hourly_df),
            "distinct_stores": hourly_df["store_id"].nunique(),
            "distinct_hours": sorted(hourly_df["visit_hour"].unique().tolist()),
            "total_pings_sum": int(hourly_df["total_catchment_pings"].sum()),
            "min_unique_visitors": int(hourly_df["unique_visitors"].min()),
            "max_unique_visitors": int(hourly_df["unique_visitors"].max()),
            "total_geofence_pings": int(hourly_df["geofence_pings"].sum())
        }

        # Export reference results to CSV
        output_csv = PROCESSED_DATA_DIR / "reference_hourly_visitors.csv"
        hourly_df.to_csv(output_csv, index=False, encoding="utf-8")
        logger.info(f"Exported reference hourly analytics to: {output_csv}")

        return hourly_df, stats

    @staticmethod
    def _aggregate_store_hour(group: pd.DataFrame) -> pd.Series:
        """Computes metrics for a single store-hour partition."""
        unique_visitors = group["DeviceID"].nunique()
        total_pings = len(group)

        # Geofence containment
        geofence_mask = group["is_inside_store_geofence"] == True
        geofence_pings = int(geofence_mask.sum())
        geofence_unique_visitors = group.loc[geofence_mask, "DeviceID"].nunique()

        avg_dist = round(float(group["distance_to_store_meters"].mean()), 2)
        min_dist = round(float(group["distance_to_store_meters"].min()), 2)
        avg_dwell = round(float(group["DwellTimeSec"].mean()), 2)
        max_dwell = int(group["DwellTimeSec"].max())

        return pd.Series({
            "unique_visitors": unique_visitors,
            "total_catchment_pings": total_pings,
            "geofence_unique_visitors": geofence_unique_visitors,
            "geofence_pings": geofence_pings,
            "avg_distance_to_store_meters": avg_dist,
            "min_distance_to_store_meters": min_dist,
            "avg_dwell_time_sec": avg_dwell,
            "max_dwell_time_sec": max_dwell
        })


REQUIRED_REF_COLUMNS = [
    "store_id",
    "visit_date",
    "visit_hour",
    "unique_visitors",
    "geofence_unique_visitors",
    "total_catchment_pings"
]


def safe_to_int(val: Any, field_name: str, record_identifier: str) -> int:
    """
    Safely converts a value to an integer without masking missing or invalid data.
    Distinguishes legitimate 0 from missing/None/empty string.
    Supports integer and float strings (e.g., '100', '100.0').
    """
    if val is None:
        raise ValueError(
            f"Missing required field '{field_name}' (value is None) in record '{record_identifier}'"
        )
    if isinstance(val, str):
        val_str = val.strip()
        if val_str == "":
            raise ValueError(
                f"Empty value for required field '{field_name}' in record '{record_identifier}'"
            )
        try:
            f = float(val_str)
        except ValueError as e:
            raise ValueError(
                f"Cannot parse '{val}' as numeric for '{field_name}' in record '{record_identifier}': {e}"
            )
    elif isinstance(val, (int, float)):
        f = float(val)
    else:
        raise TypeError(
            f"Unsupported type {type(val)} for field '{field_name}' in record '{record_identifier}'"
        )

    if not f.is_integer():
        raise ValueError(
            f"Value '{val}' for field '{field_name}' in record '{record_identifier}' is not an integer"
        )

    return int(f)


def compare_hourly_visitor_metrics(
    ref_records: List[Dict[str, Any]],
    snow_rows: List[Tuple[Any, ...]]
) -> Dict[str, Any]:
    """
    Compares reference hourly visitor analytics against Snowflake query results.

    Snowflake query schema:
      col 0: MATCHED_POI_ID (VARCHAR)
      col 1: VISIT_DATE (VARCHAR YYYY-MM-DD)
      col 2: VISIT_HOUR (INTEGER 0-23)
      col 3: UNIQUE_VISITORS (INTEGER)
      col 4: GEOFENCE_VISITORS (INTEGER)
      col 5: TOTAL_PINGS (INTEGER)

    Reference records schema:
      store_id (str)
      visit_date (str YYYY-MM-DD)
      visit_hour (int or float-str)
      unique_visitors (int or float-str)
      geofence_unique_visitors (int or float-str)
      total_catchment_pings (int or float-str)
    """
    if not ref_records:
        raise ValueError("Reference records list is empty. Expected 50 store-hour partitions.")

    # Validate header/keys of reference records
    sample = ref_records[0]
    missing_cols = [c for c in REQUIRED_REF_COLUMNS if c not in sample]
    if missing_cols:
        raise KeyError(
            f"Reference data is missing required columns: {missing_cols}. "
            f"Available columns: {list(sample.keys())}"
        )

    # Build snowflake lookup map
    snow_map: Dict[Tuple[str, str, int], Dict[str, int]] = {}
    for row in snow_rows:
        if len(row) < 6:
            raise ValueError(f"Snowflake result row has fewer than 6 columns: {row}")
        poi_id = str(row[0]).strip()
        v_date = str(row[1]).strip()
        v_hour = safe_to_int(row[2], "VISIT_HOUR", f"{poi_id}_{v_date}")
        uv = safe_to_int(row[3], "UNIQUE_VISITORS", f"{poi_id}_{v_date}_{v_hour}")
        gv = safe_to_int(row[4], "GEOFENCE_VISITORS", f"{poi_id}_{v_date}_{v_hour}")
        tp = safe_to_int(row[5], "TOTAL_PINGS", f"{poi_id}_{v_date}_{v_hour}")
        snow_map[(poi_id, v_date, v_hour)] = {
            "unique_visitors": uv,
            "geofence_unique_visitors": gv,
            "total_catchment_pings": tp,
        }

    matches = 0
    mismatches = []
    partitions_checked = 0

    for r in ref_records:
        partitions_checked += 1
        rec_id = f"{r.get('store_id')}_{r.get('visit_date')}_{r.get('visit_hour')}"

        store_id = str(r["store_id"]).strip()
        visit_date = str(r["visit_date"]).strip()
        visit_hour = safe_to_int(r["visit_hour"], "visit_hour", rec_id)

        exp_uv = safe_to_int(r["unique_visitors"], "unique_visitors", rec_id)
        exp_gv = safe_to_int(r["geofence_unique_visitors"], "geofence_unique_visitors", rec_id)
        exp_tp = safe_to_int(r["total_catchment_pings"], "total_catchment_pings", rec_id)

        key = (store_id, visit_date, visit_hour)
        expected = {
            "unique_visitors": exp_uv,
            "geofence_unique_visitors": exp_gv,
            "total_catchment_pings": exp_tp,
        }

        if key not in snow_map:
            mismatches.append({
                "partition": key,
                "reason": "PARTITION_MISSING_IN_SNOWFLAKE",
                "expected": expected,
                "actual": None,
            })
            continue

        actual = snow_map[key]
        if actual == expected:
            matches += 1
        else:
            diffs = {}
            for metric in ["unique_visitors", "geofence_unique_visitors", "total_catchment_pings"]:
                if expected[metric] != actual[metric]:
                    diffs[metric] = {"expected": expected[metric], "actual": actual[metric]}
            mismatches.append({
                "partition": key,
                "reason": "METRIC_VALUE_MISMATCH",
                "expected": expected,
                "actual": actual,
                "differences": diffs,
            })

    # Check for unexpected extra partitions in Snowflake
    ref_keys = {
        (str(r["store_id"]).strip(), str(r["visit_date"]).strip(), safe_to_int(r["visit_hour"], "visit_hour", "ref")): True
        for r in ref_records
    }
    extra_snow_keys = [k for k in snow_map if k not in ref_keys]
    if extra_snow_keys:
        for ek in extra_snow_keys:
            mismatches.append({
                "partition": ek,
                "reason": "EXTRA_PARTITION_IN_SNOWFLAKE",
                "expected": None,
                "actual": snow_map[ek],
            })

    return {
        "partitions_checked": partitions_checked,
        "matches": matches,
        "mismatches": mismatches,
        "mismatch_count": len(mismatches),
        "status": "PASS" if len(mismatches) == 0 and matches == len(ref_records) == 50 else "FAIL"
    }


def run_validation() -> Dict[str, Any]:
    """CLI / programmatic validation runner."""
    validator = HourlyVisitorValidator()
    df, stats = validator.compute_reference_analytics()
    print("=" * 60)
    print("GeoPulse Week 2 Day 3 — Hourly Visitor Analytics Reference")
    print("=" * 60)
    for k, v in stats.items():
        print(f"  {k:28s}: {v}")
    print("=" * 60)
    return stats


if __name__ == "__main__":
    run_validation()
