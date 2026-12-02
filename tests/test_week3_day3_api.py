"""
Week 3 Day 3 API & Analytics Tests for GeoPulse Retail Mobility Analytics.
Validates the dedicated /api/store-comparison endpoint, query parameter validation,
empty/missing data resilience, read-only Snowflake Decimal/fallback behavior,
and HTTP error responses without modifying any analytics source data.
"""

from decimal import Decimal
import json
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.data_service import _assemble_store_comparison_rows, get_store_comparison_response
from backend.server import GeoPulseRequestHandler, route_api_request


class TestStoreComparisonAPI(unittest.TestCase):
    def test_store_comparison_default_local_fallback_contract(self):
        status, payload = route_api_request("/api/store-comparison", {})
        self.assertEqual(status, 200)
        self.assertIn(payload["data_source"], {"snowflake", "local_fallback"})
        self.assertEqual(payload["count"], 10)
        self.assertEqual(len(payload["stores"]), 10)

        summary = payload["summary"]
        self.assertGreater(summary["total_catchment_pings"], 0)
        self.assertGreater(summary["total_geofence_pings"], 0)
        self.assertGreater(summary["avg_geofence_capture_pct"], 0)

        for store in payload["stores"]:
            self.assertIn("store_id", store)
            self.assertIn("store_name", store)
            self.assertGreaterEqual(
                store["catchment_unique_visitors"],
                store["strict_unique_visitors"],
            )
            self.assertTrue(store["has_reliable_dwell"])
            self.assertGreater(store["avg_dwell_time_sec"], 0)
            self.assertEqual(store["hours_observed"], [9, 10, 11, 12, 13])

    def test_store_comparison_filters_and_sorting(self):
        status, hr_payload = route_api_request("/api/store-comparison", {"hour": ["10"]})
        self.assertEqual(status, 200)
        self.assertEqual(hr_payload["filters"]["hour"], 10)
        self.assertEqual(hr_payload["count"], 10)
        for store in hr_payload["stores"]:
            self.assertEqual(store["hours_observed"], [10])
            self.assertEqual(len(store["hourly_breakdown"]), 1)

        status_cat, cat_payload = route_api_request(
            "/api/store-comparison",
            {"category": ["Electronics"], "sort_by": ["avg_dwell_time_sec"], "order": ["desc"]},
        )
        self.assertEqual(status_cat, 200)
        self.assertGreaterEqual(cat_payload["count"], 1)
        for store in cat_payload["stores"]:
            self.assertEqual(store["category"], "Electronics")

        status_poi, poi_payload = route_api_request(
            "/api/store-comparison",
            {"store_id": ["POI_APPLE_02"]},
        )
        self.assertEqual(status_poi, 200)
        self.assertEqual(poi_payload["count"], 1)
        self.assertEqual(poi_payload["stores"][0]["store_id"], "POI_APPLE_02")

    def test_store_comparison_validation_rejects_bad_parameters(self):
        with self.assertRaises(ValueError):
            route_api_request("/api/store-comparison", {"hour": ["25"]})

        with self.assertRaises(ValueError):
            route_api_request("/api/store-comparison", {"hour": ["-1"]})

        with self.assertRaises(ValueError):
            route_api_request("/api/store-comparison", {"hour": ["abc"]})

        with self.assertRaises(ValueError):
            route_api_request("/api/store-comparison", {"sort_by": ["DROP_TABLE"]})

        with self.assertRaises(ValueError):
            route_api_request("/api/store-comparison", {"order": ["sideways"]})

    def test_empty_dataset_and_missing_dwell_resilience(self):
        # Empty category match returns empty cleanly without raising
        empty_res = get_store_comparison_response(category="NonExistentCategory")
        self.assertEqual(empty_res["count"], 0)
        self.assertEqual(empty_res["stores"], [])
        self.assertIsNone(empty_res["summary"]["peak_strict_store_id"])

        # Missing dwell / zero pings should mark has_reliable_dwell = False
        assembled = _assemble_store_comparison_rows(
            stores=[{
                "poi_id": "POI_TEST_01",
                "poi_name": "Test Flagship",
                "category": "Apparel",
                "latitude": 40.75,
                "longitude": -73.98,
                "radius_meters": 30.0,
            }],
            hourly_rows=[{
                "store_id": "POI_TEST_01",
                "visit_date": "2026-11-12",
                "visit_hour": 10,
                "unique_visitors": 12,
                "geofence_unique_visitors": 4,
                "total_catchment_pings": 0,
                "geofence_pings": 0,
                "avg_dwell_time_sec": None,
                "max_dwell_time_sec": None,
                "avg_distance_to_store_meters": None,
            }],
            period_unique_by_cls={"STRICT_GEOFENCE": {"POI_TEST_01": 4}, "CATCHMENT": {"POI_TEST_01": 12}},
            hour=None,
            category=None,
            store_id=None,
            sort_key="strict_unique_visitors",
            sort_order="desc",
        )
        self.assertEqual(len(assembled), 1)
        self.assertFalse(assembled[0]["has_reliable_dwell"])
        self.assertEqual(assembled[0]["avg_dwell_time_sec"], 0.0)
        self.assertEqual(assembled[0]["geofence_capture_pct"], 0.0)

    def test_snowflake_decimal_path_and_graceful_fallback(self):
        sf_hourly = [
            {
                "store_id": "POI_APPLE_02",
                "store_name": "Apple Store Retail",
                "store_category": "Electronics",
                "visit_date": "2026-11-12",
                "visit_hour": Decimal("10"),
                "unique_visitors": Decimal("100"),
                "total_catchment_pings": Decimal("500"),
                "geofence_unique_visitors": Decimal("31"),
                "geofence_pings": Decimal("60"),
                "avg_distance_to_store_meters": Decimal("180.5"),
                "avg_dwell_time_sec": Decimal("412.25"),
                "max_dwell_time_sec": Decimal("850"),
            }
        ]
        sf_pairs = [
            {
                "store_a_id": "POI_APPLE_02",
                "store_b_id": "POI_MACYS_01",
                "visit_classification": "STRICT_GEOFENCE",
                "store_a_unique_visitors": Decimal("76"),
                "store_b_unique_visitors": Decimal("89"),
            },
            {
                "store_a_id": "POI_APPLE_02",
                "store_b_id": "POI_MACYS_01",
                "visit_classification": "CATCHMENT",
                "store_a_unique_visitors": Decimal("100"),
                "store_b_unique_visitors": Decimal("100"),
            },
        ]
        with mock.patch(
            "backend.data_service.query_snowflake_readonly",
            side_effect=[(sf_hourly, None), (sf_pairs, None)],
        ):
            res = get_store_comparison_response(store_id="POI_APPLE_02")

        self.assertEqual(res["data_source"], "snowflake")
        self.assertEqual(res["count"], 1)
        row = res["stores"][0]
        self.assertEqual(row["strict_unique_visitors"], 76)
        self.assertEqual(row["catchment_unique_visitors"], 100)
        self.assertEqual(row["avg_dwell_time_sec"], 412.25)
        self.assertEqual(row["geofence_capture_pct"], 12.0)

        # Verify automatic fallback when Snowflake errors cleanly
        with mock.patch(
            "backend.data_service.query_snowflake_readonly",
            return_value=(None, "SNOWFLAKE_PASSWORD not configured"),
        ):
            fb = get_store_comparison_response(store_id="POI_APPLE_02")
        self.assertEqual(fb["data_source"], "local_fallback")
        self.assertEqual(fb["count"], 1)
        self.assertIn("SNOWFLAKE_PASSWORD", fb["fallback_reason"])


class TestStoreComparisonHTTPIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), GeoPulseRequestHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_http_store_comparison_200_and_400(self):
        with urlopen(f"http://127.0.0.1:{self.port}/api/store-comparison?sort_by=catchment_unique_visitors") as resp:
            self.assertEqual(resp.status, 200)
            body = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(body["count"], 10)
        self.assertIn("stores", body)

        with self.assertRaises(HTTPError) as ctx:
            urlopen(f"http://127.0.0.1:{self.port}/api/store-comparison?hour=99")
        self.assertEqual(ctx.exception.code, 400)
        ctx.exception.close()


if __name__ == "__main__":
    unittest.main()
