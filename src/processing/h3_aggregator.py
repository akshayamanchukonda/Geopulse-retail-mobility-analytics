"""
GeoPulse H3 Hexagonal Spatial Aggregation Module (Week 4 Day 4).

Converts valid WGS-84 GPS coordinates into Uber H3 hexagonal cells at a
configurable resolution (default: resolution 10, ~66m edge length matching
Herald Square store geofences), preserves strict geofence vs 500m catchment
population distinctions, deduplicates visitors per cell/period, and supports
both distributed PySpark DataFrames and streaming Python/API aggregation.
"""

from collections import defaultdict
import csv
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import h3

DEFAULT_H3_RESOLUTION = 10
MIN_H3_RESOLUTION = 6
MAX_H3_RESOLUTION = 12
VALID_CLASSIFICATIONS = {"STRICT_GEOFENCE", "CATCHMENT"}


def is_valid_wgs84(lat: Any, lon: Any) -> bool:
    """Return True if lat/lon are finite numbers within WGS-84 bounds."""
    if isinstance(lat, bool) or isinstance(lon, bool):
        return False
    if lat is None or lon is None or str(lat).strip() == "" or str(lon).strip() == "":
        return False
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return False
    if not (math.isfinite(lat_f) and math.isfinite(lon_f)):
        return False
    return -90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0


def validate_h3_resolution(resolution: Any) -> int:
    """Validate configurable H3 resolution within [MIN_H3_RESOLUTION, MAX_H3_RESOLUTION]."""
    if isinstance(resolution, bool):
        raise ValueError(f"Invalid H3 resolution: {resolution}")
    try:
        res_int = int(resolution)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid H3 resolution '{resolution}': expected integer") from exc
    if isinstance(resolution, float) and not resolution.is_integer():
        raise ValueError(f"Invalid H3 resolution '{resolution}': expected integer")
    if not (MIN_H3_RESOLUTION <= res_int <= MAX_H3_RESOLUTION):
        raise ValueError(
            f"H3 resolution {res_int} out of supported range [{MIN_H3_RESOLUTION}, {MAX_H3_RESOLUTION}]"
        )
    return res_int


def validate_hour(hour: Optional[Any]) -> Optional[int]:
    """Validate optional UTC hour in [0, 23]."""
    if hour is None or hour == "":
        return None
    if isinstance(hour, bool):
        raise ValueError(f"Invalid hour: {hour}")
    try:
        hr_int = int(hour)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid hour '{hour}': expected integer 0-23") from exc
    if not (0 <= hr_int <= 23):
        raise ValueError(f"Hour {hr_int} out of valid range 0-23")
    return hr_int


def normalize_classification(classification: Optional[str]) -> str:
    """Normalize visit classification to STRICT_GEOFENCE or CATCHMENT."""
    cls = (classification or "STRICT_GEOFENCE").strip().upper()
    if cls not in VALID_CLASSIFICATIONS:
        raise ValueError(
            f"Invalid classification '{classification}': expected one of {sorted(VALID_CLASSIFICATIONS)}"
        )
    return cls


def lat_lng_to_h3(lat: Any, lon: Any, resolution: int = DEFAULT_H3_RESOLUTION) -> Optional[str]:
    """Convert valid WGS-84 coordinates into an H3 cell index string, or None if invalid."""
    res = validate_h3_resolution(resolution)
    if not is_valid_wgs84(lat, lon):
        return None
    return h3.latlng_to_cell(float(lat), float(lon), res)


def h3_cell_center(h3_index: str) -> Tuple[float, float]:
    """Return rounded (latitude, longitude) center of an H3 cell."""
    lat, lon = h3.cell_to_latlng(h3_index)
    return round(float(lat), 6), round(float(lon), 6)


def h3_cell_boundary_geojson(h3_index: str) -> List[List[float]]:
    """Return closed GeoJSON polygon ring [[lon, lat], ...] for an H3 cell."""
    ring = [[round(float(lon), 6), round(float(lat), 6)] for lat, lon in h3.cell_to_boundary(h3_index)]
    if ring and ring[0] != ring[-1]:
        ring.append(list(ring[0]))
    return ring


def _extract_date_hour(row: Dict[str, Any]) -> Tuple[Optional[str], Optional[int]]:
    """Extract (visit_date, visit_hour) from row timestamp or pre-parsed fields."""
    vdate = (row.get("visit_date") or "").strip() or None
    vhour_raw = row.get("visit_hour")
    if vhour_raw is not None and str(vhour_raw).strip() != "":
        try:
            vhour = int(float(vhour_raw))
            if 0 <= vhour <= 23:
                return vdate, vhour
        except (TypeError, ValueError):
            pass

    ts = (row.get("Timestamp") or row.get("observed_at") or "").strip()
    if not ts:
        return vdate, None
    sep = "T" if "T" in ts and " " not in ts else " "
    parts = ts.split(sep)
    if vdate is None and parts[0]:
        vdate = parts[0]
    if len(parts) > 1 and ":" in parts[1]:
        try:
            vhour = int(parts[1].split(":")[0])
            if 0 <= vhour <= 23:
                return vdate, vhour
        except (TypeError, ValueError):
            return vdate, None
    return vdate, None


def _is_truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes"}


def aggregate_h3_from_rows(
    rows: Iterable[Dict[str, Any]],
    resolution: int = DEFAULT_H3_RESOLUTION,
    hour: Optional[int] = None,
    visit_date: Optional[str] = None,
    classification: str = "STRICT_GEOFENCE",
    poi_id: Optional[str] = None,
    store_lookup: Optional[Dict[str, Dict[str, Any]]] = None,
    include_boundary: bool = False,
) -> List[Dict[str, Any]]:
    """
    Aggregate GPS/catchment observations into deduplicated H3 hexagon cells.

    - Deduplicates devices per H3 cell for both strict geofence and catchment populations.
    - Never conflates observation_count with unique_visitors.
    - Preserves strict vs catchment separation.
    """
    res = validate_h3_resolution(resolution)
    target_hour = validate_hour(hour)
    cls = normalize_classification(classification)
    target_date = visit_date.strip() if visit_date else None
    target_poi = poi_id.strip() if poi_id else None
    stores = store_lookup or {}

    cell_all_devices: Dict[str, set] = defaultdict(set)
    cell_strict_devices: Dict[str, set] = defaultdict(set)
    cell_obs_count: Dict[str, int] = defaultdict(int)
    cell_strict_obs_count: Dict[str, int] = defaultdict(int)
    cell_poi_obs: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    cell_poi_names: Dict[str, Dict[str, str]] = defaultdict(dict)
    cell_poi_cats: Dict[str, Dict[str, str]] = defaultdict(dict)

    for row in rows:
        dev_id = str(row.get("DeviceID") or row.get("device_id") or "").strip()
        if not dev_id:
            continue

        row_poi = str(row.get("matched_poi_id") or row.get("poi_id") or row.get("NearestPOI") or "").strip()
        if target_poi and row_poi != target_poi:
            continue

        row_date, row_hour = _extract_date_hour(row)
        if target_date and row_date != target_date:
            continue
        if target_hour is not None and row_hour != target_hour:
            continue

        lat = row.get("Lat") if row.get("Lat") is not None else row.get("latitude")
        lon = row.get("Long") if row.get("Long") is not None else row.get("longitude")
        cell_id = lat_lng_to_h3(lat, lon, res)
        if not cell_id:
            continue

        is_strict = _is_truthy(row.get("is_inside_store_geofence"))
        cell_obs_count[cell_id] += 1
        cell_all_devices[cell_id].add(dev_id)

        if is_strict:
            cell_strict_obs_count[cell_id] += 1
            cell_strict_devices[cell_id].add(dev_id)

        if row_poi:
            cell_poi_obs[cell_id][row_poi] += 1
            poi_name = str(
                row.get("matched_poi_name")
                or stores.get(row_poi, {}).get("poi_name")
                or row_poi
            ).strip()
            poi_cat = str(
                row.get("matched_poi_category")
                or stores.get(row_poi, {}).get("category")
                or ""
            ).strip()
            cell_poi_names[cell_id][row_poi] = poi_name
            cell_poi_cats[cell_id][row_poi] = poi_cat

    results: List[Dict[str, Any]] = []
    for cell_id, obs_total in cell_obs_count.items():
        catchment_visitors = len(cell_all_devices[cell_id])
        strict_visitors = len(cell_strict_devices[cell_id])
        selected_visitors = strict_visitors if cls == "STRICT_GEOFENCE" else catchment_visitors

        # In strict geofence mode, only emit cells with verified in-store geofence visitors.
        if cls == "STRICT_GEOFENCE" and selected_visitors == 0:
            continue

        center_lat, center_lon = h3_cell_center(cell_id)
        poi_counts = cell_poi_obs.get(cell_id, {})
        sorted_pois = sorted(poi_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        primary_poi_id = sorted_pois[0][0] if sorted_pois else None
        primary_poi_name = cell_poi_names[cell_id].get(primary_poi_id, primary_poi_id) if primary_poi_id else None
        primary_poi_category = cell_poi_cats[cell_id].get(primary_poi_id, "") if primary_poi_id else ""

        record: Dict[str, Any] = {
            "h3_index": cell_id,
            "resolution": res,
            "center_lat": center_lat,
            "center_lon": center_lon,
            "visit_hour": target_hour,
            "visit_date": target_date,
            "classification": cls,
            "unique_visitors": selected_visitors,
            "strict_unique_visitors": strict_visitors,
            "catchment_unique_visitors": catchment_visitors,
            "observation_count": obs_total,
            "strict_observations": cell_strict_obs_count[cell_id],
            "primary_poi_id": primary_poi_id,
            "primary_poi_name": primary_poi_name,
            "primary_poi_category": primary_poi_category,
            "associated_stores": [
                {
                    "poi_id": pid,
                    "poi_name": cell_poi_names[cell_id].get(pid, pid),
                    "observations": cnt,
                }
                for pid, cnt in sorted_pois[:3]
            ],
        }
        if include_boundary:
            record["boundary"] = h3_cell_boundary_geojson(cell_id)
        results.append(record)

    results.sort(key=lambda r: (-r["unique_visitors"], -r["observation_count"], r["h3_index"]))
    return results


def aggregate_h3_from_csv(
    csv_path: Path,
    resolution: int = DEFAULT_H3_RESOLUTION,
    hour: Optional[int] = None,
    visit_date: Optional[str] = None,
    classification: str = "STRICT_GEOFENCE",
    poi_id: Optional[str] = None,
    store_lookup: Optional[Dict[str, Dict[str, Any]]] = None,
    include_boundary: bool = False,
) -> List[Dict[str, Any]]:
    """Stream CSV file from disk and aggregate into deduplicated H3 cells."""
    validate_h3_resolution(resolution)
    validate_hour(hour)
    normalize_classification(classification)
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return aggregate_h3_from_rows(
            reader,
            resolution=resolution,
            hour=hour,
            visit_date=visit_date,
            classification=classification,
            poi_id=poi_id,
            store_lookup=store_lookup,
            include_boundary=include_boundary,
        )


def aggregate_h3_spark_df(
    df: Any,
    resolution: int = DEFAULT_H3_RESOLUTION,
    lat_col: str = "Lat",
    lon_col: str = "Long",
    device_col: str = "DeviceID",
    timestamp_col: str = "Timestamp",
    poi_col: str = "matched_poi_id",
    strict_col: str = "is_inside_store_geofence",
) -> Any:
    """
    Aggregate a distributed PySpark DataFrame into H3 hexagonal cells inside Spark/Sedona
    executors without collecting raw GPS telemetry to the driver.
    Prefers Apache Sedona's native JVM `ST_H3CellIDs` function and falls back to
    a Python UDF only if Sedona SQL functions are not registered.
    """
    from pyspark.sql import functions as F
    from pyspark.sql.types import StringType

    res = validate_h3_resolution(resolution)
    filtered_df = df.filter(
        F.col(lat_col).isNotNull()
        & F.col(lon_col).isNotNull()
        & F.col(device_col).isNotNull()
        & (F.col(lat_col).cast("double").between(-90.0, 90.0))
        & (F.col(lon_col).cast("double").between(-180.0, 180.0))
    )

    try:
        sedona_h3_col = F.lower(
            F.conv(
                F.expr(
                    f"ST_H3CellIDs(ST_Point(CAST({lon_col} AS DOUBLE), CAST({lat_col} AS DOUBLE)), {res}, true)[0]"
                ),
                10,
                16,
            )
        )
        with_h3 = filtered_df.withColumn("h3_index", sedona_h3_col)
    except Exception:
        @F.udf(StringType())
        def _to_h3_udf(lat_val: Any, lon_val: Any) -> Optional[str]:
            return lat_lng_to_h3(lat_val, lon_val, res)

        with_h3 = filtered_df.withColumn(
            "h3_index", _to_h3_udf(F.col(lat_col).cast("double"), F.col(lon_col).cast("double"))
        )

    valid_df = (
        with_h3.filter(F.col("h3_index").isNotNull())
        .withColumn("visit_hour", F.hour(F.to_timestamp(F.col(timestamp_col))))
        .withColumn("visit_date", F.to_date(F.to_timestamp(F.col(timestamp_col))))
    )

    is_strict_expr = F.lower(F.col(strict_col).cast("string")).isin("true", "1", "yes")
    return (
        valid_df.groupBy("h3_index", "visit_date", "visit_hour")
        .agg(
            F.count("*").alias("observation_count"),
            F.countDistinct(F.col(device_col)).alias("catchment_unique_visitors"),
            F.sum(F.when(is_strict_expr, F.lit(1)).otherwise(F.lit(0))).alias("strict_observations"),
            F.countDistinct(
                F.when(is_strict_expr, F.col(device_col)).otherwise(F.lit(None))
            ).alias("strict_unique_visitors"),
            F.first(F.col(poi_col), ignorenulls=True).alias("primary_poi_id"),
        )
        .orderBy(F.desc("catchment_unique_visitors"), F.desc("observation_count"))
    )
