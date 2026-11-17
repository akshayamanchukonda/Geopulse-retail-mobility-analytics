-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 08: Post-Ingestion Data Validation & Spatial Analytics Queries (Day 4)
-- Database: GEOPULSE_DB | Schemas: RAW, STAGING
-- Targets: GPS_PINGS_RAW, GPS_PINGS_STAGING
-- ==============================================================================

USE WAREHOUSE COMPUTE_WH;
USE DATABASE GEOPULSE_DB;

-- ------------------------------------------------------------------------------
-- 1. Ingestion Volume & Row Count Verification
-- Expected: 48,879 records in both RAW and STAGING
-- ------------------------------------------------------------------------------
SELECT
    'RAW.GPS_PINGS_RAW' AS TABLE_NAME,
    COUNT(*) AS TOTAL_RECORDS,
    COUNT(DISTINCT DEVICE_ID) AS DISTINCT_DEVICES,
    MIN(PING_TIMESTAMP) AS EARLIEST_PING,
    MAX(PING_TIMESTAMP) AS LATEST_PING
FROM GEOPULSE_DB.RAW.GPS_PINGS_RAW
UNION ALL
SELECT
    'STAGING.GPS_PINGS_STAGING' AS TABLE_NAME,
    COUNT(*) AS TOTAL_RECORDS,
    COUNT(DISTINCT DEVICE_ID) AS DISTINCT_DEVICES,
    MIN(PING_TIMESTAMP) AS EARLIEST_PING,
    MAX(PING_TIMESTAMP) AS LATEST_PING
FROM GEOPULSE_DB.STAGING.GPS_PINGS_STAGING;

-- ------------------------------------------------------------------------------
-- 2. Data Quality Assertions: Nulls, Coordinate Bounds, and Geometry Integrity
-- Expected result for all test cases: 0 error records
-- ------------------------------------------------------------------------------
SELECT
    COUNT_IF(DEVICE_ID IS NULL) AS NULL_DEVICE_IDS,
    COUNT_IF(PING_TIMESTAMP IS NULL) AS NULL_TIMESTAMPS,
    COUNT_IF(LATITUDE IS NULL OR LATITUDE < -90.0 OR LATITUDE > 90.0) AS INVALID_LAT_COUNT,
    COUNT_IF(LONGITUDE IS NULL OR LONGITUDE < -180.0 OR LONGITUDE > 180.0) AS INVALID_LONG_COUNT,
    COUNT_IF(LOCATION IS NULL) AS NULL_GEOGRAPHY_COUNT
FROM GEOPULSE_DB.STAGING.GPS_PINGS_STAGING;

-- ------------------------------------------------------------------------------
-- 3. Duplicate Assertions
-- Expected result: 0 duplicate key occurrences
-- ------------------------------------------------------------------------------
SELECT
    DEVICE_ID,
    PING_TIMESTAMP,
    COUNT(*) AS OCCURRENCE_COUNT
FROM GEOPULSE_DB.STAGING.GPS_PINGS_STAGING
GROUP BY DEVICE_ID, PING_TIMESTAMP
HAVING COUNT(*) > 1;

-- ------------------------------------------------------------------------------
-- 4. Spatial Geofencing Query: ST_DWITHIN & ST_DISTANCE
-- Detects devices within 35 meters of Macy's Herald Square Flagship (-73.9892, 40.7508)
-- ------------------------------------------------------------------------------
WITH MacysCenter AS (
    SELECT ST_MAKEPOINT(-73.989200, 40.750800) AS macys_geo
)
SELECT
    p.DEVICE_ID,
    p.PING_TIMESTAMP,
    p.MOVEMENT_STATE,
    p.DWELL_TIME_SEC,
    ROUND(ST_DISTANCE(p.LOCATION, m.macys_geo), 2) AS DISTANCE_TO_MACYS_METERS
FROM GEOPULSE_DB.STAGING.GPS_PINGS_STAGING p
CROSS JOIN MacysCenter m
WHERE ST_DWITHIN(p.LOCATION, m.macys_geo, 35.0)
ORDER BY p.PING_TIMESTAMP
LIMIT 20;

-- ------------------------------------------------------------------------------
-- 5. Spatial Trajectory Reconstruction
-- Constructs native GEOGRAPHY LineStrings from ordered (Longitude, Latitude) points.
-- Uses OBJECT_CONSTRUCT GeoJSON pattern to avoid unsupported ARRAY_AGG(GEOGRAPHY).
-- ------------------------------------------------------------------------------
SELECT
    DEVICE_ID,
    COUNT(*) AS TOTAL_PINGS,
    MIN(PING_TIMESTAMP) AS JOURNEY_START,
    MAX(PING_TIMESTAMP) AS JOURNEY_END,
    TRY_TO_GEOGRAPHY(
        OBJECT_CONSTRUCT(
            'type', 'LineString',
            'coordinates', ARRAY_AGG(ARRAY_CONSTRUCT(LONGITUDE, LATITUDE))
                            WITHIN GROUP (ORDER BY PING_TIMESTAMP ASC)
        )
    ) AS TRAJECTORY_LINE
FROM GEOPULSE_DB.STAGING.GPS_PINGS_STAGING
GROUP BY DEVICE_ID
HAVING COUNT(*) >= 5
LIMIT 10;

-- ------------------------------------------------------------------------------
-- 6. Foot Traffic Volume & Mean Dwell Time by Retail Store
-- ------------------------------------------------------------------------------
SELECT
    NEAREST_POI,
    COUNT(*) AS TOTAL_OBSERVATIONS,
    COUNT(DISTINCT DEVICE_ID) AS UNIQUE_VISITORS,
    ROUND(AVG(DWELL_TIME_SEC) / 60.0, 1) AS AVG_DWELL_MINUTES,
    ROUND(MAX(DWELL_TIME_SEC) / 60.0, 1) AS MAX_DWELL_MINUTES
FROM GEOPULSE_DB.STAGING.GPS_PINGS_STAGING
WHERE NEAREST_POI IS NOT NULL AND NEAREST_POI != 'UNKNOWN'
GROUP BY NEAREST_POI
ORDER BY UNIQUE_VISITORS DESC;
