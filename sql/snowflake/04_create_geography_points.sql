-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 04: Geography Points Creation and Staging Table
-- Converts longitude and latitude into Snowflake native GEOGRAPHY points.
-- CRITICAL: Uses correct Longitude-first order: ST_MAKEPOINT(LONG, LAT).
-- ==============================================================================

USE DATABASE GEOPULSE_DB;

-- ------------------------------------------------------------------------------
-- 1. Create Staging Table with Native GEOGRAPHY Type
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS GEOPULSE_DB.STAGING.STG_GPS_PINGS (
    DEVICE_ID               VARCHAR(64)         NOT NULL,
    LAT                     NUMBER(10, 6)       NOT NULL,
    LONG                    NUMBER(10, 6)       NOT NULL,
    TIMESTAMP               TIMESTAMP_NTZ       NOT NULL,
    
    -- Snowflake Native Spatial Object (Longitude first, Latitude second)
    LOCATION_GEO            GEOGRAPHY           NOT NULL COMMENT 'WGS-84 Point: ST_MAKEPOINT(LONG, LAT)',
    
    HORIZONTAL_ACCURACY     FLOAT,
    SPEED_MPS               FLOAT,
    HEADING                 FLOAT,
    MOVEMENT_STATE          VARCHAR(32),
    NEAREST_POI             VARCHAR(64),
    DWELL_TIME_SEC          INTEGER,
    
    -- Derived Spatial & Temporal Attributes
    OBSERVATION_DATE        DATE                AS (TO_DATE(TIMESTAMP)),
    OBSERVATION_HOUR        INTEGER             AS (DATE_PART('HOUR', TIMESTAMP)),
    
    -- Ingestion Lineage
    _PROCESSED_AT           TIMESTAMP_NTZ       DEFAULT CURRENT_TIMESTAMP(),
    _SOURCE_FILE            VARCHAR(256),
    
    CONSTRAINT PK_STG_GPS PRIMARY KEY (DEVICE_ID, TIMESTAMP)
)
CLUSTER BY (DATE(TIMESTAMP), NEAREST_POI)
COMMENT = 'Cleansed GPS telemetry staging table with native GEOGRAPHY point geometry and temporal clustering';

-- ------------------------------------------------------------------------------
-- 2. Create Reference Retail POI Dimension Table with GEOGRAPHY Polygons & Centroids
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS GEOPULSE_DB.ANALYTICS.DIM_RETAIL_POI (
    POI_ID                  VARCHAR(64)         NOT NULL,
    POI_NAME                VARCHAR(128)        NOT NULL,
    CATEGORY                VARCHAR(64)         NOT NULL,
    LATITUDE                NUMBER(10, 6)       NOT NULL,
    LONGITUDE               NUMBER(10, 6)       NOT NULL,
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

-- ------------------------------------------------------------------------------
-- 3. Idempotent Transformation: Populate Staging from Raw
-- Deduplicates on (DEVICE_ID, TIMESTAMP) and generates ST_MAKEPOINT(LONG, LAT)
-- ------------------------------------------------------------------------------
MERGE INTO GEOPULSE_DB.STAGING.STG_GPS_PINGS AS target
USING (
    SELECT
        DEVICE_ID,
        LAT,
        LONG,
        TIMESTAMP,
        -- CRITICAL: Snowflake ST_MAKEPOINT requires (longitude, latitude)
        ST_MAKEPOINT(LONG, LAT) AS LOCATION_GEO,
        HORIZONTAL_ACCURACY,
        SPEED_MPS,
        HEADING,
        MOVEMENT_STATE,
        NEAREST_POI,
        DWELL_TIME_SEC,
        _SOURCE_FILE,
        ROW_NUMBER() OVER (
            PARTITION BY DEVICE_ID, TIMESTAMP 
            ORDER BY _INGESTED_AT DESC
        ) AS dedup_rank
    FROM GEOPULSE_DB.RAW.RAW_GPS_PINGS
    WHERE LAT BETWEEN -90.0 AND 90.0
      AND LONG BETWEEN -180.0 AND 180.0
      AND DEVICE_ID IS NOT NULL
      AND TIMESTAMP IS NOT NULL
) AS src
ON target.DEVICE_ID = src.DEVICE_ID 
   AND target.TIMESTAMP = src.TIMESTAMP
WHEN NOT MATCHED AND src.dedup_rank = 1 THEN
    INSERT (
        DEVICE_ID,
        LAT,
        LONG,
        TIMESTAMP,
        LOCATION_GEO,
        HORIZONTAL_ACCURACY,
        SPEED_MPS,
        HEADING,
        MOVEMENT_STATE,
        NEAREST_POI,
        DWELL_TIME_SEC,
        _SOURCE_FILE
    )
    VALUES (
        src.DEVICE_ID,
        src.LAT,
        src.LONG,
        src.TIMESTAMP,
        src.LOCATION_GEO,
        src.HORIZONTAL_ACCURACY,
        src.SPEED_MPS,
        src.HEADING,
        src.MOVEMENT_STATE,
        src.NEAREST_POI,
        src.DWELL_TIME_SEC,
        src._SOURCE_FILE
    );
