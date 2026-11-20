{{ config(
    materialized='view',
    tags=['staging', 'spatial', 'catchment']
) }}

WITH raw_source AS (
    SELECT
        TRIM(DEVICE_ID) AS device_id,
        TIMESTAMP::TIMESTAMP_NTZ AS observed_at,
        LAT::NUMBER(10, 6) AS latitude,
        LONG::NUMBER(10, 6) AS longitude,
        HORIZONTAL_ACCURACY::FLOAT AS horizontal_accuracy_m,
        SPEED_MPS::FLOAT AS speed_mps,
        CALCULATED_SPEED_MPS::FLOAT AS calculated_speed_mps,
        STEP_DISTANCE_METERS::FLOAT AS step_distance_m,
        TRIM(UPPER(MOVEMENT_STATE)) AS movement_state,
        TRIM(NEAREST_POI) AS nearest_poi_id,
        DWELL_TIME_SEC::INTEGER AS dwell_time_sec,
        PING_SEQUENCE::INTEGER AS ping_sequence,
        TRIM(MATCHED_POI_ID) AS matched_poi_id,
        TRIM(MATCHED_POI_NAME) AS matched_poi_name,
        TRIM(MATCHED_POI_CATEGORY) AS matched_poi_category,
        STORE_GEOFENCE_RADIUS_METERS::FLOAT AS store_geofence_radius_meters,
        CATCHMENT_RADIUS_METERS::FLOAT AS catchment_radius_meters,
        DISTANCE_TO_STORE_METERS::FLOAT AS distance_to_store_meters,
        IS_INSIDE_STORE_GEOFENCE::BOOLEAN AS is_inside_store_geofence,
        _INGESTED_AT AS ingested_at,
        _SOURCE_FILE AS source_file
    FROM {{ source('geopulse_raw', 'RAW_GPS_CATCHMENT_MATCHES') }}
    WHERE DEVICE_ID IS NOT NULL
      AND TIMESTAMP IS NOT NULL
      AND MATCHED_POI_ID IS NOT NULL
      AND LAT BETWEEN -90.0 AND 90.0
      AND LONG BETWEEN -180.0 AND 180.0
),

deduplicated AS (
    SELECT
        *,
        ST_MAKEPOINT(longitude, latitude) AS location_geo,
        TO_DATE(observed_at) AS visit_date,
        DATE_PART('HOUR', observed_at)::INTEGER AS visit_hour
    FROM raw_source
    -- Keep unique record per device, timestamp, and matched retail store
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY device_id, observed_at, matched_poi_id
        ORDER BY distance_to_store_meters ASC, ingested_at DESC
    ) = 1
)

SELECT
    device_id,
    observed_at,
    visit_date,
    visit_hour,
    latitude,
    longitude,
    location_geo,
    horizontal_accuracy_m,
    speed_mps,
    calculated_speed_mps,
    step_distance_m,
    movement_state,
    nearest_poi_id,
    dwell_time_sec,
    ping_sequence,
    matched_poi_id,
    matched_poi_name,
    matched_poi_category,
    store_geofence_radius_meters,
    catchment_radius_meters,
    distance_to_store_meters,
    is_inside_store_geofence,
    source_file,
    ingested_at
FROM deduplicated
