-- =============================================================================
-- int_device_store_visits: Deduplicated device-store-date visits
-- Week 3 Day 1 — Cannibalization Analytics Foundation
--
-- Produces one row per (device_id, matched_poi_id, visit_date, visit_classification).
-- Two distinct visit populations:
--   CATCHMENT        — device appeared within the 500m store catchment buffer
--   STRICT_GEOFENCE  — device physically entered the store micro-geofence
-- =============================================================================

{{ config(
    materialized='view',
    tags=['intermediate', 'cannibalization', 'visits']
) }}

WITH catchment_visits AS (
    SELECT
        device_id,
        matched_poi_id,
        MAX(matched_poi_name) AS matched_poi_name,
        MAX(matched_poi_category) AS matched_poi_category,
        visit_date,
        'CATCHMENT' AS visit_classification,
        MIN(observed_at) AS first_seen_at,
        MAX(observed_at) AS last_seen_at,
        MIN(visit_hour) AS first_visit_hour,
        MAX(visit_hour) AS last_visit_hour,
        COUNT(*) AS ping_count,
        ROUND(MIN(distance_to_store_meters), 2) AS min_distance_meters,
        ROUND(AVG(distance_to_store_meters), 2) AS avg_distance_meters,
        MAX(CASE WHEN is_inside_store_geofence THEN 1 ELSE 0 END)::BOOLEAN AS entered_geofence
    FROM {{ ref('stg_catchment_matches') }}
    WHERE device_id IS NOT NULL
      AND TRIM(device_id) != ''
      AND matched_poi_id IS NOT NULL
      AND TRIM(matched_poi_id) != ''
      AND visit_date IS NOT NULL
    GROUP BY
        device_id,
        matched_poi_id,
        visit_date
),

strict_visits AS (
    SELECT
        device_id,
        matched_poi_id,
        MAX(matched_poi_name) AS matched_poi_name,
        MAX(matched_poi_category) AS matched_poi_category,
        visit_date,
        'STRICT_GEOFENCE' AS visit_classification,
        MIN(observed_at) AS first_seen_at,
        MAX(observed_at) AS last_seen_at,
        MIN(visit_hour) AS first_visit_hour,
        MAX(visit_hour) AS last_visit_hour,
        COUNT(*) AS ping_count,
        ROUND(MIN(distance_to_store_meters), 2) AS min_distance_meters,
        ROUND(AVG(distance_to_store_meters), 2) AS avg_distance_meters,
        TRUE AS entered_geofence
    FROM {{ ref('stg_catchment_matches') }}
    WHERE device_id IS NOT NULL
      AND TRIM(device_id) != ''
      AND matched_poi_id IS NOT NULL
      AND TRIM(matched_poi_id) != ''
      AND visit_date IS NOT NULL
      AND is_inside_store_geofence = TRUE
    GROUP BY
        device_id,
        matched_poi_id,
        visit_date
),

combined AS (
    SELECT * FROM catchment_visits
    UNION ALL
    SELECT * FROM strict_visits
)

SELECT
    MD5(CONCAT(
        device_id, '_',
        matched_poi_id, '_',
        TO_VARCHAR(visit_date, 'YYYYMMDD'), '_',
        visit_classification
    )) AS device_store_visit_sk,
    device_id,
    matched_poi_id,
    matched_poi_name,
    matched_poi_category,
    visit_date,
    visit_classification,
    first_seen_at,
    last_seen_at,
    first_visit_hour,
    last_visit_hour,
    ping_count,
    min_distance_meters,
    avg_distance_meters,
    entered_geofence,
    CURRENT_TIMESTAMP() AS dbt_updated_at
FROM combined
