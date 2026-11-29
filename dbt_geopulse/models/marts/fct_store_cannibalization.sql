-- =============================================================================
-- fct_store_cannibalization: Final store-pair cannibalization fact table
-- Week 3 Day 1 — Cannibalization Analytics Foundation
--
-- Combines store-pair overlap metrics with network-wide multi-store statistics.
--
-- IMPORTANT BUSINESS CONTEXT:
-- Visitor overlap is a mobility-based cannibalization *indicator*, not a
-- direct measurement of lost sales or revenue transfer between stores.
-- Shared device presence within catchment zones or geofences indicates
-- potential competitive proximity, not proven sales attribution.
-- =============================================================================

{{ config(
    materialized='table',
    tags=['marts', 'analytics', 'cannibalization']
) }}

WITH store_pairs AS (
    SELECT * FROM {{ ref('int_store_pair_overlap') }}
),

-- Count distinct devices and multi-store devices per visit classification
device_store_counts AS (
    SELECT
        device_id,
        visit_classification,
        COUNT(DISTINCT matched_poi_id) AS stores_visited
    FROM {{ ref('int_device_store_visits') }}
    GROUP BY device_id, visit_classification
),

network_metrics AS (
    SELECT
        visit_classification,
        COUNT(DISTINCT device_id) AS network_unique_devices,
        COUNT(DISTINCT CASE
            WHEN stores_visited >= 2 THEN device_id
        END) AS network_multi_store_devices,
        ROUND(AVG(stores_visited), 2) AS network_avg_stores_per_device,
        MAX(stores_visited) AS network_max_stores_per_device
    FROM device_store_counts
    GROUP BY visit_classification
)

SELECT
    sp.store_pair_sk,
    sp.store_a_id,
    sp.store_a_name,
    sp.store_b_id,
    sp.store_b_name,
    sp.visit_classification,

    -- Store-level visitor counts
    sp.store_a_unique_visitors,
    sp.store_b_unique_visitors,
    sp.shared_unique_devices,

    -- Directional overlap percentages
    sp.store_a_overlap_pct,
    sp.store_b_overlap_pct,

    -- Jaccard similarity
    sp.jaccard_overlap_pct,

    -- Network-wide statistics
    nm.network_unique_devices,
    nm.network_multi_store_devices,
    CASE
        WHEN nm.network_unique_devices > 0
        THEN ROUND(
            nm.network_multi_store_devices * 100.0 / nm.network_unique_devices,
            2
        )
        ELSE 0.0
    END AS network_multi_store_pct,
    nm.network_avg_stores_per_device,
    nm.network_max_stores_per_device,

    CURRENT_TIMESTAMP() AS dbt_updated_at

FROM store_pairs sp
LEFT JOIN network_metrics nm
    ON sp.visit_classification = nm.visit_classification
