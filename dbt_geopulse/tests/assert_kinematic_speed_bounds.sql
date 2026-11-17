-- Singular Test: Assert that reported and calculated kinematic speeds are within physical bounds
-- Speeds cannot be negative, and speeds > 100 m/s (~360 km/h) indicate severe telemetry errors
-- Returns anomalous speed records (if any)

SELECT
    device_id,
    observed_at,
    reported_speed_mps,
    calculated_speed_mps
FROM {{ ref('int_device_movement') }}
WHERE reported_speed_mps < 0.0
   OR reported_speed_mps > 100.0
   OR calculated_speed_mps < 0.0
   OR calculated_speed_mps > 100.0
