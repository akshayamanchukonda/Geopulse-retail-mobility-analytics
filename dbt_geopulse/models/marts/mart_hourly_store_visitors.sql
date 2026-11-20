{{ config(
    materialized='table',
    tags=['marts', 'analytics', 'retail', 'hourly']
) }}

WITH staged_matches AS (
    SELECT * FROM {{ ref('stg_catchment_matches') }}
),

store_hourly_aggregation AS (
    SELECT
        -- Deterministic Surrogate Primary Key for store-hour partition
        MD5(CONCAT(
            matched_poi_id, '_',
            TO_VARCHAR(visit_date, 'YYYYMMDD'), '_',
            LPAD(TO_VARCHAR(visit_hour), 2, '0')
        )) AS store_hourly_sk,

        matched_poi_id AS store_id,
        matched_poi_name AS store_name,
        matched_poi_category AS store_category,
        visit_date,
        visit_hour,

        -- Core Hourly Metrics
        -- One device visiting multiple times within the hour counts as exactly 1 unique visitor
        COUNT(DISTINCT device_id) AS unique_visitors,
        COUNT(*) AS total_catchment_pings,

        -- Micro-geofence conversion metrics
        COUNT(DISTINCT CASE WHEN is_inside_store_geofence THEN device_id ELSE NULL END) AS geofence_unique_visitors,
        COUNT_IF(is_inside_store_geofence) AS geofence_pings,

        -- Spatial Proximity and Dwell Summary
        ROUND(AVG(distance_to_store_meters), 2) AS avg_distance_to_store_meters,
        ROUND(MIN(distance_to_store_meters), 2) AS min_distance_to_store_meters,
        ROUND(AVG(dwell_time_sec), 2) AS avg_dwell_time_sec,
        MAX(dwell_time_sec) AS max_dwell_time_sec,

        -- Audit Metadata
        CURRENT_TIMESTAMP() AS dbt_updated_at

    FROM staged_matches
    GROUP BY
        matched_poi_id,
        matched_poi_name,
        matched_poi_category,
        visit_date,
        visit_hour
)

SELECT
    store_hourly_sk,
    store_id,
    store_name,
    store_category,
    visit_date,
    visit_hour,
    unique_visitors,
    total_catchment_pings,
    geofence_unique_visitors,
    geofence_pings,
    avg_distance_to_store_meters,
    min_distance_to_store_meters,
    avg_dwell_time_sec,
    max_dwell_time_sec,
    dbt_updated_at
FROM store_hourly_aggregation
