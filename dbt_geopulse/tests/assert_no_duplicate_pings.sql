-- Singular Test: Assert that there are no duplicate pings for any device at the same timestamp
-- Every (device_id, observed_at) pair must be unique
-- Returns duplicate groups (if any)

SELECT
    device_id,
    observed_at,
    COUNT(*) AS ping_count
FROM {{ ref('stg_gps_pings') }}
GROUP BY
    device_id,
    observed_at
HAVING COUNT(*) > 1
