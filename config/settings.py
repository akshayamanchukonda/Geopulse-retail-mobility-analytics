"""
GeoPulse Project Configuration and Settings
Centralized configuration management for paths, geospatial parameters,
Snowflake credentials, and synthetic data generation settings.
"""

import os
from pathlib import Path
from typing import Dict, Any

# Base Project Directories
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = BASE_DIR / "config"
DATA_DIR = BASE_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
SAMPLE_DATA_DIR = DATA_DIR / "sample"
REFERENCE_DATA_DIR = DATA_DIR / "reference"
SQL_DIR = BASE_DIR / "sql"
DBT_DIR = BASE_DIR / "dbt_geopulse"
VISUALIZATIONS_DIR = BASE_DIR / "visualizations"
REPORTS_DIR = BASE_DIR / "reports"
DOCS_DIR = BASE_DIR / "docs"

# Ensure runtime directories exist
for p in [RAW_DATA_DIR, PROCESSED_DATA_DIR, SAMPLE_DATA_DIR, REFERENCE_DATA_DIR, VISUALIZATIONS_DIR, REPORTS_DIR]:
    p.mkdir(parents=True, exist_ok=True)


def load_env_file(filepath: Path) -> None:
    """Lightweight .env file parser with zero external dependencies."""
    if not filepath.exists():
        return
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip("'\"")
                if k not in os.environ:
                    os.environ[k] = v
    except Exception:
        pass


# Load .env if present
load_env_file(BASE_DIR / ".env")

# ------------------------------------------------------------------------------
# Geospatial Simulation Settings (Herald Square Retail Corridor, NYC)
# ------------------------------------------------------------------------------
STUDY_AREA_NAME = os.getenv("STUDY_ZONE_NAME", "Herald_Square_Retail_Corridor")
STUDY_AREA_CENTER_LAT = float(os.getenv("STUDY_ZONE_CENTER_LAT", "40.750504"))
STUDY_AREA_CENTER_LON = float(os.getenv("STUDY_ZONE_CENTER_LON", "-73.988045"))
STUDY_AREA_RADIUS_METERS = float(os.getenv("STUDY_ZONE_RADIUS_METERS", "650.0"))

# Bounding Box for the Retail Study District
GEO_BBOX = {
    "min_lat": float(os.getenv("STUDY_ZONE_MIN_LAT", "40.742000")),
    "max_lat": float(os.getenv("STUDY_ZONE_MAX_LAT", "40.759000")),
    "min_lon": float(os.getenv("STUDY_ZONE_MIN_LON", "-73.999000")),
    "max_lon": float(os.getenv("STUDY_ZONE_MAX_LON", "-73.977000")),
}

# ------------------------------------------------------------------------------
# Synthetic GPS Generator Defaults
# ------------------------------------------------------------------------------
DEFAULT_RANDOM_SEED = int(os.getenv("GENERATOR_RANDOM_SEED", "42"))
DEFAULT_DEVICE_COUNT = int(os.getenv("GENERATOR_DEFAULT_DEVICE_COUNT", "50"))
DEFAULT_DURATION_HOURS = float(os.getenv("GENERATOR_DEFAULT_DURATION_HOURS", "4.0"))
DEFAULT_PING_INTERVAL_SEC = int(os.getenv("GENERATOR_DEFAULT_PING_INTERVAL_SECONDS", "30"))

# Generation Scale Presets
SCALE_PRESETS: Dict[str, Dict[str, Any]] = {
    "sample": {
        "num_devices": 15,
        "duration_hours": 1.0,
        "ping_interval_sec": 30,
        "expected_records": 1800,
    },
    "standard": {
        "num_devices": 100,
        "duration_hours": 4.0,
        "ping_interval_sec": 30,
        "expected_records": 48000,
    },
    "large": {
        "num_devices": 500,
        "duration_hours": 12.0,
        "ping_interval_sec": 20,
        "expected_records": 1080000,
    },
}

# ------------------------------------------------------------------------------
# Snowflake Data Cloud Settings
# ------------------------------------------------------------------------------
SNOWFLAKE_CONFIG = {
    "account": os.getenv("SNOWFLAKE_ACCOUNT", "xy12345.us-east-1"),
    "user": os.getenv("SNOWFLAKE_USER", "geopulse_engineer"),
    "password": os.getenv("SNOWFLAKE_PASSWORD", ""),
    "role": os.getenv("SNOWFLAKE_ROLE", "GEOPULSE_ADMIN_ROLE"),
    "warehouse": os.getenv("SNOWFLAKE_WAREHOUSE", "GEOPULSE_WH"),
    "database": os.getenv("SNOWFLAKE_DATABASE", "GEOPULSE_DB"),
    "schema_raw": os.getenv("SNOWFLAKE_SCHEMA_RAW", "RAW"),
    "schema_staging": os.getenv("SNOWFLAKE_SCHEMA_STAGING", "STAGING"),
    "schema_analytics": os.getenv("SNOWFLAKE_SCHEMA_ANALYTICS", "ANALYTICS"),
    "stage_name": os.getenv("SNOWFLAKE_STAGE_NAME", "@GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE"),
    "authenticator": os.getenv("SNOWFLAKE_AUTHENTICATOR", "snowflake"),
}
