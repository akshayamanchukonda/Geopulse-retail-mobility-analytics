-- =============================================================================
-- int_store_pair_overlap: Canonically ordered store-pair visitor overlap
-- Week 3 Day 1 — Cannibalization Analytics Foundation
--
-- For every unique store pair (A < B), computes:
--   - Unique visitors per store
--   - Shared unique devices visiting both stores
--   - Directional overlap percentages (A→B and B→A)
--   - Jaccard similarity coefficient
-- Calculated separately for CATCHMENT and STRICT_GEOFENCE populations.
-- =============================================================================

{{ config(
    materialized='view',
    tags=['intermediate', 'cannibalization', 'overlap']
) }}

WITH device_stores AS (
    -- Collapse to one row per device per store per visit classification
    -- (across all dates — period-level overlap)
    SELECT
        device_id,
        matched_poi_id,
        MAX(matched_poi_name) AS matched_poi_name,
        visit_classification
    FROM {{ ref('int_device_store_visits') }}
    GROUP BY
        device_id,
        matched_poi_id,
        visit_classification
),

store_visitors AS (
    SELECT
        matched_poi_id,
        MAX(matched_poi_name) AS matched_poi_name,
        visit_classification,
        COUNT(DISTINCT device_id) AS unique_visitors
    FROM device_stores
    GROUP BY matched_poi_id, visit_classification
),

-- Self-join with canonical ordering (store_a < store_b) to prevent duplicates
store_pairs AS (
    SELECT
        a.matched_poi_id AS store_a_id,
        MAX(a.matched_poi_name) AS store_a_name,
        b.matched_poi_id AS store_b_id,
        MAX(b.matched_poi_name) AS store_b_name,
        a.visit_classification,
        COUNT(DISTINCT a.device_id) AS shared_devices
    FROM device_stores a
    INNER JOIN device_stores b
        ON a.device_id = b.device_id
        AND a.visit_classification = b.visit_classification
        AND a.matched_poi_id < b.matched_poi_id
    GROUP BY
        a.matched_poi_id,
        b.matched_poi_id,
        a.visit_classification
)

SELECT
    MD5(CONCAT(
        sp.store_a_id, '_',
        sp.store_b_id, '_',
        sp.visit_classification
    )) AS store_pair_sk,
    sp.store_a_id,
    sp.store_a_name,
    sp.store_b_id,
    sp.store_b_name,
    sp.visit_classification,
    va.unique_visitors AS store_a_unique_visitors,
    vb.unique_visitors AS store_b_unique_visitors,
    sp.shared_devices AS shared_unique_devices,

    -- Directional overlap: what fraction of Store A's visitors also visit Store B
    CASE
        WHEN va.unique_visitors > 0
        THEN ROUND(sp.shared_devices * 100.0 / va.unique_visitors, 2)
        ELSE 0.0
    END AS store_a_overlap_pct,

    -- Directional overlap: what fraction of Store B's visitors also visit Store A
    CASE
        WHEN vb.unique_visitors > 0
        THEN ROUND(sp.shared_devices * 100.0 / vb.unique_visitors, 2)
        ELSE 0.0
    END AS store_b_overlap_pct,

    -- Jaccard index: shared / (A ∪ B) = shared / (A + B - shared)
    CASE
        WHEN (va.unique_visitors + vb.unique_visitors - sp.shared_devices) > 0
        THEN ROUND(
            sp.shared_devices * 100.0
            / (va.unique_visitors + vb.unique_visitors - sp.shared_devices),
            2
        )
        ELSE 0.0
    END AS jaccard_overlap_pct,

    CURRENT_TIMESTAMP() AS dbt_updated_at
FROM store_pairs sp
LEFT JOIN store_visitors va
    ON sp.store_a_id = va.matched_poi_id
    AND sp.visit_classification = va.visit_classification
LEFT JOIN store_visitors vb
    ON sp.store_b_id = vb.matched_poi_id
    AND sp.visit_classification = vb.visit_classification
