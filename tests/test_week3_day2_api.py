"""
Unit and integration tests for Week 3 Day 2 Lightweight Python API Backend.
Tests read-only SQL guards, coordinate validation, Snowflake fallback behavior,
endpoint schemas, strict vs catchment separation, and HTTP JSON serving.
"""

from datetime import date, datetime
from decimal import Decimal
import json
import os
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.request import urlopen
from urllib.error import HTTPError

from backend.data_service import (
    get_gps_movements_response,
    get_hourly_visitors_response,
    get_store_overlap_response,
    get_summary_response,
    is_valid_coordinate,
)
from backend.server import GeoPulseRequestHandler, route_api_request, sanitize_json_value
from backend.snowflake_client import is_read_only_sql, normalize_db_value, redact_sensitive_text


class TestReadOnlyAndValidationGuards(unittest.TestCase):
    """Validate SQL safety and coordinate validation helpers."""

    def test_is_read_only_sql(self):
        self.assertTrue(is_read_only_sql("SELECT * FROM GEOPULSE_DB.ANALYTICS.FCT_STORE_CANNIBALIZATION"))
        self.assertTrue(is_read_only_sql("  with cte as (select 1) select * from cte"))
        self.assertFalse(is_read_only_sql(""))
        self.assertFalse(is_read_only_sql("DELETE FROM FCT_STORE_CANNIBALIZATION"))
        self.assertFalse(is_read_only_sql("INSERT INTO RAW_GPS_PINGS VALUES (1)"))
        self.assertFalse(is_read_only_sql("UPDATE STG_GPS_PINGS SET DEVICE_ID='X'"))
        self.assertFalse(is_read_only_sql("DROP TABLE FCT_STORE_CANNIBALIZATION"))
        self.assertFalse(is_read_only_sql("SELECT * FROM X; DROP TABLE Y"))

    def test_coordinate_validation(self):
        self.assertTrue(is_valid_coordinate(40.7508, -73.9892))
        self.assertFalse(is_valid_coordinate(None, -73.98))
        self.assertFalse(is_valid_coordinate(True, -73.98))
        self.assertFalse(is_valid_coordinate(95.0, -73.98))
        self.assertFalse(is_valid_coordinate(40.75, -185.0))
        self.assertFalse(is_valid_coordinate("bad", "-73.98"))
        self.assertFalse(is_valid_coordinate(float("nan"), -73.98))

    def test_decimal_date_and_redaction_sanitization(self):
        self.assertEqual(normalize_db_value(Decimal("40.750800")), 40.7508)
        self.assertEqual(normalize_db_value(Decimal("10")), 10)
        self.assertIsNone(normalize_db_value(Decimal("NaN")))
        self.assertEqual(normalize_db_value(date(2026, 11, 12)), "2026-11-12")
        self.assertEqual(normalize_db_value(datetime(2026, 11, 12, 10, 5, 0)), "2026-11-12T10:05:00")

        payload = sanitize_json_value({
            "lat": Decimal("40.750800"),
            "dt": date(2026, 11, 12),
            "bad_float": float("nan"),
        })
        serialized = json.dumps(payload, allow_nan=False)
        parsed = json.loads(serialized)
        self.assertEqual(parsed["lat"], 40.7508)
        self.assertEqual(parsed["dt"], "2026-11-12")
        self.assertIsNone(parsed["bad_float"])

        os.environ["SNOWFLAKE_PASSWORD"] = "super_secret_pw_123"
        try:
            redacted = redact_sensitive_text("Auth failed password=super_secret_pw_123")
            self.assertNotIn("super_secret_pw_123", redacted)
        finally:
            os.environ.pop("SNOWFLAKE_PASSWORD", None)


class TestAPIRouterEndpoints(unittest.TestCase):
    """Validate all API endpoints, schemas, filters, and fallback handling."""

    def setUp(self):
        # Ensure clean offline fallback testing even if env vars vary
        self._orig_pw = os.environ.pop("SNOWFLAKE_PASSWORD", None)

    def tearDown(self):
        if self._orig_pw is not None:
            os.environ["SNOWFLAKE_PASSWORD"] = self._orig_pw

    def test_health_endpoint(self):
        status, payload = route_api_request("/api/health", {})
        self.assertEqual(status, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertIn("snowflake", payload)
        self.assertNotIn("password", json.dumps(payload).lower().replace("password_configured", ""))

    def test_stores_endpoint(self):
        status, payload = route_api_request("/api/stores", {})
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 10)
        store = payload["stores"][0]
        for key in ("poi_id", "poi_name", "category", "latitude", "longitude", "radius_meters"):
            self.assertIn(key, store)

    def test_catchments_endpoint(self):
        status, payload = route_api_request("/api/catchments", {})
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 10)
        self.assertEqual(payload["geojson"]["type"], "FeatureCollection")
        self.assertIn("disclaimer", payload)

    def test_gps_movements_with_filters_and_fallback(self):
        status, payload = route_api_request("/api/gps-movements", {"hour": ["10"], "limit": ["50"]})
        self.assertEqual(status, 200)
        self.assertEqual(payload["data_source"], "local_fallback")
        self.assertLessEqual(payload["count"], 50)
        self.assertGreater(payload["count"], 0)
        for rec in payload["records"]:
            self.assertEqual(rec["visit_hour"], 10)
            self.assertTrue(-90.0 <= rec["latitude"] <= 90.0)
            self.assertTrue(-180.0 <= rec["longitude"] <= 180.0)

    def test_hourly_visitors_endpoint(self):
        status, payload = route_api_request("/api/hourly-visitors", {"hour": ["11"]})
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 10)
        for rec in payload["records"]:
            self.assertEqual(rec["visit_hour"], 11)
            self.assertGreaterEqual(rec["unique_visitors"], 0)
            self.assertGreaterEqual(rec["geofence_unique_visitors"], 0)

    def test_store_overlap_strict_vs_catchment_and_canonical_order(self):
        st_s, pl_s = route_api_request("/api/store-overlap", {"classification": ["STRICT_GEOFENCE"]})
        st_c, pl_c = route_api_request("/api/store-overlap", {"classification": ["CATCHMENT"]})
        self.assertEqual(st_s, 200)
        self.assertEqual(st_c, 200)
        self.assertEqual(pl_s["classification"], "STRICT_GEOFENCE")
        self.assertEqual(pl_c["classification"], "CATCHMENT")
        self.assertEqual(pl_s["count"], 45)
        self.assertEqual(pl_c["count"], 45)
        for r in pl_s["records"]:
            self.assertLess(r["store_a_id"], r["store_b_id"])
            self.assertTrue(0.0 <= r["store_a_overlap_pct"] <= 100.0)
            self.assertTrue(0.0 <= r["jaccard_overlap_pct"] <= 100.0)
        # Strict has real differentiation while Catchment saturates at 100%
        self.assertTrue(any(r["jaccard_overlap_pct"] < 100.0 for r in pl_s["records"]))
        self.assertTrue(all(r["jaccard_overlap_pct"] == 100.0 for r in pl_c["records"]))

    def test_hourly_store_overlap_endpoint(self):
        status, payload = route_api_request("/api/store-overlap", {"classification": ["STRICT_GEOFENCE"], "hour": ["12"]})
        self.assertEqual(status, 200)
        self.assertEqual(payload["count"], 44)
        for r in payload["records"]:
            self.assertEqual(r["visit_hour"], 12)
            self.assertLess(r["store_a_id"], r["store_b_id"])

    def test_summary_endpoint(self):
        status, payload = route_api_request("/api/summary", {"classification": ["STRICT_GEOFENCE"], "hour": ["10"]})
        self.assertEqual(status, 200)
        metrics = payload["metrics"]
        self.assertEqual(metrics["unique_devices"], 100)
        self.assertEqual(metrics["store_count"], 10)
        self.assertEqual(metrics["total_gps_observations"], 301965)
        self.assertEqual(metrics["strict_geofence_observations"], 12511)
        self.assertEqual(metrics["selected_hour_unique_devices"], 96)

    def test_error_handling_bad_params_and_404(self):
        status, _ = route_api_request("/api/unknown", {})
        self.assertEqual(status, 404)
        with self.assertRaises(ValueError):
            route_api_request("/api/hourly-visitors", {"hour": ["not_a_number"]})


class TestHTTPServerIntegration(unittest.TestCase):
    """Spin up an ephemeral local HTTP server and verify real HTTP JSON responses."""

    def test_http_get_stores_and_400_handling(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), GeoPulseRequestHandler)
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urlopen(f"http://127.0.0.1:{port}/api/stores", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                body = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(body["count"], 10)

            with self.assertRaises(HTTPError) as ctx:
                urlopen(f"http://127.0.0.1:{port}/api/hourly-visitors?hour=abc", timeout=5)
            self.assertEqual(ctx.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()

    def test_snowflake_decimal_rows_serialize_cleanly_over_http(self):
        """Regression test for Decimal/Date types returned by snowflake-connector-python."""
        mock_gps = [{
            "device_id": "DEV_000001",
            "observed_at": "2026-11-12 10:00:00",
            "visit_date": date(2026, 11, 12),
            "visit_hour": Decimal("10"),
            "latitude": Decimal("40.750800"),
            "longitude": Decimal("-73.989200"),
            "movement_state": "DWELLING",
            "nearest_poi_id": "POI_MACYS_01",
            "matched_poi_id": "POI_MACYS_01",
            "matched_poi_name": "Macy's Herald Square Flagship",
            "matched_poi_category": "Department Store",
            "distance_to_store_meters": Decimal("12.34"),
            "is_inside_store_geofence": True,
            "dwell_time_sec": Decimal("120"),
            "speed_mps": Decimal("0.25"),
        }]

        with patch("backend.data_service.query_snowflake_readonly", return_value=(mock_gps, None)):
            server = ThreadingHTTPServer(("127.0.0.1", 0), GeoPulseRequestHandler)
            port = server.server_port
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urlopen(f"http://127.0.0.1:{port}/api/gps-movements?limit=5", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    body = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(body["data_source"], "snowflake")
                    self.assertEqual(body["count"], 1)
                    self.assertIsInstance(body["records"][0]["latitude"], float)
                    self.assertEqual(body["records"][0]["visit_hour"], 10)
            finally:
                server.shutdown()
                server.server_close()

    def test_snowflake_live_path_all_analytics_endpoints(self):
        """Ensure hourly, overlap, and summary endpoints handle Snowflake Decimal results cleanly."""
        def fake_sf(sql, params=None):
            upper = sql.upper()
            if "MART_HOURLY_STORE_VISITORS" in upper and "AVG_DISTANCE_TO_STORE_METERS" in upper:
                return ([{
                    "store_hourly_sk": "sk1",
                    "store_id": "POI_MACYS_01",
                    "store_name": "Macy's Herald Square Flagship",
                    "store_category": "Department Store",
                    "visit_date": "2026-11-12",
                    "visit_hour": Decimal("10"),
                    "unique_visitors": Decimal("100"),
                    "total_catchment_pings": Decimal("3200"),
                    "geofence_unique_visitors": Decimal("35"),
                    "geofence_pings": Decimal("250"),
                    "avg_distance_to_store_meters": Decimal("210.45"),
                    "min_distance_to_store_meters": Decimal("4.10"),
                    "avg_dwell_time_sec": Decimal("95.50"),
                    "max_dwell_time_sec": Decimal("600"),
                }], None)
            if "FCT_STORE_CANNIBALIZATION" in upper and "STORE_PAIR_SK" in upper:
                return ([{
                    "store_pair_sk": "pair1",
                    "store_a_id": "POI_APPLE_02",
                    "store_a_name": "Apple Store Retail",
                    "store_b_id": "POI_MACYS_01",
                    "store_b_name": "Macy's Herald Square Flagship",
                    "visit_classification": "STRICT_GEOFENCE",
                    "store_a_unique_visitors": Decimal("76"),
                    "store_b_unique_visitors": Decimal("89"),
                    "shared_unique_devices": Decimal("67"),
                    "store_a_overlap_pct": Decimal("88.16"),
                    "store_b_overlap_pct": Decimal("75.28"),
                    "jaccard_overlap_pct": Decimal("68.37"),
                    "network_unique_devices": Decimal("100"),
                    "network_multi_store_devices": Decimal("100"),
                    "network_multi_store_pct": Decimal("100.00"),
                    "network_avg_stores_per_device": Decimal("7.52"),
                    "network_max_stores_per_device": Decimal("10"),
                }], None)
            if "COUNT(DISTINCT DEVICE_ID) AS UNIQUE_DEVICES" in upper:
                return ([{
                    "unique_devices": Decimal("100"),
                    "total_gps_observations": Decimal("301965"),
                    "strict_geofence_observations": Decimal("12511"),
                }], None)
            if "DISTINCT TO_VARCHAR(VISIT_DATE" in upper:
                return ([{"visit_date": "2026-11-12", "visit_hour": Decimal("10")}], None)
            if "COUNT(DISTINCT DEVICE_ID) AS CATCHMENT_DEVS" in upper:
                return ([{"catchment_devs": Decimal("100"), "strict_devs": Decimal("96")}], None)
            return ([], None)

        with patch("backend.data_service.query_snowflake_readonly", side_effect=fake_sf):
            hourly = get_hourly_visitors_response(hour=10)
            overlap = get_store_overlap_response(classification="STRICT_GEOFENCE")
            summary = get_summary_response(classification="STRICT_GEOFENCE", hour=10)

            self.assertEqual(hourly["data_source"], "snowflake")
            self.assertEqual(hourly["records"][0]["avg_distance_to_store_meters"], 210.45)
            self.assertEqual(overlap["data_source"], "snowflake")
            self.assertEqual(overlap["records"][0]["jaccard_overlap_pct"], Decimal("68.37"))
            self.assertEqual(summary["data_source"], "snowflake")
            self.assertEqual(summary["metrics"]["unique_devices"], 100)
            self.assertEqual(summary["metrics"]["selected_hour_unique_devices"], 96)
            # Confirm strict RFC JSON round-trip passes
            json.dumps(sanitize_json_value({"hourly": hourly, "overlap": overlap, "summary": summary}), allow_nan=False)


if __name__ == "__main__":
    unittest.main()
