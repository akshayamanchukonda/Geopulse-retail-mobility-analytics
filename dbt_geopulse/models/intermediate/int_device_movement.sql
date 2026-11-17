{{ config(
    materialized='view',
    tags=['intermediate', 'movement']
) }}

WITH staged_pings AS (
    SELECT * FROM {{ ref('stg_gps_pings') }}
),

windowed_trajectory AS (
    SELECT
        device_id,
        observed_at,
        observation_date,
        observation_hour,
        latitude,
        longitude,
        location_geo,
        horizontal_accuracy_m,
        speed_mps AS reported_speed_mps,
        heading_deg,
        movement_state,
        nearest_poi_id,
        dwell_time_sec,

        -- Window lag calculations partitioned by device ordered by timestamp
        LAG(longitude, 1) OVER (
            PARTITION BY device_id
            ORDER BY observed_at ASC
        ) AS prev_longitude,

        LAG(latitude, 1) OVER (
            PARTITION BY device_id
            ORDER BY observed_at ASC
        ) AS prev_latitude,

        LAG(observed_at, 1) OVER (
            PARTITION BY device_id
            ORDER BY observed_at ASC
        ) AS prev_observed_at,

        ROW_NUMBER() OVER (
            PARTITION BY device_id
            ORDER BY observed_at ASC
        ) AS ping_sequence_number
    FROM staged_pings
),

calculated_metrics AS (
    SELECT
        device_id,
        observed_at,
        observation_date,
        observation_hour,
        latitude,
        longitude,
        location_geo,
        horizontal_accuracy_m,
        reported_speed_mps,
        heading_deg,
        movement_state,
        nearest_poi_id,
        dwell_time_sec,
        ping_sequence_number,
        prev_observed_at,

        -- Temporal interval between pings
        DATEDIFF('SECOND', prev_observed_at, observed_at) AS time_since_prev_ping_sec,

        -- Spatial distance between consecutive points in meters using Snowflake ST_DISTANCE
        -- Constructed with strict Longitude-first parameter ordering: ST_MAKEPOINT(Long, Lat)
        CASE
            WHEN prev_longitude IS NOT NULL AND prev_latitude IS NOT NULL
                THEN ST_DISTANCE(ST_MAKEPOINT(prev_longitude, prev_latitude), location_geo)
            ELSE 0.0
        END AS step_distance_meters
    FROM windowed_trajectory
)

SELECT
    device_id,
    observed_at,
    observation_date,
    observation_hour,
    latitude,
    longitude,
    location_geo,
    horizontal_accuracy_m,
    reported_speed_mps,
    step_distance_meters,
    time_since_prev_ping_sec,
    -- Kinematic speed derived from spatial distance / elapsed time
    CASE
        WHEN time_since_prev_ping_sec > 0 THEN ROUND(step_distance_meters / time_since_prev_ping_sec, 2)
        ELSE 0.0
    END AS calculated_speed_mps,
    heading_deg,
    movement_state,
    nearest_poi_id,
    dwell_time_sec,
    ping_sequence_number,
    -- Flag unexpected jumps (> 45 m/s)
    CASE
        WHEN time_since_prev_ping_sec > 0 AND (step_distance_meters / time_since_prev_ping_sec) > 45.0 THEN TRUE
        ELSE FALSE
    END AS is_kinematic_anomaly
FROM calculated_metrics
