"""
Week 3 Day 4 Snowflake Live-Data Integration & Date/Filter Verification Tests.
Verifies read-only SQL parameterization for date/hour/store filters, retrieval timestamp
provenance, credential safety, and Snowflake-vs-local parity without triggering paid
warehouse execution when credentials are absent.
"""

from decimal import Decimal
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.snowflake_client import get_snowflake_status, is_read_only_sql, redact_sensitive_text
from backend.server import route_api_request


class TestWeek3Day4SnowflakeAndDateFilters(unittest.TestCase):
    def test_health_and_summary_expose_non_secret_snowflake_provenance(self):
        status, health = route_api_request("/api/health", {})
        self.assertEqual(status, 200)
        sf = health["snowflake"]
        self.assertIn("connector_installed", sf)
        self.assertIn("password_configured", sf)
        self.assertIn("account_configured", sf)
        self.assertIn("retrieval_timestamp_utc", sf)
        self.assertNotIn("password", json.dumps(sf).lower().replace("password_configured", ""))

        s_code, summary = route_api_request("/api/summary", {})
        self.assertEqual(s_code, 200)
        self.assertIn("retrieved_at_utc", summary)

    def test_date_parameter_validation_and_filtering_on_local_fallback(self):
        with self.assertRaises(ValueError):
            route_api_request("/api/hourly-visitors", {"date": ["2026-99-99"]})

        with self.assertRaises(ValueError):
            route_api_request("/api/store-comparison", {"date": ["2026-11-12; DROP TABLE"]})

        # Valid date matching sample data
        code, hr_ok = route_api_request("/api/hourly-visitors", {"date": ["2026-11-12"], "hour": ["10"]})
        self.assertEqual(code, 200)
        self.assertEqual(hr_ok["count"], 10)
        for rec in hr_ok["records"]:
            self.assertEqual(rec["visit_date"], "2026-11-12")
            self.assertEqual(rec["visit_hour"], 10)

        # Valid non-existent date returns 0 records cleanly
        code_empty, cmp_empty = route_api_request("/api/store-comparison", {"date": ["2026-11-25"]})
        self.assertEqual(code_empty, 200)
        self.assertEqual(cmp_empty["count"], 0)
        self.assertEqual(cmp_empty["filters"]["date"], "2026-11-25")

    def test_snowflake_live_date_parameterized_queries_remain_read_only(self):
        captured_sql = []

        def fake_sf_query(sql, params=None):
            self.assertTrue(is_read_only_sql(sql))
            captured_sql.append((sql, params))
            if "MART_HOURLY_STORE_VISITORS" in sql and "DISTINCT" not in sql:
                return ([
                    {
                        "store_hourly_sk": "sk_sf_1",
                        "store_id": "POI_APPLE_02",
                        "store_name": "Apple Store Retail",
                        "store_category": "Electronics",
                        "visit_date": "2026-11-12",
                        "visit_hour": Decimal("10"),
                        "unique_visitors": Decimal("100"),
                        "total_catchment_pings": Decimal("1500"),
                        "geofence_unique_visitors": Decimal("31"),
                        "geofence_pings": Decimal("255"),
                        "avg_distance_to_store_meters": Decimal("195.4"),
                        "min_distance_to_store_meters": Decimal("4.1"),
                        "avg_dwell_time_sec": Decimal("602.0"),
                        "max_dwell_time_sec": Decimal("900"),
                    }
                ], None)
            if "FCT_HOURLY_STORE_OVERLAP" in sql:
                return ([
                    {
                        "hourly_overlap_sk": "ov_1",
                        "store_a_id": "POI_APPLE_02",
                        "store_a_name": "Apple Store Retail",
                        "store_b_id": "POI_MACYS_01",
                        "store_b_name": "Macy's Herald Square Flagship",
                        "visit_date": "2026-11-12",
                        "visit_hour": Decimal("10"),
                        "visit_classification": "STRICT_GEOFENCE",
                        "store_a_hourly_visitors": Decimal("31"),
                        "store_b_hourly_visitors": Decimal("49"),
                        "hourly_shared_devices": Decimal("19"),
                        "store_a_hourly_overlap_pct": Decimal("61.29"),
                        "store_b_hourly_overlap_pct": Decimal("38.78"),
                    }
                ], None)
            if "STG_CATCHMENT_MATCHES" in sql and "COUNT(DISTINCT" in sql:
                return ([{"unique_devices": Decimal("100"), "total_gps_observations": Decimal("81286"), "strict_geofence_observations": Decimal("4350"), "catchment_devs": Decimal("100"), "strict_devs": Decimal("31")}], None)
            if "DISTINCT TO_VARCHAR" in sql:
                return ([{"visit_date": "2026-11-12", "visit_hour": Decimal("10")}], None)
            if "FCT_STORE_CANNIBALIZATION" in sql:
                return ([{"network_multi_store_devices": Decimal("100"), "network_multi_store_pct": Decimal("100.0"), "network_avg_stores_per_device": Decimal("7.52")}], None)
            return ([], None)

        with mock.patch("backend.data_service.query_snowflake_readonly", side_effect=fake_sf_query):
            c_hr, res_hr = route_api_request("/api/hourly-visitors", {"date": ["2026-11-12"], "hour": ["10"]})
            c_sum, res_sum = route_api_request("/api/summary", {"date": ["2026-11-12"], "hour": ["10"], "classification": ["STRICT_GEOFENCE"]})

        self.assertEqual(c_hr, 200)
        self.assertEqual(res_hr["data_source"], "snowflake")
        self.assertIn("retrieved_at_utc", res_hr)
        self.assertEqual(res_hr["records"][0]["geofence_unique_visitors"], 31)

        self.assertEqual(c_sum, 200)
        self.assertEqual(res_sum["data_source"], "snowflake")
        self.assertEqual(res_sum["selected_date"], "2026-11-12")
        self.assertIn("TO_DATE(%s, 'YYYY-MM-DD')", captured_sql[0][0])
        self.assertIn("2026-11-12", captured_sql[0][1])

    def test_redaction_helper_strips_credentials(self):
        msg = "Connection failed: password=SuperSecret123! token=abc999"
        redacted = redact_sensitive_text(msg)
        self.assertNotIn("SuperSecret123!", redacted)
        self.assertNotIn("abc999", redacted)
        self.assertIn("***REDACTED***", redacted)


if __name__ == "__main__":
    unittest.main()
