"""
Geospatial Calculations & Distance Utilities
Implements geodesic, Haversine, bearing, and validation algorithms in standard Python.
Zero external dependencies required.
"""

import math
from typing import Tuple

# WGS-84 Earth equatorial radius in meters
EARTH_RADIUS_METERS = 6371008.8


def haversine_distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate the great-circle distance between two points on Earth using Haversine formula.

    Args:
        lat1, lon1: Latitude and longitude of start point (degrees)
        lat2, lon2: Latitude and longitude of end point (degrees)

    Returns:
        Distance in meters
    """
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2.0) ** 2
    )
    # Clamp to [-1.0, 1.0] to guard against floating-point precision error
    a = min(1.0, max(0.0, a))
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))

    return EARTH_RADIUS_METERS * c


def calculate_bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate the initial forward azimuth (bearing) from point 1 to point 2 in degrees.
    Bearing is normalized to [0, 360).

    Args:
        lat1, lon1: Origin coordinates (degrees)
        lat2, lon2: Target coordinates (degrees)

    Returns:
        Bearing in degrees from true North (0.0 to 359.999...)
    """
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_lambda = math.radians(lon2 - lon1)

    y = math.sin(delta_lambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(delta_lambda)

    bearing_rad = math.atan2(y, x)
    bearing_deg = (math.degrees(bearing_rad) + 360.0) % 360.0

    return bearing_deg


def destination_point(
    lat: float, lon: float, bearing_deg: float, distance_meters: float
) -> Tuple[float, float]:
    """
    Calculate the destination coordinate starting from (lat, lon) traveling distance_meters
    along the given bearing_deg.

    Args:
        lat, lon: Origin coordinates (degrees)
        bearing_deg: Forward bearing in degrees (0 = North, 90 = East, etc.)
        distance_meters: Distance to travel in meters

    Returns:
        Tuple of (new_latitude, new_longitude) in degrees
    """
    angular_distance = distance_meters / EARTH_RADIUS_METERS
    bearing_rad = math.radians(bearing_deg)

    phi1 = math.radians(lat)
    lambda1 = math.radians(lon)

    phi2 = math.asin(
        math.sin(phi1) * math.cos(angular_distance)
        + math.cos(phi1) * math.sin(angular_distance) * math.cos(bearing_rad)
    )

    lambda2 = lambda1 + math.atan2(
        math.sin(bearing_rad) * math.sin(angular_distance) * math.cos(phi1),
        math.cos(angular_distance) - math.sin(phi1) * math.sin(phi2),
    )

    # Normalize longitude to [-180, 180]
    lambda2_deg = (math.degrees(lambda2) + 540.0) % 360.0 - 180.0

    return math.degrees(phi2), lambda2_deg


def is_valid_coordinate(lat: float, lon: float) -> bool:
    """
    Check if latitude and longitude are within standard WGS-84 ranges.
    Latitude: [-90.0, 90.0]
    Longitude: [-180.0, 180.0]
    """
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        return False
    if math.isnan(lat) or math.isnan(lon) or math.isinf(lat) or math.isinf(lon):
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0


def is_within_bounding_box(
    lat: float,
    lon: float,
    min_lat: float,
    max_lat: float,
    min_lon: float,
    max_lon: float,
) -> bool:
    """
    Check if a coordinate falls within an axis-aligned bounding box.
    """
    if not is_valid_coordinate(lat, lon):
        return False
    return min_lat <= lat <= max_lat and min_lon <= lon <= max_lon


def calculate_speed_mps(
    lat1: float,
    lon1: float,
    t1_epoch_seconds: float,
    lat2: float,
    lon2: float,
    t2_epoch_seconds: float,
) -> float:
    """
    Calculate average speed in meters per second between two time-stamped coordinates.

    Args:
        lat1, lon1: Origin coordinates
        t1_epoch_seconds: Epoch timestamp at origin
        lat2, lon2: Destination coordinates
        t2_epoch_seconds: Epoch timestamp at destination

    Returns:
        Speed in meters per second (mps)
    """
    dt = abs(t2_epoch_seconds - t1_epoch_seconds)
    if dt <= 0:
        return 0.0

    dist = haversine_distance_meters(lat1, lon1, lat2, lon2)
    return dist / dt
