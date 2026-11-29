-- =============================================================================
-- fct_hourly_store_overlap: Hourly visitor overlap between store pairs
-- Week 3 Day 1 — Cannibalization Analytics Foundation
--
-- Deduplicates at (device_id, store, visit_date, visit_hour) grain.
-- For each store pair within the same hour, computes shared device counts
-- and directional overlap percentages.
-- =============================================================================

{{ config(
    materialized='table',
    tags=['marts', 'analytics', 'cannibalization', 'hourly']
) }}

-- Hourly device-store visits deduplicated from raw catchment matches
WITH hourly_device_store AS (
    SELECT
        device_id,
        matched_poi_id,
        MAX(matched_poi_name) AS matched_poi_name,
        visit_date,
        visit_hour,
        visit_classification
    FROM (
        -- Catchment hourly visits
        SELECT
            device_id,
            matched_poi_id,
            matched_poi_name,
            visit_date,
            visit_hour,
            'CATCHMENT' AS visit_classification
        FROM {{ ref('stg_catchment_matches') }}
        WHERE device_id IS NOT NULL
          AND TRIM(device_id) != ''
          AND matched_poi_id IS NOT NULL
          AND TRIM(matched_poi_id) != ''
          AND visit_date IS NOT NULL
          AND visit_hour BETWEEN 0 AND 23

        UNION ALL

        -- Strict geofence hourly visits
        SELECT
            device_id,
            matched_poi_id,
            matched_poi_name,
            visit_date,
            visit_hour,
            'STRICT_GEOFENCE' AS visit_classification
        FROM {{ ref('stg_catchment_matches') }}
        WHERE device_id IS NOT NULL
          AND TRIM(device_id) != ''
          AND matched_poi_id IS NOT NULL
          AND TRIM(matched_poi_id) != ''
          AND visit_date IS NOT NULL
          AND visit_hour BETWEEN 0 AND 23
          AND is_inside_store_geofence = TRUE
    )
    GROUP BY
        device_id,
        matched_poi_id,
        visit_date,
        visit_hour,
        visit_classification
),

-- Unique visitors per store per hour per classification
store_hourly_visitors AS (
    SELECT
        matched_poi_id,
        MAX(matched_poi_name) AS matched_poi_name,
        visit_date,
        visit_hour,
        visit_classification,
        COUNT(DISTINCT device_id) AS unique_visitors
    FROM hourly_device_store
    GROUP BY
        matched_poi_id,
        visit_date,
        visit_hour,
        visit_classification
),

-- Shared devices between canonical store pairs within same hour
hourly_pairs AS (
    SELECT
        a.matched_poi_id AS store_a_id,
        b.matched_poi_id AS store_b_id,
        a.visit_date,
        a.visit_hour,
        a.visit_classification,
        COUNT(DISTINCT a.device_id) AS shared_devices
    FROM hourly_device_store a
    INNER JOIN hourly_device_store b
        ON a.device_id = b.device_id
        AND a.visit_date = b.visit_date
        AND a.visit_hour = b.visit_hour
        AND a.visit_classification = b.visit_classification
        AND a.matched_poi_id < b.matched_poi_id
    GROUP BY
        a.matched_poi_id,
        b.matched_poi_id,
        a.visit_date,
        a.visit_hour,
        a.visit_classification
)

SELECT
    MD5(CONCAT(
        hp.store_a_id, '_',
        hp.store_b_id, '_',
        TO_VARCHAR(hp.visit_date, 'YYYYMMDD'), '_',
        LPAD(TO_VARCHAR(hp.visit_hour), 2, '0'), '_',
        hp.visit_classification
    )) AS hourly_overlap_sk,
    hp.store_a_id,
    va.matched_poi_name AS store_a_name,
    hp.store_b_id,
    vb.matched_poi_name AS store_b_name,
    hp.visit_date,
    hp.visit_hour,
    hp.visit_classification,
    va.unique_visitors AS store_a_hourly_visitors,
    vb.unique_visitors AS store_b_hourly_visitors,
    hp.shared_devices AS hourly_shared_devices,

    -- What fraction of Store A's hourly visitors also visited Store B
    CASE
        WHEN va.unique_visitors > 0
        THEN ROUND(hp.shared_devices * 100.0 / va.unique_visitors, 2)
        ELSE 0.0
    END AS store_a_hourly_overlap_pct,

    -- What fraction of Store B's hourly visitors also visited Store A
    CASE
        WHEN vb.unique_visitors > 0
        THEN ROUND(hp.shared_devices * 100.0 / vb.unique_visitors, 2)
        ELSE 0.0
    END AS store_b_hourly_overlap_pct,

    CURRENT_TIMESTAMP() AS dbt_updated_at

FROM hourly_pairs hp
LEFT JOIN store_hourly_visitors va
    ON hp.store_a_id = va.matched_poi_id
    AND hp.visit_date = va.visit_date
    AND hp.visit_hour = va.visit_hour
    AND hp.visit_classification = va.visit_classification
LEFT JOIN store_hourly_visitors vb
    ON hp.store_b_id = vb.matched_poi_id
    AND hp.visit_date = vb.visit_date
    AND hp.visit_hour = vb.visit_hour
    AND hp.visit_classification = vb.visit_classification
