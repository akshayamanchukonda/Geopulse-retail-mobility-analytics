-- Singular Test: Assert that all observation timestamps are valid and chronological
-- Timestamps must not be in the future (beyond CURRENT_TIMESTAMP()) or prior to year 2020
-- Returns invalid timestamp records (if any)

SELECT
    device_id,
    observed_at
FROM {{ ref('stg_gps_pings') }}
WHERE observed_at > CURRENT_TIMESTAMP()
   OR observed_at < '2020-01-01'::TIMESTAMP_NTZ
