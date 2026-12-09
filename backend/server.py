"""
Lightweight local HTTP JSON API server for GeoPulse React + Kepler.gl dashboard.
Uses Python standard library ThreadingHTTPServer so no extra dependencies are needed.
"""

from datetime import date, datetime
from decimal import Decimal
import json
import math
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from backend.data_service import (
    get_catchments_response,
    get_gps_movements_response,
    get_h3_aggregation_response,
    get_hourly_visitors_response,
    get_store_comparison_response,
    get_store_overlap_response,
    get_stores_response,
    get_summary_response,
)
from src.processing.h3_aggregator import DEFAULT_H3_RESOLUTION
from backend.snowflake_client import get_snowflake_status, redact_sensitive_text


def sanitize_json_value(value: Any) -> Any:
    """Recursively convert Decimal, date/datetime, and non-finite floats into strict JSON-safe primitives."""
    if value is None or isinstance(value, (bool, str, int)):
        return value
    if isinstance(value, Decimal):
        if value.is_nan() or value.is_infinite():
            return None
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize_json_value(v) for v in value]
    return str(value)


def _parse_int_param(query: Dict[str, list], name: str) -> Optional[int]:
    vals = query.get(name)
    if not vals or vals[0] == "":
        return None
    try:
        return int(vals[0])
    except ValueError:
        raise ValueError(f"Invalid integer parameter: {name}")


def _parse_str_param(query: Dict[str, list], name: str) -> Optional[str]:
    vals = query.get(name)
    if not vals or vals[0] == "":
        return None
    return vals[0].strip()


def _parse_date_param(query: Dict[str, list], name: str) -> Optional[str]:
    vals = query.get(name)
    if not vals or vals[0] == "":
        return None
    raw = vals[0].strip()
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError(f"Invalid date parameter '{name}': expected YYYY-MM-DD")


def route_api_request(path: str, query: Dict[str, list]) -> tuple[int, Dict[str, Any]]:
    """Pure router function so tests can verify endpoints cleanly without sockets."""
    if path == "/api/health":
        return 200, {
            "status": "ok",
            "service": "geopulse-analytics-api",
            "snowflake": get_snowflake_status(),
        }
    if path == "/api/stores":
        return 200, get_stores_response()
    if path == "/api/catchments":
        return 200, get_catchments_response()
    if path == "/api/gps-movements":
        hour = _parse_int_param(query, "hour")
        poi_id = _parse_str_param(query, "poi_id")
        limit = _parse_int_param(query, "limit") or 2000
        visit_date = _parse_date_param(query, "date")
        return 200, get_gps_movements_response(
            hour=hour,
            poi_id=poi_id,
            limit=limit,
            visit_date=visit_date,
        )
    if path == "/api/hourly-visitors":
        hour = _parse_int_param(query, "hour")
        store_id = _parse_str_param(query, "store_id")
        visit_date = _parse_date_param(query, "date")
        return 200, get_hourly_visitors_response(
            hour=hour,
            store_id=store_id,
            visit_date=visit_date,
        )
    if path == "/api/store-overlap":
        classification = _parse_str_param(query, "classification") or "STRICT_GEOFENCE"
        hour = _parse_int_param(query, "hour")
        visit_date = _parse_date_param(query, "date")
        return 200, get_store_overlap_response(
            classification=classification,
            hour=hour,
            visit_date=visit_date,
        )
    if path == "/api/store-comparison":
        hour = _parse_int_param(query, "hour")
        category = _parse_str_param(query, "category")
        store_id = _parse_str_param(query, "store_id")
        sort_by = _parse_str_param(query, "sort_by") or "strict_unique_visitors"
        order = _parse_str_param(query, "order")
        visit_date = _parse_date_param(query, "date")
        return 200, get_store_comparison_response(
            hour=hour,
            category=category,
            store_id=store_id,
            sort_by=sort_by,
            order=order,
            visit_date=visit_date,
        )
    if path == "/api/h3-aggregation":
        res_param = _parse_int_param(query, "resolution")
        resolution = DEFAULT_H3_RESOLUTION if res_param is None else res_param
        hour = _parse_int_param(query, "hour")
        visit_date = _parse_date_param(query, "date")
        classification = _parse_str_param(query, "classification") or "STRICT_GEOFENCE"
        poi_id = _parse_str_param(query, "poi_id")
        include_boundary_raw = (_parse_str_param(query, "include_boundary") or "false").lower()
        include_boundary = include_boundary_raw in {"1", "true", "yes"}
        return 200, get_h3_aggregation_response(
            resolution=resolution,
            hour=hour,
            visit_date=visit_date,
            classification=classification,
            poi_id=poi_id,
            include_boundary=include_boundary,
        )
    if path == "/api/summary":
        classification = _parse_str_param(query, "classification") or "STRICT_GEOFENCE"
        hour = _parse_int_param(query, "hour")
        visit_date = _parse_date_param(query, "date")
        return 200, get_summary_response(
            classification=classification,
            hour=hour,
            visit_date=visit_date,
        )

    return 404, {"error": f"Unknown endpoint: {path}"}


class GeoPulseRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler serving JSON endpoints with CORS headers."""

    def _send_json(self, status_code: int, payload: Dict[str, Any]) -> None:
        safe_payload = sanitize_json_value(payload)
        body = json.dumps(safe_payload, allow_nan=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            # Browser/client closed connection mid-response; keep server running cleanly
            pass

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._send_json(200, {"status": "ok"})

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        try:
            status_code, payload = route_api_request(parsed.path, query)
            self._send_json(status_code, payload)
        except ValueError as exc:
            self._send_json(400, {"error": redact_sensitive_text(str(exc))})
        except Exception as exc:
            safe_msg = redact_sensitive_text(f"{type(exc).__name__}: {exc}")
            print(f"[GeoPulse API Error] GET {parsed.path}: {safe_msg}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            self._send_json(
                500,
                {
                    "error": f"Internal API error on {parsed.path}: {safe_msg}",
                    "endpoint": parsed.path,
                },
            )

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Keep console output concise
        return


def main() -> None:
    host = os.getenv("GEOPULSE_API_HOST", "127.0.0.1")
    port = int(os.getenv("GEOPULSE_API_PORT", "8000"))
    server = ThreadingHTTPServer((host, port), GeoPulseRequestHandler)
    print(f"GeoPulse API listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
