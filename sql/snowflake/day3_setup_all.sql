-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Day 3 Snowflake Infrastructure Setup (Consolidated DDL)
-- Warehouse: COMPUTE_WH | Database: GEOPULSE_DB
-- All statements are safe, idempotent, and use IF NOT EXISTS.
-- NO data loading is performed in this script.
-- ==============================================================================

-- ------------------------------------------------------------------------------
-- 0. Set Active Session Context
-- ------------------------------------------------------------------------------
USE WAREHOUSE COMPUTE_WH;

-- ------------------------------------------------------------------------------
-- 1. Create GeoPulse Database (Script 01)
-- ------------------------------------------------------------------------------
CREATE DATABASE IF NOT EXISTS GEOPULSE_DB
    COMMENT = 'GeoPulse Retail Mobility Analytics Database - Week 1 Ingestion and Spatial Transformations'
    DATA_RETENTION_TIME_IN_DAYS = 1;

USE DATABASE GEOPULSE_DB;

-- ------------------------------------------------------------------------------
-- 2. Create Multi-tier Architecture Schemas (Script 02)
-- ------------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.RAW
    COMMENT = 'Raw landing zone for external GPS telemetry pings directly loaded from stage';

CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.STAGING
    COMMENT = 'Cleansed staging layer containing GEOGRAPHY points, validated coordinates, and deduplicated records';

CREATE SCHEMA IF NOT EXISTS GEOPULSE_DB.ANALYTICS
    COMMENT = 'Curated dimensional and analytical models for retail mobility reporting and Kepler.gl visualization';

-- ------------------------------------------------------------------------------
-- 3. Create File Formats (Script 05)
-- ------------------------------------------------------------------------------
CREATE FILE FORMAT IF NOT EXISTS GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE
    TYPE = 'CSV'
    FIELD_DELIMITER = ','
    RECORD_DELIMITER = '\n'
    SKIP_HEADER = 1
    FIELD_OPTIONALLY_ENCLOSED_BY = '"'
    TRIM_SPACE = TRUE
    ERROR_ON_COLUMN_COUNT_MISMATCH = FALSE
    NULL_IF = ('', 'NULL', 'null', 'None')
    DATE_FORMAT = 'AUTO'
    TIMESTAMP_FORMAT = 'AUTO'
    COMMENT = 'CSV file format for ingesting synthetic mobile GPS telemetry pings';

CREATE FILE FORMAT IF NOT EXISTS GEOPULSE_DB.RAW.PARQUET_FORMAT_GEOPULSE
    TYPE = 'PARQUET'
    COMPRESSION = 'SNAPPY'
    COMMENT = 'Parquet file format for processed columnar telemetry ingestion';

-- ------------------------------------------------------------------------------
-- 4. Create Internal Stage (Script 06)
-- ------------------------------------------------------------------------------
CREATE STAGE IF NOT EXISTS GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE
    DIRECTORY = (ENABLE = TRUE)
    FILE_FORMAT = GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE
    COMMENT = 'Snowflake internal stage for loading raw mobile GPS ping CSV/Parquet telemetry files';

-- ------------------------------------------------------------------------------
-- 5. Create Raw GPS Telemetry Table (Script 03)
-- Contains: DEVICE_ID, LATITUDE, LONGITUDE, PING_TIMESTAMP, LOCATION (GEOGRAPHY)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS GEOPULSE_DB.RAW.GPS_PINGS_RAW (
    DEVICE_ID               VARCHAR(100)        NOT NULL COMMENT 'Pseudonymous mobile device identifier',
    LATITUDE                FLOAT               NOT NULL COMMENT 'WGS-84 latitude coordinate in decimal degrees (-90.0 to 90.0)',
    LONGITUDE               FLOAT               NOT NULL COMMENT 'WGS-84 longitude coordinate in decimal degrees (-180.0 to 180.0)',
    PING_TIMESTAMP          TIMESTAMP_NTZ       NOT NULL COMMENT 'Recorded observation timestamp in UTC (YYYY-MM-DD HH24:MI:SS)',
    LOCATION                GEOGRAPHY                    COMMENT 'WGS-84 Geography Point: ST_MAKEPOINT(LONGITUDE, LATITUDE)',
    HORIZONTAL_ACCURACY     FLOAT                        COMMENT 'GPS horizontal accuracy estimate in meters',
    SPEED_MPS               FLOAT                        COMMENT 'Observed instantaneous speed in meters per second',
    HEADING                 FLOAT                        COMMENT 'Azimuth / travel direction in degrees (0.0 to 359.9)',
    MOVEMENT_STATE          VARCHAR(32)                  COMMENT 'Movement state category: DWELLING, WALKING, TRANSITING',
    NEAREST_POI             VARCHAR(64)                  COMMENT 'Closest retail Point of Interest identifier',
    DWELL_TIME_SEC          INTEGER                      COMMENT 'Cumulative dwell duration in seconds at current location',
    _INGESTED_AT            TIMESTAMP_NTZ       DEFAULT CURRENT_TIMESTAMP() COMMENT 'Snowflake UTC timestamp when record was loaded',
    _SOURCE_FILE            VARCHAR(256)                 COMMENT 'Staged file name from which record was ingested',
    _ROW_NUMBER             INTEGER                      COMMENT 'File row number for lineage tracking'
)
COMMENT = 'Raw landing table for mobile device GPS pings loaded from Snowflake internal stages';

-- Backward Compatibility View for legacy / dbt queries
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

-- ------------------------------------------------------------------------------
-- 6. Create Staging Table with Native GEOGRAPHY Type (Script 04)
-- Contains: DEVICE_ID, LATITUDE, LONGITUDE, PING_TIMESTAMP, LOCATION (GEOGRAPHY)
-- CRITICAL: Uses Longitude-first order ST_MAKEPOINT(LONGITUDE, LATITUDE)
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS GEOPULSE_DB.STAGING.GPS_PINGS_STAGING (
    DEVICE_ID               VARCHAR(100)        NOT NULL COMMENT 'Pseudonymous mobile device identifier',
    LATITUDE                FLOAT               NOT NULL COMMENT 'Validated WGS-84 latitude coordinate',
    LONGITUDE               FLOAT               NOT NULL COMMENT 'Validated WGS-84 longitude coordinate',
    PING_TIMESTAMP          TIMESTAMP_NTZ       NOT NULL COMMENT 'Validated observation timestamp in UTC',
    LOCATION                GEOGRAPHY           NOT NULL COMMENT 'Validated WGS-84 Geography Point: ST_MAKEPOINT(LONGITUDE, LATITUDE)',
    HORIZONTAL_ACCURACY     FLOAT                        COMMENT 'GPS horizontal accuracy estimate in meters',
    SPEED_MPS               FLOAT                        COMMENT 'Instantaneous speed in meters per second',
    HEADING                 FLOAT                        COMMENT 'Azimuth / travel heading in degrees (0.0 to 359.9)',
    MOVEMENT_STATE          VARCHAR(32)                  COMMENT 'Movement state category: DWELLING, WALKING, TRANSITING',
    NEAREST_POI             VARCHAR(64)                  COMMENT 'Closest retail Point of Interest identifier',
    DWELL_TIME_SEC          INTEGER                      COMMENT 'Cumulative dwell duration in seconds at current location',
    OBSERVATION_DATE        DATE                AS (TO_DATE(PING_TIMESTAMP)),
    OBSERVATION_HOUR        INTEGER             AS (DATE_PART('HOUR', PING_TIMESTAMP)),
    _PROCESSED_AT           TIMESTAMP_NTZ       DEFAULT CURRENT_TIMESTAMP(),
    _SOURCE_FILE            VARCHAR(256),
    CONSTRAINT PK_GPS_PINGS_STAGING PRIMARY KEY (DEVICE_ID, PING_TIMESTAMP)
)
CLUSTER BY (DATE(PING_TIMESTAMP), NEAREST_POI)
COMMENT = 'Cleansed GPS telemetry staging table with native GEOGRAPHY point geometry and temporal clustering';

-- Backward Compatibility View for legacy / dbt queries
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
-- 7. Create Retail POI Dimension Table (Script 04, Section 2)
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
    STORE_CENTER            GEOGRAPHY           COMMENT 'ST_MAKEPOINT(LONGITUDE, LATITUDE)',
    STORE_BOUNDARY          GEOGRAPHY           COMMENT 'ST_BUFFER(STORE_CENTER, RADIUS_METERS)',
    CONSTRAINT PK_DIM_RETAIL_POI PRIMARY KEY (POI_ID)
)
COMMENT = 'Dimension table representing retail stores, anchor establishments, and geofence polygons';

-- ------------------------------------------------------------------------------
-- 8. Post-Execution Verification Queries
-- ------------------------------------------------------------------------------
SHOW DATABASES LIKE 'GEOPULSE_DB';
SHOW SCHEMAS IN DATABASE GEOPULSE_DB;
SHOW TABLES IN SCHEMA GEOPULSE_DB.RAW;
SHOW TABLES IN SCHEMA GEOPULSE_DB.STAGING;
SHOW STAGES IN SCHEMA GEOPULSE_DB.RAW;
SHOW FILE FORMATS IN SCHEMA GEOPULSE_DB.RAW;
