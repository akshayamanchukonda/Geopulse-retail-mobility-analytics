-- =============================================================================
-- assert_overlap_pct_valid_range: All overlap percentages must be [0, 100]
-- Returns rows where any percentage is out of range (test passes if 0 rows)
-- =============================================================================

SELECT
    store_pair_sk,
    store_a_id,
    store_b_id,
    visit_classification,
    store_a_overlap_pct,
    store_b_overlap_pct,
    jaccard_overlap_pct
FROM {{ ref('fct_store_cannibalization') }}
WHERE store_a_overlap_pct < 0.0 OR store_a_overlap_pct > 100.0
   OR store_b_overlap_pct < 0.0 OR store_b_overlap_pct > 100.0
   OR jaccard_overlap_pct < 0.0 OR jaccard_overlap_pct > 100.0
