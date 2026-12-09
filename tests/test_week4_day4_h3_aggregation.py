"""
Week 4 Day 4 Tests: H3 Spatial Aggregation, PySpark Integration, and /api/h3-aggregation Endpoint.

Covers:
1. H3 coordinate conversion, WGS-84 boundary validation, and configurable resolution validation.
2. Spatial aggregation correctness, visitor deduplication vs observation counts, strict vs catchment separation.
3. Hour filtering, invalid hour/resolution handling, and empty dataset handling.
4. Distributed PySpark H3 aggregation via `aggregate_h3_spark_df`.
5. `/api/h3-aggregation` router & HTTP endpoint validation + existing API backward compatibility.
"""

from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.server import GeoPulseRequestHandler, route_api_request
from src.processing.h3_aggregator import (
    DEFAULT_H3_RESOLUTION,
    aggregate_h3_from_rows,
    aggregate_h3_spark_df,
    h3_cell_boundary_geojson,
    is_valid_wgs84,
    lat_lng_to_h3,
    validate_h3_resolution,
    validate_hour,
)


class TestH3ValidationAndConversion(unittest.TestCase):
    def test_wgs84_validation_rejects_invalid_and_non_finite_coords(self):
        self.assertTrue(is_valid_wgs84(40.7505, -73.9880))
        self.assertFalse(is_valid_wgs84(95.0, -73.98))
        self.assertFalse(is_valid_wgs84(40.75, -181.0))
        self.assertFalse(is_valid_wgs84(None, -73.98))
        self.assertFalse(is_valid_wgs84(float("nan"), -73.98))
        self.assertFalse(is_valid_wgs84(float("inf"), -73.98))
        self.assertFalse(is_valid_wgs84(True, -73.98))

    def test_resolution_and_hour_validation(self):
        self.assertEqual(validate_h3_resolution(DEFAULT_H3_RESOLUTION), 10)
        self.assertEqual(validate_h3_resolution("9"), 9)
        for bad_res in (2, 15, "abc", 9.5, True):
            with self.assertRaises(ValueError):
                validate_h3_resolution(bad_res)

        self.assertIsNone(validate_hour(None))
        self.assertEqual(validate_hour(0), 0)
        self.assertEqual(validate_hour(23), 23)
        for bad_hr in (-1, 24, "nope", False):
            with self.assertRaises(ValueError):
                validate_hour(bad_hr)

    def test_lat_lng_to_h3_and_boundary_geojson(self):
        cell = lat_lng_to_h3(40.750504, -73.988045, resolution=10)
        self.assertIsInstance(cell, str)
        self.assertEqual(len(cell), 15)
        self.assertIsNone(lat_lng_to_h3(999.0, -73.98, resolution=10))

        ring = h3_cell_boundary_geojson(cell)
        self.assertGreaterEqual(len(ring), 7)
        self.assertEqual(ring[0], ring[-1])


class TestH3SpatialAggregation(unittest.TestCase):
    def test_deduplicates_visitors_and_separates_strict_vs_catchment(self):
        rows = [
            {
                "DeviceID": "DEV_1",
                "Lat": "40.750800",
                "Long": "-73.989200",
                "Timestamp": "2026-11-12 10:05:00",
                "matched_poi_id": "POI_MACYS_01",
                "matched_poi_name": "Macy's Herald Square Flagship",
                "matched_poi_category": "Department Store",
                "is_inside_store_geofence": "True",
            },
            {
                "DeviceID": "DEV_1",
                "Lat": "40.750805",
                "Long": "-73.989205",
                "Timestamp": "2026-11-12 10:15:00",
                "matched_poi_id": "POI_MACYS_01",
                "matched_poi_name": "Macy's Herald Square Flagship",
                "matched_poi_category": "Department Store",
                "is_inside_store_geofence": "True",
            },
            {
                "DeviceID": "DEV_2",
                "Lat": "40.750810",
                "Long": "-73.989210",
                "Timestamp": "2026-11-12 10:20:00",
                "matched_poi_id": "POI_MACYS_01",
                "matched_poi_name": "Macy's Herald Square Flagship",
                "matched_poi_category": "Department Store",
                "is_inside_store_geofence": "False",
            },
            # Invalid coordinate row must be ignored safely
            {
                "DeviceID": "DEV_BAD",
                "Lat": "999.0",
                "Long": "-73.989",
                "Timestamp": "2026-11-12 10:25:00",
                "matched_poi_id": "POI_MACYS_01",
                "is_inside_store_geofence": "True",
            },
        ]

        strict_cells = aggregate_h3_from_rows(
            rows, resolution=10, hour=10, classification="STRICT_GEOFENCE", include_boundary=True
        )
        self.assertEqual(len(strict_cells), 1)
        c = strict_cells[0]
        self.assertEqual(c["unique_visitors"], 1)
        self.assertEqual(c["strict_unique_visitors"], 1)
        self.assertEqual(c["catchment_unique_visitors"], 2)
        self.assertEqual(c["observation_count"], 3)
        self.assertEqual(c["strict_observations"], 2)
        self.assertIn("boundary", c)

        catchment_cells = aggregate_h3_from_rows(rows, resolution=10, hour=10, classification="CATCHMENT")
        self.assertEqual(catchment_cells[0]["unique_visitors"], 2)

        # Empty hour returns []
        self.assertEqual(aggregate_h3_from_rows(rows, resolution=10, hour=3), [])
        # Empty dataset returns []
        self.assertEqual(aggregate_h3_from_rows([], resolution=10), [])

    def test_pyspark_distributed_h3_aggregation(self):
        from src.processing.sedona_processor import get_sedona_spark_session

        spark = get_sedona_spark_session(app_name="GeoPulse_H3_Test")
        sample = [
            ("DEV_1", 40.750800, -73.989200, "2026-11-12 10:05:00", "POI_MACYS_01", True),
            ("DEV_1", 40.750805, -73.989205, "2026-11-12 10:15:00", "POI_MACYS_01", True),
            ("DEV_2", 40.750810, -73.989210, "2026-11-12 10:20:00", "POI_MACYS_01", False),
            ("DEV_BAD", 999.0, -73.989210, "2026-11-12 10:25:00", "POI_MACYS_01", True),
        ]
        df = spark.createDataFrame(
            sample,
            ["DeviceID", "Lat", "Long", "Timestamp", "matched_poi_id", "is_inside_store_geofence"],
        ).coalesce(1)
        agg_df = aggregate_h3_spark_df(df, resolution=10)
        collected = agg_df.collect()
        self.assertEqual(len(collected), 1)
        row = collected[0].asDict()
        self.assertEqual(row["observation_count"], 3)
        self.assertEqual(row["catchment_unique_visitors"], 2)
        self.assertEqual(row["strict_unique_visitors"], 1)
        self.assertEqual(row["visit_hour"], 10)


class TestH3APIEndpointAndBackwardCompatibility(unittest.TestCase):
    def test_router_h3_endpoint_real_data_and_error_handling(self):
        status, body = route_api_request(
            "/api/h3-aggregation",
            {"resolution": ["10"], "hour": ["10"], "classification": ["STRICT_GEOFENCE"]},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["resolution"], 10)
        self.assertEqual(body["hour"], 10)
        self.assertGreater(body["count"], 0)
        first = body["hexagons"][0]
        for key in (
            "h3_index",
            "center_lat",
            "center_lon",
            "unique_visitors",
            "observation_count",
            "primary_poi_id",
        ):
            self.assertIn(key, first)

        # Empty hour succeeds with 0 hexagons
        status_empty, body_empty = route_api_request("/api/h3-aggregation", {"hour": ["3"]})
        self.assertEqual(status_empty, 200)
        self.assertEqual(body_empty["count"], 0)
        self.assertEqual(body_empty["hexagons"], [])

        # Invalid hour or resolution raises ValueError (HTTP 400 in server)
        with self.assertRaises(ValueError):
            route_api_request("/api/h3-aggregation", {"hour": ["25"]})
        with self.assertRaises(ValueError):
            route_api_request("/api/h3-aggregation", {"resolution": ["2"]})

        # Existing endpoints remain backward compatible
        for path in ("/api/health", "/api/stores", "/api/catchments", "/api/summary", "/api/hourly-visitors"):
            s, _ = route_api_request(path, {})
            self.assertEqual(s, 200)

    def test_http_server_h3_200_and_400(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), GeoPulseRequestHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}/api/h3-aggregation?resolution=10&hour=10") as resp:
                self.assertEqual(resp.status, 200)
                payload = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(payload["resolution"], 10)
                self.assertGreater(payload["count"], 0)

            with self.assertRaises(HTTPError) as ctx:
                urlopen(f"http://127.0.0.1:{port}/api/h3-aggregation?resolution=99")
            self.assertEqual(ctx.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
