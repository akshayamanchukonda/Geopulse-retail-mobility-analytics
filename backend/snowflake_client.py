"""
Read-only Snowflake connector helper for the GeoPulse API.
Reuses config/settings.py configuration and never exposes secrets.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
import math
import os
import re
import sys
import traceback
from typing import Any, Dict, List, Optional, Tuple

from config.settings import SNOWFLAKE_CONFIG

try:
    import snowflake.connector
except ImportError:  # pragma: no cover
    snowflake = None


_WRITE_FORBIDDEN_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|MERGE|COPY|PUT|GRANT|REVOKE)\b",
    re.IGNORECASE,
)

_SENSITIVE_PATTERNS = [
    re.compile(r"(password\s*[:=]\s*)[^\s,;'\"]+", re.IGNORECASE),
    re.compile(r"(token\s*[:=]\s*)[^\s,;'\"]+", re.IGNORECASE),
    re.compile(r"(private_key\s*[:=]\s*)[^\s,;'\"]+", re.IGNORECASE),
]


def redact_sensitive_text(text: str) -> str:
    """Remove any accidental secret values or credentials from error/log text."""
    if not text:
        return ""
    cleaned = str(text)
    for env_key in ("SNOWFLAKE_PASSWORD", "SNOWFLAKE_PRIVATE_KEY", "MAPBOX_API_KEY"):
        secret_val = os.getenv(env_key)
        if secret_val:
            cleaned = cleaned.replace(secret_val, "***REDACTED***")
    for pattern in _SENSITIVE_PATTERNS:
        cleaned = pattern.sub(r"\1***REDACTED***", cleaned)
    return cleaned


def normalize_db_value(value: Any) -> Any:
    """Convert Snowflake connector Python types (Decimal, date, datetime, NaN) into JSON-safe primitives."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, Decimal):
        if value.is_nan() or value.is_infinite():
            return None
        # Preserve integer semantics for whole-number DECIMAL(p, 0) columns
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def is_read_only_sql(sql: str) -> bool:
    """Validate that a SQL query is strictly a read-only SELECT or WITH query."""
    stripped = (sql or "").strip()
    if not stripped:
        return False
    upper = stripped.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        return False
    if _WRITE_FORBIDDEN_RE.search(stripped):
        return False
    return True


def _resolve_snowflake_connection_settings() -> Dict[str, Any]:
    """Resolve Snowflake connection settings using env vars, then project defaults."""
    return {
        "account": os.getenv("SNOWFLAKE_ACCOUNT") or SNOWFLAKE_CONFIG.get("account") or "MTQYIST-WL54051",
        "user": os.getenv("SNOWFLAKE_USER") or SNOWFLAKE_CONFIG.get("user") or "Akshaya131207",
        "warehouse": os.getenv("SNOWFLAKE_WAREHOUSE") or "COMPUTE_WH",
        "database": os.getenv("SNOWFLAKE_DATABASE") or SNOWFLAKE_CONFIG.get("database") or "GEOPULSE_DB",
        "schema_analytics": SNOWFLAKE_CONFIG.get("schema_analytics") or "ANALYTICS",
        "role": os.getenv("SNOWFLAKE_ROLE") or None,
        "authenticator": os.getenv("SNOWFLAKE_AUTHENTICATOR", "snowflake"),
    }


def get_snowflake_status() -> Dict[str, Any]:
    """Return non-secret diagnostics describing Snowflake credential availability."""
    password_present = bool(os.getenv("SNOWFLAKE_PASSWORD"))
    connector_installed = snowflake is not None
    cfg = _resolve_snowflake_connection_settings()
    return {
        "connector_installed": connector_installed,
        "password_configured": password_present,
        "account_configured": bool(cfg["account"]),
        "database": cfg["database"],
        "warehouse": cfg["warehouse"],
        "schema_analytics": cfg["schema_analytics"],
        "retrieval_timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }


def query_snowflake_readonly(
    sql: str, params: Optional[Tuple[Any, ...]] = None
) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    """
    Execute a read-only SQL query against Snowflake if configured.
    Returns (rows, error_message). Normalizes Decimal/date values and never logs or returns secrets.
    """
    if not is_read_only_sql(sql):
        return None, "Rejected non-read-only SQL query."

    if snowflake is None:
        return None, "snowflake-connector-python is not installed."

    password = os.getenv("SNOWFLAKE_PASSWORD")
    if not password:
        return None, "SNOWFLAKE_PASSWORD environment variable is not configured; using local fallback data."

    cfg = _resolve_snowflake_connection_settings()
    # Preserve established GeoPulse Snowflake defaults when env vars match project placeholder defaults
    account = os.getenv("SNOWFLAKE_ACCOUNT") or "MTQYIST-WL54051"
    user = os.getenv("SNOWFLAKE_USER") or "Akshaya131207"
    warehouse = cfg["warehouse"]
    database = cfg["database"]
    role = cfg["role"]

    conn = None
    cur = None
    try:
        conn_kwargs: Dict[str, Any] = {
            "account": account,
            "user": user,
            "password": password,
            "warehouse": warehouse,
            "database": database,
            "authenticator": cfg["authenticator"],
            "client_session_keep_alive": False,
            "login_timeout": 20,
            "network_timeout": 25,
        }
        if role:
            conn_kwargs["role"] = role

        conn = snowflake.connector.connect(**conn_kwargs)
        cur = conn.cursor()
        if params:
            cur.execute(sql, params)
        else:
            cur.execute(sql)
        cols = [desc[0].lower() for desc in cur.description]
        rows = [
            {col: normalize_db_value(val) for col, val in zip(cols, row)}
            for row in cur.fetchall()
        ]
        return rows, None
    except Exception as exc:
        safe_err = redact_sensitive_text(f"{type(exc).__name__}: {exc}")
        print(f"[GeoPulse Snowflake Warning] Query fell back to local data ({safe_err})", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return None, f"Snowflake query unavailable ({type(exc).__name__}); using local fallback data."
    finally:
        if cur is not None:
            try:
                cur.close()
            except Exception:
                pass
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
