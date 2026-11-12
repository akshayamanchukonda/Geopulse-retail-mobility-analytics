-- ==============================================================================
-- GeoPulse: Hyper-Local Retail Mobility Analytics
-- Week 1: Snowflake Spatial Data Engineering
-- Script 08: Validation & Spatial Analytics Verification Queries
-- Executes automated quality assertions and sample geospatial intelligence queries.
-- ==============================================================================

USE DATABASE GEOPULSE_DB;

-- ------------------------------------------------------------------------------
-- 1. Ingestion Volume & Row Count Verification
-- ------------------------------------------------------------------------------
SELECT
    'RAW.RAW_GPS_PINGS' AS TABLE_NAME,
    COUNT(*) AS TOTAL_RECORDS,
    COUNT(DISTINCT DEVICE_ID) AS DISTINCT_DEVICES,
    MIN(TIMESTAMP) AS EARLIEST_PING,
    MAX(TIMESTAMP) AS LATEST_PING
FROM GEOPULSE_DB.RAW.RAW_GPS_PINGS
UNION ALL
SELECT
    'STAGING.STG_GPS_PINGS' AS TABLE_NAME,
    COUNT(*) AS TOTAL_RECORDS,
    COUNT(DISTINCT DEVICE_ID) AS DISTINCT_DEVICES,
    MIN(TIMESTAMP) AS EARLIEST_PING,
    MAX(TIMESTAMP) AS LATEST_PING
FROM GEOPULSE_DB.STAGING.STG_GPS_PINGS;

-- ------------------------------------------------------------------------------
-- 2. Data Quality Assertions: Nulls, Coordinate Bounds, and Geometry Integrity
-- (Expected result for all test cases: 0 error records)
-- ------------------------------------------------------------------------------
SELECT
    COUNT_IF(DEVICE_ID IS NULL) AS NULL_DEVICE_IDS,
    COUNT_IF(TIMESTAMP IS NULL) AS NULL_TIMESTAMPS,
    COUNT_IF(LAT IS NULL OR LAT < -90.0 OR LAT > 90.0) AS INVALID_LAT_COUNT,
    COUNT_IF(LONG IS NULL OR LONG < -180.0 OR LONG > 180.0) AS INVALID_LONG_COUNT,
    COUNT_IF(LOCATION_GEO IS NULL) AS NULL_GEOGRAPHY_COUNT
FROM GEOPULSE_DB.STAGING.STG_GPS_PINGS;

-- ------------------------------------------------------------------------------
-- 3. Spatial Geofencing Query: ST_DWITHIN & ST_DISTANCE
-- Detects devices currently within 35 meters of Macy's Herald Square Flagship
-- ------------------------------------------------------------------------------
WITH MacysCenter AS (
    SELECT ST_MAKEPOINT(-73.989200, 40.750800) AS macys_geo
)
SELECT
    p.DEVICE_ID,
    p.TIMESTAMP,
    p.MOVEMENT_STATE,
    p.DWELL_TIME_SEC,
    ROUND(ST_DISTANCE(p.LOCATION_GEO, m.macys_geo), 2) AS DISTANCE_TO_MACYS_METERS
FROM GEOPULSE_DB.STAGING.STG_GPS_PINGS p
CROSS JOIN MacysCenter m
WHERE ST_DWITHIN(p.LOCATION_GEO, m.macys_geo, 35.0)
ORDER BY p.TIMESTAMP
LIMIT 20;

-- ------------------------------------------------------------------------------
-- 4. Spatial Trajectory Reconstruction: ST_MAKELINE
-- Aggregates sequential points into device travel lines for Kepler.gl visualization
-- ------------------------------------------------------------------------------
SELECT
    DEVICE_ID,
    COUNT(*) AS TOTAL_PINGS,
    MIN(TIMESTAMP) AS JOURNEY_START,
    MAX(TIMESTAMP) AS JOURNEY_END,
    -- Construct LineString geography from ordered sequence of points
    ST_MAKELINE(ARRAY_AGG(LOCATION_GEO) WITHIN GROUP (ORDER BY TIMESTAMP ASC)) AS TRAJECTORY_LINE
FROM GEOPULSE_DB.STAGING.STG_GPS_PINGS
GROUP BY DEVICE_ID
HAVING COUNT(*) >= 5
LIMIT 10;

-- ------------------------------------------------------------------------------
-- 5. Foot Traffic Volume & Mean Dwell Time by Retail Store
-- ------------------------------------------------------------------------------
SELECT
    NEAREST_POI,
    COUNT(*) AS TOTAL_OBSERVATIONS,
    COUNT(DISTINCT DEVICE_ID) AS UNIQUE_VISITORS,
    ROUND(AVG(DWELL_TIME_SEC) / 60.0, 1) AS AVG_DWELL_MINUTES,
    MAX(DWELL_TIME_SEC) / 60.0 AS MAX_DWELL_MINUTES
FROM GEOPULSE_DB.STAGING.STG_GPS_PINGS
WHERE NEAREST_POI IS NOT NULL AND NEAREST_POI != 'UNKNOWN'
GROUP BY NEAREST_POI
ORDER BY UNIQUE_VISITORS DESC;
