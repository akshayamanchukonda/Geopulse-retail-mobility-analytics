"""
Unit Tests for Apache Sedona Geospatial Environment Verification
Validates Java 11 runtime configuration, SparkSession initialization,
Sedona spatial SQL registrations, and ST_Point / ST_AsText geometry queries.
"""

import unittest
from src.processing.sedona_processor import (
    configure_java_runtime,
    get_sedona_spark_session,
    verify_sedona_spatial_engine,
)


class TestSedonaEnvironment(unittest.TestCase):
    """Test suite for Apache Sedona spatial processing runtime."""

    @classmethod
    def setUpClass(cls):
        """Initialize Sedona SparkSession once for the test suite."""
        configure_java_runtime()
        cls.spark = get_sedona_spark_session(
            app_name="GeoPulse-Test-Sedona-Environment",
            master="local[1]",
            enable_ui=False,
        )

    @classmethod
    def tearDownClass(cls):
        """Cleanly stop SparkSession after tests complete."""
        if cls.spark is not None:
            cls.spark.stop()

    def test_sedona_point_and_distance_evaluation(self):
        """Verify ST_Point, ST_AsText, and Euclidean metric distance calculations."""
        results = verify_sedona_spatial_engine(self.spark)

        self.assertEqual(results["status"], "PASSED")
        self.assertEqual(results["st_point_wkt"], "POINT (1 2)")
        self.assertAlmostEqual(results["st_distance_euclidean"], 5.0, places=5)
        self.assertEqual(results["spark_version"], "3.5.1")

    def test_sedona_polygon_contains_predicate(self):
        """Verify Point-in-Polygon spatial evaluation via ST_Contains on Herald Square coordinates."""
        # Herald Square Macy's centroid: 40.7508, -73.9892
        # Define bounding box around Herald Square: (-73.991, 40.749) to (-73.987, 40.752)
        query = """
            SELECT ST_Contains(
                ST_PolygonFromEnvelope(-73.9910, 40.7490, -73.9870, 40.7520),
                ST_Point(-73.9892, 40.7508)
            ) AS is_inside
        """
        df = self.spark.sql(query)
        is_inside = df.first()["is_inside"]
        self.assertTrue(is_inside, "Expected Macy's coordinates to fall inside Herald Square boundary polygon.")


if __name__ == "__main__":
    unittest.main()
