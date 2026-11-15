-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 04: Geography Points Creation and Staging Table
-- Database: GEOPULSE_DB | Schema: STAGING
-- Contains: DEVICE_ID, LATITUDE, LONGITUDE, PING_TIMESTAMP, LOCATION (GEOGRAPHY)
-- CRITICAL: Uses correct Longitude-first order: ST_MAKEPOINT(LONGITUDE, LATITUDE).
-- ==============================================================================

USE WAREHOUSE COMPUTE_WH;
USE DATABASE GEOPULSE_DB;
USE SCHEMA STAGING;

-- ------------------------------------------------------------------------------
-- 1. Create Staging Table with Native GEOGRAPHY Type
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS GEOPULSE_DB.STAGING.GPS_PINGS_STAGING (
    DEVICE_ID               VARCHAR(100)        NOT NULL COMMENT 'Pseudonymous mobile device identifier',
    LATITUDE                FLOAT               NOT NULL COMMENT 'Validated WGS-84 latitude coordinate',
    LONGITUDE               FLOAT               NOT NULL COMMENT 'Validated WGS-84 longitude coordinate',
    PING_TIMESTAMP          TIMESTAMP_NTZ       NOT NULL COMMENT 'Validated observation timestamp in UTC',

    -- Snowflake Native Spatial Object (Longitude first, Latitude second)
    LOCATION                GEOGRAPHY           NOT NULL COMMENT 'WGS-84 Point: ST_MAKEPOINT(LONGITUDE, LATITUDE)',

    HORIZONTAL_ACCURACY     FLOAT                        COMMENT 'GPS horizontal accuracy estimate in meters',
    SPEED_MPS               FLOAT                        COMMENT 'Instantaneous speed in meters per second',
    HEADING                 FLOAT                        COMMENT 'Azimuth / travel heading in degrees (0.0 to 359.9)',
    MOVEMENT_STATE          VARCHAR(32)                  COMMENT 'Movement state category: DWELLING, WALKING, TRANSITING',
    NEAREST_POI             VARCHAR(64)                  COMMENT 'Closest retail Point of Interest identifier',
    DWELL_TIME_SEC          INTEGER                      COMMENT 'Cumulative dwell duration in seconds at current location',

    -- Derived Spatial & Temporal Attributes
    OBSERVATION_DATE        DATE                AS (TO_DATE(PING_TIMESTAMP)),
    OBSERVATION_HOUR        INTEGER             AS (DATE_PART('HOUR', PING_TIMESTAMP)),

    -- Ingestion Lineage
    _PROCESSED_AT           TIMESTAMP_NTZ       DEFAULT CURRENT_TIMESTAMP(),
    _SOURCE_FILE            VARCHAR(256),

    CONSTRAINT PK_GPS_PINGS_STAGING PRIMARY KEY (DEVICE_ID, PING_TIMESTAMP)
)
CLUSTER BY (DATE(PING_TIMESTAMP), NEAREST_POI)
COMMENT = 'Cleansed GPS telemetry staging table with native GEOGRAPHY point geometry and temporal clustering';

-- ------------------------------------------------------------------------------
-- 2. Backward Compatibility View for legacy / dbt queries
-- ------------------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS GEOPULSE_DB.STAGING.STG_GPS_PINGS AS
SELECT
    DEVICE_ID,
    LATITUDE AS LAT,
    LONGITUDE AS LONG,
    PING_TIMESTAMP AS TIMESTAMP,
    LOCATION AS LOCATION_GEO,
    HORIZONTAL_ACCURACY,
    SPEED_MPS,
    HEADING,
    MOVEMENT_STATE,
    NEAREST_POI,
    DWELL_TIME_SEC,
    OBSERVATION_DATE,
    OBSERVATION_HOUR,
    _PROCESSED_AT,
    _SOURCE_FILE
FROM GEOPULSE_DB.STAGING.GPS_PINGS_STAGING;

-- ------------------------------------------------------------------------------
-- 3. Create Reference Retail POI Dimension Table with GEOGRAPHY Polygons & Centroids
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS GEOPULSE_DB.ANALYTICS.DIM_RETAIL_POI (
    POI_ID                  VARCHAR(64)         NOT NULL,
    POI_NAME                VARCHAR(128)        NOT NULL,
    CATEGORY                VARCHAR(64)         NOT NULL,
    LATITUDE                FLOAT               NOT NULL,
    LONGITUDE               FLOAT               NOT NULL,
    RADIUS_METERS           FLOAT               NOT NULL,
    FLOOR_LEVELS            INTEGER             DEFAULT 1,
    BASE_DWELL_MIN_MINUTES  FLOAT,
    BASE_DWELL_MAX_MINUTES  FLOAT,
    VISIT_PROBABILITY       FLOAT,

    -- Native Snowflake GEOGRAPHY Points and Geofence Buffer Circles
    STORE_CENTER            GEOGRAPHY           COMMENT 'ST_MAKEPOINT(LONGITUDE, LATITUDE)',
    STORE_BOUNDARY          GEOGRAPHY           COMMENT 'ST_BUFFER(STORE_CENTER, RADIUS_METERS)',

    CONSTRAINT PK_DIM_RETAIL_POI PRIMARY KEY (POI_ID)
)
COMMENT = 'Dimension table representing retail stores, anchor establishments, and geofence polygons';
