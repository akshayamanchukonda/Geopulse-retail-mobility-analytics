-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 2, Day 3: Snowflake Spatial Data Engineering & Hourly Analytics
-- Script 10: Catchment Matches Bulk Ingestion Pipeline
-- Database: GEOPULSE_DB | Schema: RAW
-- Target Table: GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW
-- ==============================================================================

USE WAREHOUSE COMPUTE_WH;
USE DATABASE GEOPULSE_DB;
USE SCHEMA RAW;

-- ------------------------------------------------------------------------------
-- Step 1: Stage Upload (Run via SnowSQL CLI or Python Snowflake Connector)
-- ------------------------------------------------------------------------------
-- PUT file://data/processed/gps_catchment_matches.csv @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE AUTO_COMPRESS=TRUE OVERWRITE=TRUE;

-- ------------------------------------------------------------------------------
-- Step 2: Pre-Load Validation (Dry Run via Temporary Table)
-- Validates staged file schema, types, and delimiter formatting without loading.
-- Resolves Snowflake error 002302 (transformation queries do not support VALIDATION_MODE).
-- ------------------------------------------------------------------------------
CREATE TEMPORARY TABLE IF NOT EXISTS GEOPULSE_DB.RAW.CATCHMENT_MATCHES_VALIDATION_TMP (
    DEVICE_ID                       VARCHAR(100),
    PING_TIMESTAMP                  TIMESTAMP_NTZ,
    LATITUDE                        FLOAT,
    LONGITUDE                       FLOAT,
    HORIZONTAL_ACCURACY             FLOAT,
    SPEED_MPS                       FLOAT,
    CALCULATED_SPEED_MPS            FLOAT,
    STEP_DISTANCE_METERS            FLOAT,
    MOVEMENT_STATE                  VARCHAR(32),
    NEAREST_POI                     VARCHAR(64),
    DWELL_TIME_SEC                  INTEGER,
    PING_SEQUENCE                   INTEGER,
    MATCHED_POI_ID                  VARCHAR(64),
    MATCHED_POI_NAME                VARCHAR(128),
    MATCHED_POI_CATEGORY            VARCHAR(64),
    STORE_GEOFENCE_RADIUS_METERS    FLOAT,
    CATCHMENT_RADIUS_METERS         FLOAT,
    DISTANCE_TO_STORE_METERS        FLOAT,
    IS_INSIDE_STORE_GEOFENCE        BOOLEAN
);

COPY INTO GEOPULSE_DB.RAW.CATCHMENT_MATCHES_VALIDATION_TMP
FROM @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE
FILE_FORMAT = (FORMAT_NAME = 'GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE')
PATTERN = '.*gps_catchment_matches[.]csv([.]gz)?'
VALIDATION_MODE = 'RETURN_ERRORS';

-- ------------------------------------------------------------------------------
-- Step 3: Production Bulk Load
-- Ingests verified spatial matches into RAW landing table with audit lineage.
-- ------------------------------------------------------------------------------
COPY INTO GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW (
    DEVICE_ID,
    PING_TIMESTAMP,
    LATITUDE,
    LONGITUDE,
    HORIZONTAL_ACCURACY,
    SPEED_MPS,
    CALCULATED_SPEED_MPS,
    STEP_DISTANCE_METERS,
    MOVEMENT_STATE,
    NEAREST_POI,
    DWELL_TIME_SEC,
    PING_SEQUENCE,
    MATCHED_POI_ID,
    MATCHED_POI_NAME,
    MATCHED_POI_CATEGORY,
    STORE_GEOFENCE_RADIUS_METERS,
    CATCHMENT_RADIUS_METERS,
    DISTANCE_TO_STORE_METERS,
    IS_INSIDE_STORE_GEOFENCE,
    _SOURCE_FILE,
    _ROW_NUMBER
)
FROM (
    SELECT
        t.$1::VARCHAR(100),
        t.$2::TIMESTAMP_NTZ,
        t.$3::FLOAT,
        t.$4::FLOAT,
        t.$5::FLOAT,
        t.$6::FLOAT,
        t.$7::FLOAT,
        t.$8::FLOAT,
        t.$9::VARCHAR(32),
        t.$10::VARCHAR(64),
        t.$11::INTEGER,
        t.$12::INTEGER,
        t.$13::VARCHAR(64),
        t.$14::VARCHAR(128),
        t.$15::VARCHAR(64),
        t.$16::FLOAT,
        t.$17::FLOAT,
        t.$18::FLOAT,
        t.$19::BOOLEAN,
        METADATA$FILENAME,
        METADATA$FILE_ROW_NUMBER
    FROM @GEOPULSE_DB.RAW.GEOPULSE_RAW_STAGE/gps_catchment_matches.csv.gz t
)
FILE_FORMAT = (FORMAT_NAME = 'GEOPULSE_DB.RAW.CSV_FORMAT_GEOPULSE')
ON_ERROR = 'ABORT_STATEMENT'
PURGE = FALSE;

-- ------------------------------------------------------------------------------
-- Step 4: Verification Queries
-- ------------------------------------------------------------------------------
SELECT COUNT(*) AS total_raw_catchment_matches FROM GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW;
SELECT MATCHED_POI_NAME, COUNT(DISTINCT DEVICE_ID) AS unique_visitors
FROM GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW
GROUP BY MATCHED_POI_NAME
ORDER BY unique_visitors DESC;
