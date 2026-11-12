"""
Unit Tests for Geospatial Calculations and Distance Utilities
"""

import math
import unittest
from src.utils.geo_utils import (
    haversine_distance_meters,
    calculate_bearing,
    destination_point,
    is_valid_coordinate,
    calculate_speed_mps,
)


class TestGeoUtils(unittest.TestCase):
    """Test suite for geodesic math and spatial validation."""

    def test_haversine_distance_same_point(self):
        dist = haversine_distance_meters(40.7505, -73.9880, 40.7505, -73.9880)
        self.assertAlmostEqual(dist, 0.0, places=4)

    def test_haversine_distance_known_baseline(self):
        # Distance between Herald Square (40.7505, -73.9880) and Times Square (40.7580, -73.9855)
        # Expected distance is ~860 - 890 meters
        dist = haversine_distance_meters(40.7505, -73.9880, 40.7580, -73.9855)
        self.assertGreater(dist, 800.0)
        self.assertLess(dist, 950.0)

    def test_calculate_bearing_cardinal_directions(self):
        # Due North
        bearing_north = calculate_bearing(0.0, 0.0, 1.0, 0.0)
        self.assertAlmostEqual(bearing_north, 0.0, delta=1.0)

        # Due East
        bearing_east = calculate_bearing(0.0, 0.0, 0.0, 1.0)
        self.assertAlmostEqual(bearing_east, 90.0, delta=1.0)

        # Due South
        bearing_south = calculate_bearing(1.0, 0.0, 0.0, 0.0)
        self.assertAlmostEqual(bearing_south, 180.0, delta=1.0)

    def test_destination_point(self):
        lat1, lon1 = 40.7505, -73.9880
        dist_m = 500.0
        lat2, lon2 = destination_point(lat1, lon1, bearing_deg=90.0, distance_meters=dist_m)

        # Check distance between original and destination
        measured_dist = haversine_distance_meters(lat1, lon1, lat2, lon2)
        self.assertAlmostEqual(measured_dist, dist_m, delta=1.0)

    def test_is_valid_coordinate(self):
        self.assertTrue(is_valid_coordinate(40.7505, -73.9880))
        self.assertTrue(is_valid_coordinate(0.0, 0.0))
        self.assertTrue(is_valid_coordinate(90.0, 180.0))
        self.assertTrue(is_valid_coordinate(-90.0, -180.0))

        # Invalid coordinates
        self.assertFalse(is_valid_coordinate(91.0, 0.0))
        self.assertFalse(is_valid_coordinate(-95.0, 0.0))
        self.assertFalse(is_valid_coordinate(0.0, 185.0))
        self.assertFalse(is_valid_coordinate(0.0, -185.0))
        self.assertFalse(is_valid_coordinate(float("nan"), 0.0))
        self.assertFalse(is_valid_coordinate(None, 0.0))

    def test_calculate_speed_mps(self):
        lat1, lon1 = 40.7505, -73.9880
        lat2, lon2 = destination_point(lat1, lon1, bearing_deg=0.0, distance_meters=100.0)
        speed = calculate_speed_mps(lat1, lon1, 1000.0, lat2, lon2, 1050.0)
        self.assertAlmostEqual(speed, 2.0, delta=0.1)


if __name__ == "__main__":
    unittest.main()
