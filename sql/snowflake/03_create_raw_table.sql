-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 03: Raw GPS Telemetry Landing Table
-- Preserves DeviceID, Lat, Long, and Timestamp alongside ingestion metadata.
-- ==============================================================================

USE DATABASE GEOPULSE_DB;
USE SCHEMA RAW;

CREATE TABLE IF NOT EXISTS GEOPULSE_DB.RAW.RAW_GPS_PINGS (
    -- Core Required Telemetry Fields
    DEVICE_ID               VARCHAR(64)         NOT NULL COMMENT 'Pseudonymous mobile device identifier (e.g. DEV_000001)',
    LAT                     NUMBER(10, 6)       NOT NULL COMMENT 'WGS-84 latitude coordinate in decimal degrees (-90.0 to 90.0)',
    LONG                    NUMBER(10, 6)       NOT NULL COMMENT 'WGS-84 longitude coordinate in decimal degrees (-180.0 to 180.0)',
    TIMESTAMP               TIMESTAMP_NTZ       NOT NULL COMMENT 'Recorded observation timestamp in UTC (YYYY-MM-DD HH24:MI:SS)',
    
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

-- Description of table columns
DESCRIBE TABLE GEOPULSE_DB.RAW.RAW_GPS_PINGS;
