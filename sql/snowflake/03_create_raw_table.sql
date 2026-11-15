-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 03: Raw GPS Telemetry Landing Table
-- Database: GEOPULSE_DB | Schema: RAW
-- Contains: DEVICE_ID, LATITUDE, LONGITUDE, PING_TIMESTAMP, LOCATION (GEOGRAPHY)
-- ==============================================================================

USE WAREHOUSE COMPUTE_WH;
USE DATABASE GEOPULSE_DB;
USE SCHEMA RAW;

-- 1. Create Raw GPS Landing Table
CREATE TABLE IF NOT EXISTS GEOPULSE_DB.RAW.GPS_PINGS_RAW (
    -- Core Required Telemetry Fields
    DEVICE_ID               VARCHAR(100)        NOT NULL COMMENT 'Pseudonymous mobile device identifier',
    LATITUDE                FLOAT               NOT NULL COMMENT 'WGS-84 latitude coordinate in decimal degrees (-90.0 to 90.0)',
    LONGITUDE               FLOAT               NOT NULL COMMENT 'WGS-84 longitude coordinate in decimal degrees (-180.0 to 180.0)',
    PING_TIMESTAMP          TIMESTAMP_NTZ       NOT NULL COMMENT 'Recorded observation timestamp in UTC (YYYY-MM-DD HH24:MI:SS)',
    LOCATION                GEOGRAPHY                    COMMENT 'WGS-84 Geography Point: ST_MAKEPOINT(LONGITUDE, LATITUDE)',

    -- Telemetry Metrics & Device State
    HORIZONTAL_ACCURACY     FLOAT                        COMMENT 'GPS horizontal accuracy estimate in meters',
    SPEED_MPS               FLOAT                        COMMENT 'Observed instantaneous speed in meters per second',
    HEADING                 FLOAT                        COMMENT 'Azimuth / travel direction in degrees (0.0 to 359.9)',
    MOVEMENT_STATE          VARCHAR(32)                  COMMENT 'Movement state category: DWELLING, WALKING, TRANSITING',
    NEAREST_POI             VARCHAR(64)                  COMMENT 'Closest retail Point of Interest identifier',
    DWELL_TIME_SEC          INTEGER                      COMMENT 'Cumulative dwell duration in seconds at current location',

    -- Ingestion Audit & Lineage Metadata
    _INGESTED_AT            TIMESTAMP_NTZ       DEFAULT CURRENT_TIMESTAMP() COMMENT 'Snowflake UTC timestamp when record was loaded',
    _SOURCE_FILE            VARCHAR(256)                 COMMENT 'Staged file name from which record was ingested',
    _ROW_NUMBER             INTEGER                      COMMENT 'File row number for lineage tracking'
)
COMMENT = 'Raw landing table for mobile device GPS pings loaded from Snowflake internal stages';

-- 2. Backward Compatibility View for dbt / legacy queries
CREATE VIEW IF NOT EXISTS GEOPULSE_DB.RAW.RAW_GPS_PINGS AS
SELECT
    DEVICE_ID,
    LATITUDE AS LAT,
    LONGITUDE AS LONG,
    PING_TIMESTAMP AS TIMESTAMP,
    LOCATION,
    HORIZONTAL_ACCURACY,
    SPEED_MPS,
    HEADING,
    MOVEMENT_STATE,
    NEAREST_POI,
    DWELL_TIME_SEC,
    _INGESTED_AT,
    _SOURCE_FILE,
    _ROW_NUMBER
FROM GEOPULSE_DB.RAW.GPS_PINGS_RAW;

-- Verification
DESCRIBE TABLE GEOPULSE_DB.RAW.GPS_PINGS_RAW;
