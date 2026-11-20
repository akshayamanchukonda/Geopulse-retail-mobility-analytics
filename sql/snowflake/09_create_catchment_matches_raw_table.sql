-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 2, Day 3: Snowflake Spatial Data Engineering & Hourly Analytics
-- Script 09: Raw GPS Catchment Matches Landing Table & View
-- Database: GEOPULSE_DB | Schema: RAW
-- ==============================================================================

USE WAREHOUSE COMPUTE_WH;
USE DATABASE GEOPULSE_DB;
USE SCHEMA RAW;

-- 1. Create Raw Catchment Spatial Join Landing Table
CREATE TABLE IF NOT EXISTS GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW (
    DEVICE_ID                       VARCHAR(100)        NOT NULL COMMENT 'Pseudonymous mobile device identifier',
    PING_TIMESTAMP                  TIMESTAMP_NTZ       NOT NULL COMMENT 'Recorded observation timestamp in UTC',
    LATITUDE                        FLOAT               NOT NULL COMMENT 'WGS-84 latitude coordinate in decimal degrees',
    LONGITUDE                       FLOAT               NOT NULL COMMENT 'WGS-84 longitude coordinate in decimal degrees',
    HORIZONTAL_ACCURACY             FLOAT                        COMMENT 'GPS horizontal accuracy estimate in meters',
    SPEED_MPS                       FLOAT                        COMMENT 'Observed instantaneous speed in meters per second',
    CALCULATED_SPEED_MPS            FLOAT                        COMMENT 'Step-calculated speed between consecutive pings in m/s',
    STEP_DISTANCE_METERS            FLOAT                        COMMENT 'Step distance traveled from previous ping in meters',
    MOVEMENT_STATE                  VARCHAR(32)                  COMMENT 'Movement state category: DWELLING, WALKING, TRANSITING',
    NEAREST_POI                     VARCHAR(64)                  COMMENT 'Closest retail Point of Interest identifier at generation',
    DWELL_TIME_SEC                  INTEGER                      COMMENT 'Cumulative stationary dwell duration in seconds',
    PING_SEQUENCE                   INTEGER                      COMMENT 'Sequential device ping index',
    MATCHED_POI_ID                  VARCHAR(64)         NOT NULL COMMENT 'Target retail store identifier (500m catchment)',
    MATCHED_POI_NAME                VARCHAR(128)        NOT NULL COMMENT 'Target retail store name',
    MATCHED_POI_CATEGORY            VARCHAR(64)                  COMMENT 'Target retail store commercial category',
    STORE_GEOFENCE_RADIUS_METERS    FLOAT                        COMMENT 'Original physical store geofence radius in meters (20-55m)',
    CATCHMENT_RADIUS_METERS         FLOAT                        COMMENT 'Pedestrian trade area buffer radius (500.0m)',
    DISTANCE_TO_STORE_METERS        FLOAT               NOT NULL COMMENT 'Exact Euclidean distance to store centroid in meters',
    IS_INSIDE_STORE_GEOFENCE        BOOLEAN             NOT NULL COMMENT 'Boolean flag indicating physical store geofence containment',

    -- Ingestion Lineage & Audit Metadata
    _INGESTED_AT                    TIMESTAMP_NTZ       DEFAULT CURRENT_TIMESTAMP() COMMENT 'Snowflake UTC timestamp when record was copied',
    _SOURCE_FILE                    VARCHAR(256)                 COMMENT 'Staged file name from which record was ingested',
    _ROW_NUMBER                     INTEGER                      COMMENT 'File row number for lineage tracking'
)
COMMENT = 'Raw landing table for 500m catchment spatial join matches loaded from Snowflake internal stage';

-- 2. Backward-Compatible / Staging Access View
CREATE VIEW IF NOT EXISTS GEOPULSE_DB.RAW.RAW_GPS_CATCHMENT_MATCHES AS
SELECT
    DEVICE_ID,
    PING_TIMESTAMP AS TIMESTAMP,
    LATITUDE AS LAT,
    LONGITUDE AS LONG,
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
    _INGESTED_AT,
    _SOURCE_FILE,
    _ROW_NUMBER
FROM GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW;

-- Verification
DESCRIBE TABLE GEOPULSE_DB.RAW.GPS_CATCHMENT_MATCHES_RAW;
