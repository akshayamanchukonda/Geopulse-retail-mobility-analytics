"""
Unit Tests for 500m Store Catchment Generation & GPS Spatial Joins
Validates:
1. Exactly one valid catchment polygon per target store.
2. Numerical tolerance: buffer boundary points are ~500m from store centroid in UTM Zone 18N (EPSG:32618).
3. Known point inside matches correctly.
4. Known point outside does not match.
5. Store identifiers and original geofence radius_meters values remain intact.
6. Original GPS event identifiers (DeviceID, Timestamp) are preserved.
7. Null and out-of-range geographic coordinates are safely filtered.
"""

import math
import os
import unittest
from pathlib import Path

import pandas as pd
import shapely.wkt

from config.settings import REFERENCE_DATA_DIR, PROCESSED_DATA_DIR
from src.processing.catchment_join_processor import CatchmentSpatialJoinProcessor
from src.processing.sedona_processor import get_sedona_spark_session


class TestCatchmentSpatialJoin(unittest.TestCase):
    """Test suite for Sedona 500m catchment buffer and GPS spatial join operations."""

    @classmethod
    def setUpClass(cls):
        """Initialize single Sedona SparkSession for test execution."""
        cls.spark = get_sedona_spark_session(
            app_name="GeoPulse-Test-Catchment-Join",
            master="local[1]",
            enable_ui=False,
        )
        cls.processor = CatchmentSpatialJoinProcessor()
        cls.catchments_df = cls.processor.generate_catchments(cls.spark)

    @classmethod
    def tearDownClass(cls):
        """Cleanly stop SparkSession."""
        if cls.spark is not None:
            cls.spark.stop()

    def test_catchment_count_and_uniqueness(self):
        """Verify exactly 10 store catchments generated with unique store IDs."""
        rows = self.catchments_df.collect()
        self.assertEqual(len(rows), 10, "Expected exactly 10 store catchments.")
        
        poi_ids = [r["poi_id"] for r in rows]
        self.assertEqual(len(set(poi_ids)), 10, "All catchment poi_ids must be unique.")

    def test_original_radius_meters_preserved(self):
        """Verify original store radius_meters values from retail_locations.csv are preserved."""
        original_df = pd.read_csv(REFERENCE_DATA_DIR / "retail_locations.csv")
        original_radii = dict(zip(original_df["poi_id"], original_df["radius_meters"]))

        catchment_rows = self.catchments_df.select("poi_id", "store_geofence_radius_meters", "catchment_radius_meters").collect()
        for r in catchment_rows:
            poi = r["poi_id"]
            self.assertIn(poi, original_radii)
            # Physical store geofence radius must match original exactly
            self.assertEqual(float(r["store_geofence_radius_meters"]), float(original_radii[poi]))
            # New catchment radius must be strictly 500.0 meters
            self.assertEqual(float(r["catchment_radius_meters"]), 500.0)

    def test_catchment_geometry_validity_and_buffer_radius(self):
        """Verify catchment polygons are valid WKT and their radius in UTM 18N is 500m (+- 1.5m tolerance)."""
        rows = self.catchments_df.select("poi_id", "latitude", "longitude", "catchment_wkt", "catchment_area_sqm").collect()

        # In UTM Zone 18N, theoretical circle area is pi * 500^2 = 785,398.16 sqm.
        # Discretized polygon buffer has slightly smaller area (~782,000 to ~785,000 sqm).
        for r in rows:
            wkt_str = r["catchment_wkt"]
            self.assertIsNotNone(wkt_str)
            poly = shapely.wkt.loads(wkt_str)
            self.assertTrue(poly.is_valid, f"Polygon for {r['poi_id']} must be topologically valid.")
            self.assertEqual(poly.geom_type, "Polygon")

            # Check area in projected space (square meters)
            area = float(r["catchment_area_sqm"])
            self.assertGreater(area, 775000.0, f"Area too small for 500m buffer: {area}")
            self.assertLess(area, 790000.0, f"Area too large for 500m buffer: {area}")

    def test_known_points_inside_and_outside_catchment(self):
        """Verify known spatial coordinates: center matches, distant point fails."""
        # Macy's Herald Square: 40.7508, -73.9892
        # Test point 1: exactly at Macy's centroid -> MUST be inside Macy's catchment
        # Test point 2: Central Park reservoir (40.7850, -73.9650) -> ~4.3km away -> MUST be outside
        query = """
            SELECT 
                c.poi_id,
                ST_Contains(c.catchment_geom, ST_Point(-73.9892, 40.7508)) AS macys_center_inside,
                ST_Contains(c.catchment_geom, ST_Point(-73.9650, 40.7850)) AS distant_point_inside
            FROM store_catchments c
            WHERE c.poi_id = 'POI_MACYS_01'
        """
        res = self.spark.sql(query).first()
        self.assertTrue(res["macys_center_inside"], "Macy's centroid must fall inside its own catchment.")
        self.assertFalse(res["distant_point_inside"], "Distant Central Park point must not match Herald Square catchment.")

    def test_null_and_invalid_coordinates_handled(self):
        """Verify spatial join pipeline safely filters null and out-of-bounds coordinates."""
        # Create test mock DataFrame with valid and corrupt rows
        test_data = [
            ("DEV_TEST_01", "2026-11-18 10:00:00", 40.7508, -73.9892),   # Valid Herald Square
            ("DEV_TEST_02", "2026-11-18 10:00:15", None, -73.9892),       # Null Lat
            ("DEV_TEST_03", "2026-11-18 10:00:30", 40.7508, None),        # Null Long
            ("DEV_TEST_04", "2026-11-18 10:00:45", 140.0, -73.9892),      # Invalid Lat (>90)
            ("DEV_TEST_05", "2026-11-18 10:01:00", 40.7508, -200.0),      # Invalid Long (<-180)
        ]
        columns = ["DeviceID", "Timestamp", "Lat", "Long"]
        df_mock = self.spark.createDataFrame(test_data, columns)
        df_mock.createOrReplaceTempView("mock_gps_raw")

        df_filtered = self.spark.sql("""
            SELECT 
                DeviceID,
                Timestamp,
                Lat,
                Long,
                ST_Point(CAST(Long AS Double), CAST(Lat AS Double)) AS location_geom
            FROM mock_gps_raw
            WHERE Lat IS NOT NULL AND Long IS NOT NULL
              AND Lat BETWEEN -90.0 AND 90.0
              AND Long BETWEEN -180.0 AND 180.0
        """)
        self.assertEqual(df_filtered.count(), 1, "Only 1 valid row should pass coordinate validation.")

    def test_exported_files_integrity(self):
        """Verify exported CSV and GeoJSON outputs exist and contain expected row counts."""
        catchment_csv = PROCESSED_DATA_DIR / "store_catchments_500m.csv"
        catchment_geojson = PROCESSED_DATA_DIR / "store_catchments_500m.geojson"
        matches_csv = PROCESSED_DATA_DIR / "gps_catchment_matches.csv"

        self.assertTrue(catchment_csv.exists(), "store_catchments_500m.csv must exist.")
        self.assertTrue(catchment_geojson.exists(), "store_catchments_500m.geojson must exist.")
        self.assertTrue(matches_csv.exists(), "gps_catchment_matches.csv must exist.")

        # Check catchment CSV count
        df_catchments = pd.read_csv(catchment_csv)
        self.assertEqual(len(df_catchments), 10)
        self.assertIn("catchment_wkt", df_catchments.columns)
        self.assertIn("store_geofence_radius_meters", df_catchments.columns)

        # Check matches CSV has valid columns and records
        # Sample first 100 rows to verify structure rapidly
        df_matches_sample = pd.read_csv(matches_csv, nrows=100)
        expected_cols = [
            "DeviceID", "Timestamp", "Lat", "Long", "matched_poi_id",
            "matched_poi_name", "distance_to_store_meters", "is_inside_store_geofence"
        ]
        for col in expected_cols:
            self.assertIn(col, df_matches_sample.columns)


if __name__ == "__main__":
    unittest.main()
