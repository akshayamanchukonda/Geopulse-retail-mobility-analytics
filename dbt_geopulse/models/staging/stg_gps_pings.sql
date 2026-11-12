{{ config(
    materialized='view',
    tags=['staging', 'spatial']
) }}

WITH raw_source AS (
    SELECT
        TRIM(DEVICE_ID) AS device_id,
        LAT::NUMBER(10, 6) AS latitude,
        LONG::NUMBER(10, 6) AS longitude,
        TIMESTAMP::TIMESTAMP_NTZ AS observed_at,
        HORIZONTAL_ACCURACY::FLOAT AS horizontal_accuracy_m,
        SPEED_MPS::FLOAT AS speed_mps,
        HEADING::FLOAT AS heading_deg,
        TRIM(UPPER(MOVEMENT_STATE)) AS movement_state,
        TRIM(NEAREST_POI) AS nearest_poi_id,
        DWELL_TIME_SEC::INTEGER AS dwell_time_sec,
        _INGESTED_AT AS ingested_at,
        _SOURCE_FILE AS source_file
    FROM {{ source('geopulse_raw', 'RAW_GPS_PINGS') }}
    WHERE DEVICE_ID IS NOT NULL
      AND TIMESTAMP IS NOT NULL
      AND LAT BETWEEN -90.0 AND 90.0
      AND LONG BETWEEN -180.0 AND 180.0
),

deduplicated AS (
    SELECT
        *,
        -- Generate native Snowflake GEOGRAPHY object with Longitude-first parameter order
        ST_MAKEPOINT(longitude, latitude) AS location_geo,
        TO_DATE(observed_at) AS observation_date,
        DATE_PART('HOUR', observed_at) AS observation_hour
    FROM raw_source
    -- Keep only latest ingested record per (device_id, observed_at)
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY device_id, observed_at 
        ORDER BY ingested_at DESC
    ) = 1
)

SELECT
    device_id,
    latitude,
    longitude,
    location_geo,
    observed_at,
    observation_date,
    observation_hour,
    horizontal_accuracy_m,
    speed_mps,
    heading_deg,
    movement_state,
    nearest_poi_id,
    dwell_time_sec,
    source_file,
    ingested_at
FROM deduplicated
