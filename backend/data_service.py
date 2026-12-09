"""
Data service layer for the GeoPulse Kepler.gl React dashboard.
Reads read-only Snowflake analytics tables when configured, and falls back
gracefully to verified local CSV/GeoJSON outputs with explicit source attribution.
"""

import csv
from datetime import datetime, timezone
import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from config.settings import DATA_DIR, PROCESSED_DATA_DIR, REFERENCE_DATA_DIR
from backend.snowflake_client import get_snowflake_status, query_snowflake_readonly
from src.processing.h3_aggregator import (
    DEFAULT_H3_RESOLUTION,
    aggregate_h3_from_csv,
    aggregate_h3_from_rows,
    normalize_classification,
    validate_h3_resolution,
    validate_hour,
)


VALID_CLASSIFICATIONS = {"STRICT_GEOFENCE", "CATCHMENT"}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_valid_coordinate(lat: Any, lon: Any) -> bool:
    """Validate WGS-84 latitude/longitude bounds and exclude NaN/None/booleans."""
    if isinstance(lat, bool) or isinstance(lon, bool):
        return False
    if lat is None or lon is None or str(lat).strip() == "" or str(lon).strip() == "":
        return False
    try:
        lat_f = float(lat)
        lon_f = float(lon)
    except (TypeError, ValueError):
        return False
    if lat_f != lat_f or lon_f != lon_f:  # NaN check
        return False
    return -90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in {"true", "1", "yes"}


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _to_int(val: Any, default: int = 0) -> int:
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return default


@lru_cache(maxsize=1)
def _load_local_stores() -> List[Dict[str, Any]]:
    path = REFERENCE_DATA_DIR / "retail_locations.csv"
    if not path.exists():
        return []
    stores: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if not is_valid_coordinate(row.get("latitude"), row.get("longitude")):
                continue
            stores.append({
                "poi_id": row["poi_id"].strip(),
                "poi_name": row["poi_name"].strip(),
                "category": row["category"].strip(),
                "latitude": round(float(row["latitude"]), 6),
                "longitude": round(float(row["longitude"]), 6),
                "radius_meters": _to_float(row.get("radius_meters")),
                "floor_levels": _to_int(row.get("floor_levels"), 1),
                "base_dwell_min_minutes": _to_float(row.get("base_dwell_min_minutes")),
                "base_dwell_max_minutes": _to_float(row.get("base_dwell_max_minutes")),
                "visit_probability": _to_float(row.get("visit_probability")),
            })
    return stores


@lru_cache(maxsize=1)
def _store_lookup_map() -> Dict[str, Dict[str, Any]]:
    return {s["poi_id"]: s for s in _load_local_stores()}


@lru_cache(maxsize=1)
def _load_local_catchments() -> Dict[str, Any]:
    path = PROCESSED_DATA_DIR / "store_catchments_500m.geojson"
    if not path.exists():
        return {"type": "FeatureCollection", "features": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    valid_features = []
    for feat in data.get("features", []):
        geom = feat.get("geometry") or {}
        if geom.get("type") in {"Polygon", "MultiPolygon"} and geom.get("coordinates"):
            valid_features.append(feat)
    return {"type": "FeatureCollection", "features": valid_features}


@lru_cache(maxsize=1)
def _load_local_hourly_visitors() -> List[Dict[str, Any]]:
    path = PROCESSED_DATA_DIR / "reference_hourly_visitors.csv"
    if not path.exists():
        return []
    store_map = _store_lookup_map()
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            sid = (row.get("store_id") or "").strip()
            store_info = store_map.get(sid, {})
            lat = store_info.get("latitude")
            lon = store_info.get("longitude")
            if not is_valid_coordinate(lat, lon):
                continue
            hour = _to_int(row.get("visit_hour"), -1)
            if not (0 <= hour <= 23):
                continue
            rows.append({
                "store_hourly_sk": row.get("store_hourly_sk", ""),
                "store_id": sid,
                "store_name": (row.get("store_name") or store_info.get("poi_name") or "").strip(),
                "store_category": (row.get("store_category") or store_info.get("category") or "").strip(),
                "visit_date": (row.get("visit_date") or "").strip(),
                "visit_hour": hour,
                "unique_visitors": max(0, _to_int(row.get("unique_visitors"))),
                "total_catchment_pings": max(0, _to_int(row.get("total_catchment_pings"))),
                "geofence_unique_visitors": max(0, _to_int(row.get("geofence_unique_visitors"))),
                "geofence_pings": max(0, _to_int(row.get("geofence_pings"))),
                "avg_distance_to_store_meters": round(_to_float(row.get("avg_distance_to_store_meters")), 2),
                "min_distance_to_store_meters": round(_to_float(row.get("min_distance_to_store_meters")), 2),
                "avg_dwell_time_sec": round(_to_float(row.get("avg_dwell_time_sec")), 2),
                "max_dwell_time_sec": max(0, _to_int(row.get("max_dwell_time_sec"))),
                "latitude": lat,
                "longitude": lon,
            })
    return rows


@lru_cache(maxsize=1)
def _load_local_gps_and_overlap_cache() -> Dict[str, Any]:
    """
    Single-pass cached loader over data/processed/gps_catchment_matches.csv
    (falling back to sample_gps_pings.csv if needed).
    Computes verified period-level and hourly cannibalization overlap matching
    Day 1 SQL rules without re-reading disk on every filter change.
    """
    catchment_path = PROCESSED_DATA_DIR / "gps_catchment_matches.csv"
    sample_path = DATA_DIR / "sample" / "sample_gps_pings.csv"
    store_map = _store_lookup_map()

    if not catchment_path.exists():
        # Minimal graceful fallback using sample_gps_pings.csv
        pings: List[Dict[str, Any]] = []
        unique_devs = set()
        hours_seen = set()
        dates_seen = set()
        if sample_path.exists():
            with sample_path.open("r", encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    if not is_valid_coordinate(r.get("Lat"), r.get("Long")):
                        continue
                    ts = (r.get("Timestamp") or "").strip()
                    parts = ts.split(" ")
                    dt = parts[0] if parts else ""
                    hr = _to_int(parts[1].split(":")[0], 0) if len(parts) > 1 and ":" in parts[1] else 0
                    unique_devs.add(r["DeviceID"])
                    if dt:
                        dates_seen.add(dt)
                    hours_seen.add(hr)
                    pings.append({
                        "device_id": r["DeviceID"],
                        "observed_at": ts,
                        "visit_date": dt,
                        "visit_hour": hr,
                        "latitude": round(float(r["Lat"]), 6),
                        "longitude": round(float(r["Long"]), 6),
                        "movement_state": r.get("MovementState", "UNKNOWN"),
                        "nearest_poi_id": r.get("NearestPOI", ""),
                        "matched_poi_id": r.get("NearestPOI", ""),
                        "matched_poi_name": store_map.get(r.get("NearestPOI", ""), {}).get("poi_name", ""),
                        "matched_poi_category": store_map.get(r.get("NearestPOI", ""), {}).get("category", ""),
                        "distance_to_store_meters": 0.0,
                        "is_inside_store_geofence": False,
                        "dwell_time_sec": _to_int(r.get("DwellTimeSec")),
                        "speed_mps": _to_float(r.get("Speed_mps")),
                    })
        return {
            "pings_sample": pings,
            "total_observations": len(pings),
            "strict_observations": 0,
            "unique_devices": len(unique_devs),
            "dates": sorted(dates_seen),
            "hours": sorted(hours_seen),
            "overlap_period": {"CATCHMENT": [], "STRICT_GEOFENCE": []},
            "overlap_hourly": {"CATCHMENT": {}, "STRICT_GEOFENCE": {}},
            "network_summary": {
                "CATCHMENT": {"network_unique_devices": len(unique_devs), "network_multi_store_devices": 0, "network_multi_store_pct": 0.0},
                "STRICT_GEOFENCE": {"network_unique_devices": 0, "network_multi_store_devices": 0, "network_multi_store_pct": 0.0},
            },
            "hourly_device_sets": {},
            "store_unique_visitors": {"CATCHMENT": {}, "STRICT_GEOFENCE": {}},
        }

    # Stream gps_catchment_matches.csv once
    total_obs = 0
    strict_obs = 0
    all_devices = set()
    dates_seen = set()
    hours_seen = set()

    # Period device sets per classification -> store -> set(device_id)
    store_devs: Dict[str, Dict[str, set]] = {"CATCHMENT": defaultdict(set), "STRICT_GEOFENCE": defaultdict(set)}
    dev_stores: Dict[str, Dict[str, set]] = {"CATCHMENT": defaultdict(set), "STRICT_GEOFENCE": defaultdict(set)}
    # Hourly device sets: (classification, date, hour) -> store -> set(device_id)
    hr_store_devs: Dict[Tuple[str, str, int], Dict[str, set]] = defaultdict(lambda: defaultdict(set))
    hr_cls_devs: Dict[str, Dict[int, set]] = {
        "CATCHMENT": defaultdict(set),
        "STRICT_GEOFENCE": defaultdict(set),
    }

    # Deduplicated GPS telemetry reservoir (stride-sampled across all hours so map stays representative and light)
    sampled_pings: List[Dict[str, Any]] = []
    seen_ping_keys = set()

    with catchment_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for idx, row in enumerate(reader):
            dev_id = (row.get("DeviceID") or "").strip()
            poi_id = (row.get("matched_poi_id") or "").strip()
            ts = (row.get("Timestamp") or "").strip()
            if not dev_id or not poi_id or not ts:
                continue
            if not is_valid_coordinate(row.get("Lat"), row.get("Long")):
                continue

            parts = ts.split(" ")
            visit_date = parts[0]
            visit_hour = _to_int(parts[1].split(":")[0], -1) if len(parts) > 1 and ":" in parts[1] else -1
            if not (0 <= visit_hour <= 23):
                continue

            is_strict = _to_bool(row.get("is_inside_store_geofence"))
            total_obs += 1
            if is_strict:
                strict_obs += 1

            all_devices.add(dev_id)
            dates_seen.add(visit_date)
            hours_seen.add(visit_hour)
            hr_cls_devs["CATCHMENT"][visit_hour].add(dev_id)

            store_devs["CATCHMENT"][poi_id].add(dev_id)
            dev_stores["CATCHMENT"][dev_id].add(poi_id)
            hr_store_devs[("CATCHMENT", visit_date, visit_hour)][poi_id].add(dev_id)

            if is_strict:
                hr_cls_devs["STRICT_GEOFENCE"][visit_hour].add(dev_id)
                store_devs["STRICT_GEOFENCE"][poi_id].add(dev_id)
                dev_stores["STRICT_GEOFENCE"][dev_id].add(poi_id)
                hr_store_devs[("STRICT_GEOFENCE", visit_date, visit_hour)][poi_id].add(dev_id)

            # Keep all strict pings up to sample cap + every 50th catchment ping for smooth Kepler.gl rendering
            ping_key = (dev_id, ts)
            if (is_strict or idx % 50 == 0) and ping_key not in seen_ping_keys and len(sampled_pings) < 15000:
                seen_ping_keys.add(ping_key)
                sampled_pings.append({
                    "device_id": dev_id,
                    "observed_at": ts,
                    "visit_date": visit_date,
                    "visit_hour": visit_hour,
                    "latitude": round(float(row["Lat"]), 6),
                    "longitude": round(float(row["Long"]), 6),
                    "movement_state": (row.get("MovementState") or "UNKNOWN").strip(),
                    "nearest_poi_id": (row.get("NearestPOI") or "").strip(),
                    "matched_poi_id": poi_id,
                    "matched_poi_name": (row.get("matched_poi_name") or "").strip(),
                    "matched_poi_category": (row.get("matched_poi_category") or "").strip(),
                    "distance_to_store_meters": round(_to_float(row.get("distance_to_store_meters")), 2),
                    "is_inside_store_geofence": is_strict,
                    "dwell_time_sec": _to_int(row.get("DwellTimeSec")),
                    "speed_mps": round(_to_float(row.get("Speed_mps")), 2),
                })

    # Build period overlap + network metrics matching fct_store_cannibalization
    overlap_period: Dict[str, List[Dict[str, Any]]] = {"CATCHMENT": [], "STRICT_GEOFENCE": []}
    network_summary: Dict[str, Dict[str, Any]] = {}

    for cls in ("STRICT_GEOFENCE", "CATCHMENT"):
        net_devs = len(dev_stores[cls])
        multi_devs = sum(1 for sset in dev_stores[cls].values() if len(sset) >= 2)
        net_pct = round(multi_devs * 100.0 / net_devs, 2) if net_devs > 0 else 0.0
        avg_stores = round(sum(len(s) for s in dev_stores[cls].values()) / net_devs, 2) if net_devs > 0 else 0.0
        max_stores = max((len(s) for s in dev_stores[cls].values()), default=0)
        network_summary[cls] = {
            "network_unique_devices": net_devs,
            "network_multi_store_devices": multi_devs,
            "network_multi_store_pct": net_pct,
            "network_avg_stores_per_device": avg_stores,
            "network_max_stores_per_device": max_stores,
        }

        stores_sorted = sorted(store_devs[cls].keys())
        for i, sa in enumerate(stores_sorted):
            for sb in stores_sorted[i + 1 :]:
                da = store_devs[cls][sa]
                db = store_devs[cls][sb]
                shared = len(da & db)
                if shared == 0:
                    continue
                union = len(da | db)
                sa_info = store_map.get(sa, {})
                sb_info = store_map.get(sb, {})
                overlap_period[cls].append({
                    "store_a_id": sa,
                    "store_a_name": sa_info.get("poi_name", sa),
                    "store_a_lat": sa_info.get("latitude"),
                    "store_a_lon": sa_info.get("longitude"),
                    "store_b_id": sb,
                    "store_b_name": sb_info.get("poi_name", sb),
                    "store_b_lat": sb_info.get("latitude"),
                    "store_b_lon": sb_info.get("longitude"),
                    "visit_classification": cls,
                    "store_a_unique_visitors": len(da),
                    "store_b_unique_visitors": len(db),
                    "shared_unique_devices": shared,
                    "store_a_overlap_pct": round(shared * 100.0 / len(da), 2) if da else 0.0,
                    "store_b_overlap_pct": round(shared * 100.0 / len(db), 2) if db else 0.0,
                    "jaccard_overlap_pct": round(shared * 100.0 / union, 2) if union else 0.0,
                    **network_summary[cls],
                })
        overlap_period[cls].sort(key=lambda r: (-r["shared_unique_devices"], -r["jaccard_overlap_pct"]))

    # Build hourly overlap matching fct_hourly_store_overlap
    overlap_hourly: Dict[str, Dict[int, List[Dict[str, Any]]]] = {
        "CATCHMENT": defaultdict(list),
        "STRICT_GEOFENCE": defaultdict(list),
    }
    for (cls, vdate, vhour), smap in hr_store_devs.items():
        stores_h = sorted(smap.keys())
        for i, sa in enumerate(stores_h):
            for sb in stores_h[i + 1 :]:
                da = smap[sa]
                db = smap[sb]
                shared = len(da & db)
                if shared == 0:
                    continue
                sa_info = store_map.get(sa, {})
                sb_info = store_map.get(sb, {})
                overlap_hourly[cls][vhour].append({
                    "store_a_id": sa,
                    "store_a_name": sa_info.get("poi_name", sa),
                    "store_a_lat": sa_info.get("latitude"),
                    "store_a_lon": sa_info.get("longitude"),
                    "store_b_id": sb,
                    "store_b_name": sb_info.get("poi_name", sb),
                    "store_b_lat": sb_info.get("latitude"),
                    "store_b_lon": sb_info.get("longitude"),
                    "visit_date": vdate,
                    "visit_hour": vhour,
                    "visit_classification": cls,
                    "store_a_hourly_visitors": len(da),
                    "store_b_hourly_visitors": len(db),
                    "hourly_shared_devices": shared,
                    "store_a_hourly_overlap_pct": round(shared * 100.0 / len(da), 2) if da else 0.0,
                    "store_b_hourly_overlap_pct": round(shared * 100.0 / len(db), 2) if db else 0.0,
                })
        overlap_hourly[cls][vhour].sort(key=lambda r: (-r["hourly_shared_devices"], r["store_a_id"]))

    return {
        "pings_sample": sampled_pings,
        "total_observations": total_obs,
        "strict_observations": strict_obs,
        "unique_devices": len(all_devices),
        "dates": sorted(dates_seen),
        "hours": sorted(hours_seen),
        "overlap_period": overlap_period,
        "overlap_hourly": {k: dict(v) for k, v in overlap_hourly.items()},
        "network_summary": network_summary,
        "hourly_device_counts": {
            cls: {h: len(ds) for h, ds in hmap.items()}
            for cls, hmap in hr_cls_devs.items()
        },
        "store_unique_visitors": {
            cls: {sid: len(devs) for sid, devs in smap.items()}
            for cls, smap in store_devs.items()
        },
    }


def get_stores_response() -> Dict[str, Any]:
    stores = _load_local_stores()
    return {
        "data_source": "local_reference",
        "retrieved_at_utc": _utc_now_iso(),
        "count": len(stores),
        "stores": stores,
    }


def get_catchments_response() -> Dict[str, Any]:
    geojson = _load_local_catchments()
    return {
        "data_source": "local_processed",
        "retrieved_at_utc": _utc_now_iso(),
        "disclaimer": "Catchment areas represent a 500m proximity buffer, not a confirmed physical store visit.",
        "count": len(geojson.get("features", [])),
        "geojson": geojson,
    }


def get_gps_movements_response(
    hour: Optional[int] = None,
    poi_id: Optional[str] = None,
    limit: int = 2000,
    visit_date: Optional[str] = None,
) -> Dict[str, Any]:
    limit = max(1, min(int(limit), 5000))
    # Attempt read-only Snowflake query first
    where_clauses = ["LATITUDE BETWEEN -90.0 AND 90.0", "LONGITUDE BETWEEN -180.0 AND 180.0"]
    params: List[Any] = []
    if visit_date:
        where_clauses.append("VISIT_DATE = TO_DATE(%s, 'YYYY-MM-DD')")
        params.append(visit_date)
    if hour is not None and 0 <= hour <= 23:
        where_clauses.append("VISIT_HOUR = %s")
        params.append(hour)
    if poi_id:
        where_clauses.append("MATCHED_POI_ID = %s")
        params.append(poi_id)
    if hour is None and not poi_id:
        # Keep map representative across hours & strict/catchment pings without pulling all 301k rows
        where_clauses.append("(IS_INSIDE_STORE_GEOFENCE = TRUE OR MOD(COALESCE(PING_SEQUENCE, 0), 50) = 0)")

    sql = (
        "SELECT DEVICE_ID, TO_VARCHAR(OBSERVED_AT, 'YYYY-MM-DD HH24:MI:SS') AS OBSERVED_AT, "
        "TO_VARCHAR(VISIT_DATE, 'YYYY-MM-DD') AS VISIT_DATE, VISIT_HOUR, "
        "LATITUDE::FLOAT AS LATITUDE, LONGITUDE::FLOAT AS LONGITUDE, "
        "MOVEMENT_STATE, NEAREST_POI_ID, MATCHED_POI_ID, MATCHED_POI_NAME, MATCHED_POI_CATEGORY, "
        "DISTANCE_TO_STORE_METERS, IS_INSIDE_STORE_GEOFENCE, DWELL_TIME_SEC, SPEED_MPS "
        "FROM GEOPULSE_DB.STAGING.STG_CATCHMENT_MATCHES "
        f"WHERE {' AND '.join(where_clauses)} "
        "ORDER BY IS_INSIDE_STORE_GEOFENCE DESC, VISIT_HOUR ASC, OBSERVED_AT ASC "
        "LIMIT %s"
    )
    params.append(limit)
    sf_rows, err = query_snowflake_readonly(sql, tuple(params))

    if sf_rows is not None:
        cleaned = []
        for r in sf_rows:
            if not is_valid_coordinate(r.get("latitude"), r.get("longitude")):
                continue
            r["latitude"] = round(_to_float(r.get("latitude")), 6)
            r["longitude"] = round(_to_float(r.get("longitude")), 6)
            r["visit_hour"] = _to_int(r.get("visit_hour"), 0)
            r["distance_to_store_meters"] = round(_to_float(r.get("distance_to_store_meters")), 2)
            r["is_inside_store_geofence"] = _to_bool(r.get("is_inside_store_geofence"))
            r["dwell_time_sec"] = _to_int(r.get("dwell_time_sec"), 0)
            r["speed_mps"] = round(_to_float(r.get("speed_mps")), 2)
            cleaned.append(r)
        return {
            "data_source": "snowflake",
            "table": "GEOPULSE_DB.STAGING.STG_CATCHMENT_MATCHES",
            "retrieved_at_utc": _utc_now_iso(),
            "count": len(cleaned),
            "records": cleaned,
        }

    cache = _load_local_gps_and_overlap_cache()
    filtered = cache["pings_sample"]
    if visit_date:
        filtered = [r for r in filtered if r["visit_date"] == visit_date]
    if hour is not None and 0 <= hour <= 23:
        filtered = [r for r in filtered if r["visit_hour"] == hour]
    if poi_id:
        filtered = [r for r in filtered if r["matched_poi_id"] == poi_id]
    sliced = filtered[:limit]
    return {
        "data_source": "local_fallback",
        "retrieved_at_utc": _utc_now_iso(),
        "fallback_reason": err,
        "count": len(sliced),
        "total_dataset_observations": cache["total_observations"],
        "strict_dataset_observations": cache["strict_observations"],
        "records": sliced,
    }


def get_hourly_visitors_response(
    hour: Optional[int] = None,
    store_id: Optional[str] = None,
    visit_date: Optional[str] = None,
) -> Dict[str, Any]:
    where_clauses = ["VISIT_HOUR BETWEEN 0 AND 23"]
    params: List[Any] = []
    if visit_date:
        where_clauses.append("VISIT_DATE = TO_DATE(%s, 'YYYY-MM-DD')")
        params.append(visit_date)
    if hour is not None and 0 <= hour <= 23:
        where_clauses.append("VISIT_HOUR = %s")
        params.append(hour)
    if store_id:
        where_clauses.append("STORE_ID = %s")
        params.append(store_id)

    sql = (
        "SELECT STORE_HOURLY_SK, STORE_ID, STORE_NAME, STORE_CATEGORY, "
        "TO_VARCHAR(VISIT_DATE, 'YYYY-MM-DD') AS VISIT_DATE, VISIT_HOUR, "
        "UNIQUE_VISITORS, TOTAL_CATCHMENT_PINGS, GEOFENCE_UNIQUE_VISITORS, GEOFENCE_PINGS, "
        "AVG_DISTANCE_TO_STORE_METERS, MIN_DISTANCE_TO_STORE_METERS, AVG_DWELL_TIME_SEC, MAX_DWELL_TIME_SEC "
        "FROM GEOPULSE_DB.ANALYTICS.MART_HOURLY_STORE_VISITORS "
        f"WHERE {' AND '.join(where_clauses)} "
        "ORDER BY VISIT_DATE, VISIT_HOUR, STORE_ID LIMIT 500"
    )
    sf_rows, err = query_snowflake_readonly(sql, tuple(params) if params else None)
    store_map = _store_lookup_map()

    if sf_rows is not None:
        enriched = []
        for r in sf_rows:
            sid = str(r.get("store_id") or "").strip()
            s_info = store_map.get(sid, {})
            lat, lon = s_info.get("latitude"), s_info.get("longitude")
            if is_valid_coordinate(lat, lon):
                r["store_id"] = sid
                r["visit_hour"] = _to_int(r.get("visit_hour"), 0)
                r["unique_visitors"] = max(0, _to_int(r.get("unique_visitors"), 0))
                r["total_catchment_pings"] = max(0, _to_int(r.get("total_catchment_pings"), 0))
                r["geofence_unique_visitors"] = max(0, _to_int(r.get("geofence_unique_visitors"), 0))
                r["geofence_pings"] = max(0, _to_int(r.get("geofence_pings"), 0))
                r["avg_distance_to_store_meters"] = round(_to_float(r.get("avg_distance_to_store_meters")), 2)
                r["min_distance_to_store_meters"] = round(_to_float(r.get("min_distance_to_store_meters")), 2)
                r["avg_dwell_time_sec"] = round(_to_float(r.get("avg_dwell_time_sec")), 2)
                r["max_dwell_time_sec"] = max(0, _to_int(r.get("max_dwell_time_sec"), 0))
                r["latitude"] = lat
                r["longitude"] = lon
                enriched.append(r)
        return {
            "data_source": "snowflake",
            "table": "GEOPULSE_DB.ANALYTICS.MART_HOURLY_STORE_VISITORS",
            "retrieved_at_utc": _utc_now_iso(),
            "count": len(enriched),
            "records": enriched,
        }

    rows = _load_local_hourly_visitors()
    if visit_date:
        rows = [r for r in rows if r["visit_date"] == visit_date]
    if hour is not None and 0 <= hour <= 23:
        rows = [r for r in rows if r["visit_hour"] == hour]
    if store_id:
        rows = [r for r in rows if r["store_id"] == store_id]
    return {
        "data_source": "local_fallback",
        "retrieved_at_utc": _utc_now_iso(),
        "fallback_reason": err,
        "count": len(rows),
        "records": rows,
    }


def get_store_overlap_response(
    classification: str = "STRICT_GEOFENCE",
    hour: Optional[int] = None,
    visit_date: Optional[str] = None,
) -> Dict[str, Any]:
    cls = classification.strip().upper() if classification else "STRICT_GEOFENCE"
    if cls not in VALID_CLASSIFICATIONS:
        cls = "STRICT_GEOFENCE"

    store_map = _store_lookup_map()

    if hour is not None and 0 <= hour <= 23:
        where = ["VISIT_CLASSIFICATION = %s", "VISIT_HOUR = %s"]
        params: List[Any] = [cls, hour]
        if visit_date:
            where.append("VISIT_DATE = TO_DATE(%s, 'YYYY-MM-DD')")
            params.append(visit_date)
        sql = (
            "SELECT HOURLY_OVERLAP_SK, STORE_A_ID, STORE_A_NAME, STORE_B_ID, STORE_B_NAME, "
            "TO_VARCHAR(VISIT_DATE, 'YYYY-MM-DD') AS VISIT_DATE, VISIT_HOUR, VISIT_CLASSIFICATION, "
            "STORE_A_HOURLY_VISITORS, STORE_B_HOURLY_VISITORS, HOURLY_SHARED_DEVICES, "
            "STORE_A_HOURLY_OVERLAP_PCT, STORE_B_HOURLY_OVERLAP_PCT "
            "FROM GEOPULSE_DB.ANALYTICS.FCT_HOURLY_STORE_OVERLAP "
            f"WHERE {' AND '.join(where)} "
            "ORDER BY HOURLY_SHARED_DEVICES DESC LIMIT 100"
        )
        sf_rows, err = query_snowflake_readonly(sql, tuple(params))
        table_used = "GEOPULSE_DB.ANALYTICS.FCT_HOURLY_STORE_OVERLAP"
    else:
        sql = (
            "SELECT STORE_PAIR_SK, STORE_A_ID, STORE_A_NAME, STORE_B_ID, STORE_B_NAME, "
            "VISIT_CLASSIFICATION, STORE_A_UNIQUE_VISITORS, STORE_B_UNIQUE_VISITORS, "
            "SHARED_UNIQUE_DEVICES, STORE_A_OVERLAP_PCT, STORE_B_OVERLAP_PCT, JACCARD_OVERLAP_PCT, "
            "NETWORK_UNIQUE_DEVICES, NETWORK_MULTI_STORE_DEVICES, NETWORK_MULTI_STORE_PCT, "
            "NETWORK_AVG_STORES_PER_DEVICE, NETWORK_MAX_STORES_PER_DEVICE "
            "FROM GEOPULSE_DB.ANALYTICS.FCT_STORE_CANNIBALIZATION "
            "WHERE VISIT_CLASSIFICATION = %s "
            "ORDER BY SHARED_UNIQUE_DEVICES DESC, JACCARD_OVERLAP_PCT DESC LIMIT 100"
        )
        sf_rows, err = query_snowflake_readonly(sql, (cls,))
        table_used = "GEOPULSE_DB.ANALYTICS.FCT_STORE_CANNIBALIZATION"

    if sf_rows is not None:
        enriched = []
        for r in sf_rows:
            sa_id = str(r.get("store_a_id") or "").strip()
            sb_id = str(r.get("store_b_id") or "").strip()
            sa = store_map.get(sa_id, {})
            sb = store_map.get(sb_id, {})
            if not (is_valid_coordinate(sa.get("latitude"), sa.get("longitude")) and is_valid_coordinate(sb.get("latitude"), sb.get("longitude"))):
                continue
            r["store_a_id"] = sa_id
            r["store_b_id"] = sb_id
            r["store_a_lat"] = sa.get("latitude")
            r["store_a_lon"] = sa.get("longitude")
            r["store_b_lat"] = sb.get("latitude")
            r["store_b_lon"] = sb.get("longitude")
            enriched.append(r)
        return {
            "data_source": "snowflake",
            "table": table_used,
            "retrieved_at_utc": _utc_now_iso(),
            "classification": cls,
            "hour": hour,
            "date": visit_date,
            "disclaimer": "Mobility overlap indicates shared movement patterns and does not prove lost sales or revenue cannibalization.",
            "count": len(enriched),
            "records": enriched,
        }

    cache = _load_local_gps_and_overlap_cache()
    if hour is not None and 0 <= hour <= 23:
        records = cache["overlap_hourly"].get(cls, {}).get(hour, [])
        if visit_date:
            records = [r for r in records if r.get("visit_date") == visit_date]
    else:
        records = (
            cache["overlap_period"].get(cls, [])
            if not visit_date or visit_date in cache["dates"]
            else []
        )

    return {
        "data_source": "local_fallback",
        "retrieved_at_utc": _utc_now_iso(),
        "fallback_reason": err,
        "classification": cls,
        "hour": hour,
        "date": visit_date,
        "disclaimer": "Mobility overlap indicates shared movement patterns and does not prove lost sales or revenue cannibalization.",
        "count": len(records),
        "records": records,
    }


def _fetch_snowflake_summary(
    cls: str,
    hour: Optional[int],
    stores_count: int,
    overlap_res: Dict[str, Any],
    visit_date: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Query live Snowflake tables for summary KPIs without mixing local fallback metrics."""
    if visit_date:
        agg_sql = (
            "SELECT COUNT(DISTINCT DEVICE_ID) AS UNIQUE_DEVICES, "
            "COUNT(*) AS TOTAL_GPS_OBSERVATIONS, "
            "COUNT_IF(IS_INSIDE_STORE_GEOFENCE = TRUE) AS STRICT_GEOFENCE_OBSERVATIONS "
            "FROM GEOPULSE_DB.STAGING.STG_CATCHMENT_MATCHES "
            "WHERE VISIT_DATE = TO_DATE(%s, 'YYYY-MM-DD')"
        )
        agg_rows, _ = query_snowflake_readonly(agg_sql, (visit_date,))
    else:
        agg_sql = (
            "SELECT COUNT(DISTINCT DEVICE_ID) AS UNIQUE_DEVICES, "
            "COUNT(*) AS TOTAL_GPS_OBSERVATIONS, "
            "COUNT_IF(IS_INSIDE_STORE_GEOFENCE = TRUE) AS STRICT_GEOFENCE_OBSERVATIONS "
            "FROM GEOPULSE_DB.STAGING.STG_CATCHMENT_MATCHES"
        )
        agg_rows, _ = query_snowflake_readonly(agg_sql)
    if not agg_rows:
        return None

    hours_sql = (
        "SELECT DISTINCT TO_VARCHAR(VISIT_DATE, 'YYYY-MM-DD') AS VISIT_DATE, VISIT_HOUR "
        "FROM GEOPULSE_DB.ANALYTICS.MART_HOURLY_STORE_VISITORS "
        "ORDER BY VISIT_DATE, VISIT_HOUR"
    )
    hours_rows, _ = query_snowflake_readonly(hours_sql)
    if hours_rows is None:
        return None

    available_dates = sorted({str(r["visit_date"]) for r in hours_rows if r.get("visit_date")})
    available_hours = sorted({_to_int(r.get("visit_hour"), -1) for r in hours_rows if 0 <= _to_int(r.get("visit_hour"), -1) <= 23})

    net_multi_devs = 0
    net_multi_pct = 0.0
    net_avg_stores = 0.0
    overlap_records = overlap_res.get("records") or []
    if overlap_records and "network_multi_store_pct" in overlap_records[0]:
        first_rec = overlap_records[0]
        net_multi_devs = _to_int(first_rec.get("network_multi_store_devices"), 0)
        net_multi_pct = round(_to_float(first_rec.get("network_multi_store_pct")), 2)
        net_avg_stores = round(_to_float(first_rec.get("network_avg_stores_per_device")), 2)
    else:
        net_sql = (
            "SELECT NETWORK_MULTI_STORE_DEVICES, NETWORK_MULTI_STORE_PCT, NETWORK_AVG_STORES_PER_DEVICE "
            "FROM GEOPULSE_DB.ANALYTICS.FCT_STORE_CANNIBALIZATION "
            "WHERE VISIT_CLASSIFICATION = %s LIMIT 1"
        )
        net_rows, _ = query_snowflake_readonly(net_sql, (cls,))
        if net_rows:
            net_multi_devs = _to_int(net_rows[0].get("network_multi_store_devices"), 0)
            net_multi_pct = round(_to_float(net_rows[0].get("network_multi_store_pct")), 2)
            net_avg_stores = round(_to_float(net_rows[0].get("network_avg_stores_per_device")), 2)

    selected_hour_visitors = None
    selected_hour_strict_visitors = None
    selected_hour_catchment_visitors = None
    if hour is not None and 0 <= hour <= 23:
        hr_where = ["VISIT_HOUR = %s"]
        hr_params: List[Any] = [hour]
        if visit_date:
            hr_where.append("VISIT_DATE = TO_DATE(%s, 'YYYY-MM-DD')")
            hr_params.append(visit_date)
        hr_sql = (
            "SELECT COUNT(DISTINCT DEVICE_ID) AS CATCHMENT_DEVS, "
            "COUNT(DISTINCT CASE WHEN IS_INSIDE_STORE_GEOFENCE = TRUE THEN DEVICE_ID ELSE NULL END) AS STRICT_DEVS "
            "FROM GEOPULSE_DB.STAGING.STG_CATCHMENT_MATCHES "
            f"WHERE {' AND '.join(hr_where)}"
        )
        hr_rows, _ = query_snowflake_readonly(hr_sql, tuple(hr_params))
        if hr_rows:
            selected_hour_catchment_visitors = _to_int(hr_rows[0].get("catchment_devs"), 0)
            selected_hour_strict_visitors = _to_int(hr_rows[0].get("strict_devs"), 0)
            selected_hour_visitors = (
                selected_hour_strict_visitors if cls == "STRICT_GEOFENCE" else selected_hour_catchment_visitors
            )

    agg = agg_rows[0]
    return {
        "data_source": "snowflake",
        "retrieved_at_utc": _utc_now_iso(),
        "snowflake_status": get_snowflake_status(),
        "classification": cls,
        "selected_date": visit_date,
        "selected_hour": hour,
        "available_dates": available_dates,
        "available_hours": available_hours,
        "metrics": {
            "unique_devices": _to_int(agg.get("unique_devices"), 0),
            "store_count": stores_count,
            "total_gps_observations": _to_int(agg.get("total_gps_observations"), 0),
            "strict_geofence_observations": _to_int(agg.get("strict_geofence_observations"), 0),
            "network_multi_store_devices": net_multi_devs,
            "network_multi_store_pct": net_multi_pct,
            "network_avg_stores_per_device": net_avg_stores,
            "store_pair_count": overlap_res["count"],
            "selected_hour_unique_devices": selected_hour_visitors,
            "selected_hour_strict_devices": selected_hour_strict_visitors,
            "selected_hour_catchment_devices": selected_hour_catchment_visitors,
        },
    }


def get_summary_response(
    classification: str = "STRICT_GEOFENCE",
    hour: Optional[int] = None,
    visit_date: Optional[str] = None,
) -> Dict[str, Any]:
    cls = classification.strip().upper() if classification else "STRICT_GEOFENCE"
    if cls not in VALID_CLASSIFICATIONS:
        cls = "STRICT_GEOFENCE"

    stores = _load_local_stores()
    overlap_res = get_store_overlap_response(classification=cls, hour=hour, visit_date=visit_date)

    if overlap_res.get("data_source") == "snowflake":
        sf_summary = _fetch_snowflake_summary(
            cls, hour, len(stores), overlap_res, visit_date=visit_date
        )
        if sf_summary is not None:
            return sf_summary

    hourly_rows = _load_local_hourly_visitors()
    cache = _load_local_gps_and_overlap_cache()

    net = cache["network_summary"].get(cls, {})
    available_hours = sorted({r["visit_hour"] for r in hourly_rows}) or cache["hours"]
    available_dates = sorted({r["visit_date"] for r in hourly_rows}) or cache["dates"]
    date_has_data = not visit_date or visit_date in set(available_dates)

    selected_hour_visitors = None
    selected_hour_strict_visitors = None
    selected_hour_catchment_visitors = None
    if hour is not None and 0 <= hour <= 23:
        if date_has_data:
            h_counts = cache.get("hourly_device_counts", {})
            selected_hour_strict_visitors = h_counts.get("STRICT_GEOFENCE", {}).get(hour)
            selected_hour_catchment_visitors = h_counts.get("CATCHMENT", {}).get(hour)
        else:
            selected_hour_strict_visitors = 0
            selected_hour_catchment_visitors = 0
        selected_hour_visitors = (
            selected_hour_strict_visitors
            if cls == "STRICT_GEOFENCE"
            else selected_hour_catchment_visitors
        )

    return {
        "data_source": overlap_res["data_source"],
        "retrieved_at_utc": _utc_now_iso(),
        "snowflake_status": get_snowflake_status(),
        "classification": cls,
        "selected_date": visit_date,
        "selected_hour": hour,
        "available_dates": available_dates,
        "available_hours": available_hours,
        "metrics": {
            "unique_devices": cache["unique_devices"] if date_has_data else 0,
            "store_count": len(stores),
            "total_gps_observations": cache["total_observations"] if date_has_data else 0,
            "strict_geofence_observations": cache["strict_observations"] if date_has_data else 0,
            "network_multi_store_devices": net.get("network_multi_store_devices", 0) if date_has_data else 0,
            "network_multi_store_pct": net.get("network_multi_store_pct", 0.0) if date_has_data else 0.0,
            "network_avg_stores_per_device": net.get("network_avg_stores_per_device", 0.0) if date_has_data else 0.0,
            "store_pair_count": overlap_res["count"],
            "selected_hour_unique_devices": selected_hour_visitors,
            "selected_hour_strict_devices": selected_hour_strict_visitors,
            "selected_hour_catchment_devices": selected_hour_catchment_visitors,
        },
    }


VALID_COMPARISON_SORT_FIELDS = {
    "strict_unique_visitors",
    "catchment_unique_visitors",
    "avg_dwell_time_sec",
    "geofence_capture_pct",
    "total_catchment_pings",
    "store_name",
}


def _assemble_store_comparison_rows(
    stores: List[Dict[str, Any]],
    hourly_rows: List[Dict[str, Any]],
    period_unique_by_cls: Dict[str, Dict[str, int]],
    hour: Optional[int],
    category: Optional[str],
    store_id: Optional[str],
    sort_key: str,
    sort_order: str,
    visit_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Combine store metadata, hourly visitor metrics, and deduplicated store counts consistently."""
    hourly_by_store: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in hourly_rows:
        sid = str(row.get("store_id") or "").strip()
        if not sid:
            continue
        if visit_date and str(row.get("visit_date") or "") != visit_date:
            continue
        vh = _to_int(row.get("visit_hour"), -1)
        if not (0 <= vh <= 23):
            continue
        if hour is not None and vh != hour:
            continue
        hourly_by_store[sid].append(row)

    category_norm = category.strip().lower() if category else None
    store_id_norm = store_id.strip() if store_id else None

    rows: List[Dict[str, Any]] = []
    for store in stores:
        sid = store["poi_id"]
        if store_id_norm and sid != store_id_norm:
            continue
        if category_norm and category_norm != "all" and store.get("category", "").strip().lower() != category_norm:
            continue

        s_hours = sorted(hourly_by_store.get(sid, []), key=lambda r: _to_int(r.get("visit_hour"), 0))
        if (hour is not None or visit_date is not None) and not s_hours:
            continue

        total_catchment_pings = 0
        total_geofence_pings = 0
        weighted_dwell_sum = 0.0
        dwell_weight = 0
        weighted_dist_sum = 0.0
        dist_weight = 0
        max_dwell_sec = 0
        hourly_breakdown: List[Dict[str, Any]] = []

        for hr in s_hours:
            vh = _to_int(hr.get("visit_hour"), 0)
            c_vis = max(0, _to_int(hr.get("unique_visitors"), 0))
            g_vis = max(0, _to_int(hr.get("geofence_unique_visitors"), 0))
            c_pings = max(0, _to_int(hr.get("total_catchment_pings"), 0))
            g_pings = max(0, _to_int(hr.get("geofence_pings"), 0))
            avg_dwell = max(0.0, _to_float(hr.get("avg_dwell_time_sec"), 0.0))
            max_dwell = max(0, _to_int(hr.get("max_dwell_time_sec"), 0))
            avg_dist = max(0.0, _to_float(hr.get("avg_distance_to_store_meters"), 0.0))

            total_catchment_pings += c_pings
            total_geofence_pings += g_pings
            max_dwell_sec = max(max_dwell_sec, max_dwell)

            weight = c_pings if c_pings > 0 else 1
            if hr.get("avg_dwell_time_sec") is not None and avg_dwell >= 0:
                weighted_dwell_sum += avg_dwell * weight
                dwell_weight += weight
            if hr.get("avg_distance_to_store_meters") is not None and avg_dist >= 0:
                weighted_dist_sum += avg_dist * weight
                dist_weight += weight

            hourly_breakdown.append({
                "visit_date": str(hr.get("visit_date") or ""),
                "visit_hour": vh,
                "strict_unique_visitors": g_vis,
                "catchment_unique_visitors": c_vis,
                "total_catchment_pings": c_pings,
                "geofence_pings": g_pings,
                "avg_dwell_time_sec": round(avg_dwell, 2),
                "max_dwell_time_sec": max_dwell,
            })

        if hour is not None:
            strict_val: Optional[int] = sum(item["strict_unique_visitors"] for item in hourly_breakdown) if hourly_breakdown else None
            catchment_val: Optional[int] = sum(item["catchment_unique_visitors"] for item in hourly_breakdown) if hourly_breakdown else None
        else:
            strict_val = period_unique_by_cls.get("STRICT_GEOFENCE", {}).get(sid)
            catchment_val = period_unique_by_cls.get("CATCHMENT", {}).get(sid)

        if strict_val is None and catchment_val is None and not hourly_breakdown:
            continue

        has_reliable_dwell = total_catchment_pings > 0 and dwell_weight > 0 and weighted_dwell_sum > 0
        avg_dwell_time_sec = round(weighted_dwell_sum / dwell_weight, 2) if dwell_weight > 0 else 0.0
        avg_distance_meters = round(weighted_dist_sum / dist_weight, 2) if dist_weight > 0 else 0.0
        geofence_capture_pct = (
            round((total_geofence_pings * 100.0) / total_catchment_pings, 2)
            if total_catchment_pings > 0
            else 0.0
        )

        rows.append({
            "store_id": sid,
            "store_name": store["poi_name"],
            "category": store.get("category", "Retail"),
            "latitude": store["latitude"],
            "longitude": store["longitude"],
            "radius_meters": store.get("radius_meters", 0.0),
            "strict_unique_visitors": strict_val if strict_val is not None else 0,
            "catchment_unique_visitors": catchment_val if catchment_val is not None else 0,
            "has_exact_strict_count": strict_val is not None,
            "has_exact_catchment_count": catchment_val is not None,
            "has_reliable_dwell": has_reliable_dwell,
            "avg_dwell_time_sec": avg_dwell_time_sec,
            "max_dwell_time_sec": max_dwell_sec,
            "avg_distance_to_store_meters": avg_distance_meters,
            "total_catchment_pings": total_catchment_pings,
            "geofence_pings": total_geofence_pings,
            "geofence_capture_pct": geofence_capture_pct,
            "hours_observed": [item["visit_hour"] for item in hourly_breakdown],
            "hourly_breakdown": hourly_breakdown,
        })

    reverse = sort_order == "desc"
    if sort_key == "store_name":
        rows.sort(key=lambda r: (r["store_name"].lower(), r["store_id"]), reverse=reverse)
    else:
        rows.sort(
            key=lambda r: (r.get(sort_key, 0), r["catchment_unique_visitors"], r["store_name"].lower()),
            reverse=reverse,
        )
    return rows


def get_store_comparison_response(
    hour: Optional[int] = None,
    category: Optional[str] = None,
    store_id: Optional[str] = None,
    sort_by: str = "strict_unique_visitors",
    order: Optional[str] = None,
    visit_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Return validated store-level comparison metrics combining strict geofence, catchment, and dwell analytics."""
    if hour is not None and not (0 <= hour <= 23):
        raise ValueError("Invalid hour parameter: must be an integer between 0 and 23")

    sort_key = (sort_by or "strict_unique_visitors").strip().lower()
    if sort_key not in VALID_COMPARISON_SORT_FIELDS:
        allowed = ", ".join(sorted(VALID_COMPARISON_SORT_FIELDS))
        raise ValueError(f"Invalid sort_by parameter '{sort_by}'. Allowed values: {allowed}")

    sort_order = (order or ("asc" if sort_key == "store_name" else "desc")).strip().lower()
    if sort_order not in {"asc", "desc"}:
        raise ValueError("Invalid order parameter: must be 'asc' or 'desc'")

    stores = _load_local_stores()
    where_clauses = ["VISIT_HOUR BETWEEN 0 AND 23"]
    params: List[Any] = []
    if visit_date:
        where_clauses.append("VISIT_DATE = TO_DATE(%s, 'YYYY-MM-DD')")
        params.append(visit_date)
    if hour is not None:
        where_clauses.append("VISIT_HOUR = %s")
        params.append(hour)
    if store_id:
        where_clauses.append("STORE_ID = %s")
        params.append(store_id.strip())

    hourly_sql = (
        "SELECT STORE_ID, STORE_NAME, STORE_CATEGORY, "
        "TO_VARCHAR(VISIT_DATE, 'YYYY-MM-DD') AS VISIT_DATE, VISIT_HOUR, "
        "UNIQUE_VISITORS, TOTAL_CATCHMENT_PINGS, GEOFENCE_UNIQUE_VISITORS, GEOFENCE_PINGS, "
        "AVG_DISTANCE_TO_STORE_METERS, AVG_DWELL_TIME_SEC, MAX_DWELL_TIME_SEC "
        "FROM GEOPULSE_DB.ANALYTICS.MART_HOURLY_STORE_VISITORS "
        f"WHERE {' AND '.join(where_clauses)} "
        "ORDER BY VISIT_DATE, VISIT_HOUR, STORE_ID LIMIT 500"
    )
    sf_hourly_rows, err = query_snowflake_readonly(hourly_sql, tuple(params) if params else None)

    data_source = "local_fallback"
    fallback_reason = err
    tables_used: List[str] = []

    if sf_hourly_rows is not None:
        period_unique_by_cls: Dict[str, Dict[str, int]] = {"STRICT_GEOFENCE": {}, "CATCHMENT": {}}
        sf_period_ok = True
        if hour is None:
            pair_sql = (
                "SELECT STORE_A_ID, STORE_B_ID, VISIT_CLASSIFICATION, "
                "STORE_A_UNIQUE_VISITORS, STORE_B_UNIQUE_VISITORS "
                "FROM GEOPULSE_DB.ANALYTICS.FCT_STORE_CANNIBALIZATION "
                "WHERE VISIT_CLASSIFICATION IN ('STRICT_GEOFENCE', 'CATCHMENT')"
            )
            pair_rows, pair_err = query_snowflake_readonly(pair_sql)
            if pair_rows is None:
                sf_period_ok = False
                fallback_reason = pair_err
            else:
                for p in pair_rows:
                    p_cls = str(p.get("visit_classification") or "").strip().upper()
                    if p_cls not in VALID_CLASSIFICATIONS:
                        continue
                    sa = str(p.get("store_a_id") or "").strip()
                    sb = str(p.get("store_b_id") or "").strip()
                    if sa and p.get("store_a_unique_visitors") is not None:
                        period_unique_by_cls[p_cls][sa] = max(0, _to_int(p.get("store_a_unique_visitors"), 0))
                    if sb and p.get("store_b_unique_visitors") is not None:
                        period_unique_by_cls[p_cls][sb] = max(0, _to_int(p.get("store_b_unique_visitors"), 0))

        if sf_period_ok:
            data_source = "snowflake"
            fallback_reason = None
            tables_used = ["GEOPULSE_DB.ANALYTICS.MART_HOURLY_STORE_VISITORS"]
            if hour is None:
                tables_used.append("GEOPULSE_DB.ANALYTICS.FCT_STORE_CANNIBALIZATION")
            hourly_rows = sf_hourly_rows
        else:
            hourly_rows = _load_local_hourly_visitors()
            period_unique_by_cls = _load_local_gps_and_overlap_cache().get("store_unique_visitors", {})
    else:
        hourly_rows = _load_local_hourly_visitors()
        period_unique_by_cls = _load_local_gps_and_overlap_cache().get("store_unique_visitors", {})

    compared_rows = _assemble_store_comparison_rows(
        stores=stores,
        hourly_rows=hourly_rows,
        period_unique_by_cls=period_unique_by_cls,
        hour=hour,
        category=category,
        store_id=store_id,
        sort_key=sort_key,
        sort_order=sort_order,
        visit_date=visit_date,
    )

    total_c_pings = sum(r["total_catchment_pings"] for r in compared_rows)
    total_g_pings = sum(r["geofence_pings"] for r in compared_rows)
    avg_capture = round((total_g_pings * 100.0) / total_c_pings, 2) if total_c_pings > 0 else 0.0
    peak_strict = max(compared_rows, key=lambda r: r["strict_unique_visitors"], default=None)
    peak_catchment = max(compared_rows, key=lambda r: r["catchment_unique_visitors"], default=None)

    response: Dict[str, Any] = {
        "data_source": data_source,
        "retrieved_at_utc": _utc_now_iso(),
        "filters": {
            "date": visit_date,
            "hour": hour,
            "category": category.strip() if category else None,
            "store_id": store_id.strip() if store_id else None,
            "sort_by": sort_key,
            "order": sort_order,
        },
        "count": len(compared_rows),
        "summary": {
            "total_catchment_pings": total_c_pings,
            "total_geofence_pings": total_g_pings,
            "avg_geofence_capture_pct": avg_capture,
            "peak_strict_store_id": peak_strict["store_id"] if peak_strict else None,
            "peak_catchment_store_id": peak_catchment["store_id"] if peak_catchment else None,
        },
        "stores": compared_rows,
    }
    if data_source == "snowflake":
        response["tables"] = tables_used
    else:
        response["fallback_reason"] = fallback_reason
    return response


@lru_cache(maxsize=64)
def _cached_local_h3_cells(
    resolution: int,
    hour: Optional[int],
    visit_date: Optional[str],
    classification: str,
    poi_id: Optional[str],
    include_boundary: bool,
) -> Tuple[Dict[str, Any], ...]:
    """Cache local H3 aggregations per filter tuple so interactive hour scrubbing stays instant."""
    catchment_path = PROCESSED_DATA_DIR / "gps_catchment_matches.csv"
    store_map = _store_lookup_map()
    if catchment_path.exists():
        cells = aggregate_h3_from_csv(
            csv_path=catchment_path,
            resolution=resolution,
            hour=hour,
            visit_date=visit_date,
            classification=classification,
            poi_id=poi_id,
            store_lookup=store_map,
            include_boundary=include_boundary,
        )
    else:
        sample_rows = _load_local_gps_and_overlap_cache().get("pings_sample", [])
        cells = aggregate_h3_from_rows(
            rows=sample_rows,
            resolution=resolution,
            hour=hour,
            visit_date=visit_date,
            classification=classification,
            poi_id=poi_id,
            store_lookup=store_map,
            include_boundary=include_boundary,
        )
    return tuple(cells)


def get_h3_aggregation_response(
    resolution: int = DEFAULT_H3_RESOLUTION,
    hour: Optional[int] = None,
    visit_date: Optional[str] = None,
    classification: str = "STRICT_GEOFENCE",
    poi_id: Optional[str] = None,
    include_boundary: bool = False,
) -> Dict[str, Any]:
    """
    Return deduplicated H3 hexagonal spatial aggregations for the selected corridor filters.
    Reads read-only Snowflake staging rows when live Snowflake is active; otherwise aggregates
    from cached local catchment telemetry with full strict-vs-catchment separation.
    """
    res = validate_h3_resolution(resolution)
    target_hour = validate_hour(hour)
    cls = normalize_classification(classification)
    target_date = visit_date.strip() if visit_date else None
    target_poi = poi_id.strip() if poi_id else None

    where = ["LATITUDE IS NOT NULL", "LONGITUDE IS NOT NULL"]
    params: List[Any] = []
    if target_date:
        where.append("VISIT_DATE = TO_DATE(%s, 'YYYY-MM-DD')")
        params.append(target_date)
    if target_hour is not None:
        where.append("VISIT_HOUR = %s")
        params.append(target_hour)
    if target_poi:
        where.append("MATCHED_POI_ID = %s")
        params.append(target_poi)

    sql = (
        "SELECT DEVICE_ID, LATITUDE, LONGITUDE, "
        "TO_VARCHAR(VISIT_DATE, 'YYYY-MM-DD') AS VISIT_DATE, VISIT_HOUR, "
        "MATCHED_POI_ID, MATCHED_POI_NAME, IS_INSIDE_STORE_GEOFENCE "
        "FROM GEOPULSE_DB.STAGING.STG_CATCHMENT_MATCHES "
        f"WHERE {' AND '.join(where)}"
    )
    sf_rows, err = query_snowflake_readonly(sql, tuple(params))
    if sf_rows is not None:
        cells = aggregate_h3_from_rows(
            rows=sf_rows,
            resolution=res,
            hour=target_hour,
            visit_date=target_date,
            classification=cls,
            poi_id=target_poi,
            store_lookup=_store_lookup_map(),
            include_boundary=include_boundary,
        )
        data_source = "snowflake"
        fallback_reason = None
    else:
        cells = [
            dict(cell)
            for cell in _cached_local_h3_cells(
                res,
                target_hour,
                target_date,
                cls,
                target_poi,
                include_boundary,
            )
        ]
        data_source = "local_fallback"
        fallback_reason = err

    total_observations = sum(c["observation_count"] for c in cells)
    max_unique = max((c["unique_visitors"] for c in cells), default=0)
    total_cell_visitor_visits = sum(c["unique_visitors"] for c in cells)

    response: Dict[str, Any] = {
        "data_source": data_source,
        "retrieved_at_utc": _utc_now_iso(),
        "classification": cls,
        "resolution": res,
        "hour": target_hour,
        "date": target_date,
        "poi_id": target_poi,
        "count": len(cells),
        "summary": {
            "total_cells": len(cells),
            "total_observations": total_observations,
            "max_unique_visitors": max_unique,
            "total_cell_visitor_visits": total_cell_visitor_visits,
        },
        "hexagons": cells,
    }
    if data_source == "snowflake":
        response["table"] = "GEOPULSE_DB.STAGING.STG_CATCHMENT_MATCHES"
    else:
        response["fallback_reason"] = fallback_reason
    return response
