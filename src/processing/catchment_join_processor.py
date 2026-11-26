"""
GeoPulse Spatial Analytics Pipeline — Week 2, Day 2
500m Retail Catchment Generation and Distributed GPS Spatial Joins.

Methodology:
1. Projects retail store centroids from WGS84 (EPSG:4326) into UTM Zone 18N (EPSG:32618).
2. Generates exact 500-metre radial catchment buffer polygons in metric space.
3. Reprojects catchment geometries back to EPSG:4326 for spatial joining and mapping.
4. Performs distributed Point-in-Polygon (PIP) spatial joins with GPS telemetry using ST_Contains.
5. Computes exact Euclidean distance (meters) to store centroid and identifies physical geofence hits.
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, Any, Optional, List

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import PROCESSED_DATA_DIR, REFERENCE_DATA_DIR, RAW_DATA_DIR
from src.processing.sedona_processor import get_sedona_spark_session
from src.utils.logger import get_logger

logger = get_logger("catchment_join_processor")

# Default Target Coordinate Reference Systems
SRC_CRS = "EPSG:4326"        # Geographic WGS84 decimal degrees
PROJECTED_CRS = "EPSG:32618"  # WGS 84 / UTM Zone 18N (Meters, conformal for NYC)
CATCHMENT_RADIUS_METERS = 500.0


class CatchmentSpatialJoinProcessor:
    """
    Executes 500m store catchment generation and GPS spatial joins using Apache Sedona.
    """

    def __init__(
        self,
        stores_csv_path: Optional[Path] = None,
        gps_csv_path: Optional[Path] = None,
        output_dir: Optional[Path] = None,
        catchment_radius_m: float = CATCHMENT_RADIUS_METERS,
        output_filename: str = "gps_catchment_matches.csv",
    ):
        self.stores_csv_path = Path(stores_csv_path or (REFERENCE_DATA_DIR / "retail_locations.csv"))
        
        # Prefer cleaned telemetry if present, fallback to raw standard telemetry
        cleaned_path = PROCESSED_DATA_DIR / "cleaned_gps_telemetry.csv"
        raw_path = RAW_DATA_DIR / "gps_telemetry_standard.csv"
        default_gps = cleaned_path if cleaned_path.exists() else raw_path
        self.gps_csv_path = Path(gps_csv_path or default_gps)
        
        self.output_dir = Path(output_dir or PROCESSED_DATA_DIR)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.catchment_radius_m = float(catchment_radius_m)
        self.output_filename = output_filename

    def generate_catchments(self, spark: Any) -> Any:
        """
        Loads retail locations and computes 500m geodesic buffers in UTM Zone 18N (EPSG:32618).
        Returns a Sedona DataFrame containing store attributes and catchment geometries.
        """
        logger.info(f"Loading target store locations from: {self.stores_csv_path}")
        stores_raw = spark.read.option("header", "true").option("inferSchema", "true").csv(str(self.stores_csv_path))
        stores_raw.createOrReplaceTempView("stores_raw")

        # Project to UTM 18N (meters) -> ST_Buffer(500m) -> Project back to EPSG:4326
        catchment_sql = f"""
            SELECT 
                poi_id,
                poi_name,
                category,
                CAST(latitude AS Double) AS latitude,
                CAST(longitude AS Double) AS longitude,
                CAST(radius_meters AS Double) AS store_geofence_radius_meters,
                {self.catchment_radius_m} AS catchment_radius_meters,
                floor_levels,
                base_dwell_min_minutes,
                base_dwell_max_minutes,
                visit_probability,
                ST_Point(CAST(longitude AS Double), CAST(latitude AS Double)) AS store_geom,
                ST_Transform(
                    ST_Buffer(
                        ST_Transform(
                            ST_Point(CAST(longitude AS Double), CAST(latitude AS Double)),
                            '{SRC_CRS}',
                            '{PROJECTED_CRS}'
                        ),
                        {self.catchment_radius_m}
                    ),
                    '{PROJECTED_CRS}',
                    '{SRC_CRS}'
                ) AS catchment_geom,
                ST_AsText(
                    ST_Transform(
                        ST_Buffer(
                            ST_Transform(
                                ST_Point(CAST(longitude AS Double), CAST(latitude AS Double)),
                                '{SRC_CRS}',
                                '{PROJECTED_CRS}'
                            ),
                            {self.catchment_radius_m}
                        ),
                        '{PROJECTED_CRS}',
                        '{SRC_CRS}'
                    )
                ) AS catchment_wkt,
                ROUND(
                    ST_Area(
                        ST_Buffer(
                            ST_Transform(
                                ST_Point(CAST(longitude AS Double), CAST(latitude AS Double)),
                                '{SRC_CRS}',
                                '{PROJECTED_CRS}'
                            ),
                            {self.catchment_radius_m}
                        )
                    ),
                    2
                ) AS catchment_area_sqm
            FROM stores_raw
            WHERE latitude IS NOT NULL AND longitude IS NOT NULL
        """
        catchments_df = spark.sql(catchment_sql)
        catchments_df.createOrReplaceTempView("store_catchments")
        store_count = catchments_df.count()
        logger.info(f"Generated {store_count} store catchments ({self.catchment_radius_m}m radius).")
        return catchments_df

    def perform_spatial_join(self, spark: Any, catchments_df: Any) -> Any:
        """
        Executes distributed Point-in-Polygon (PIP) join between GPS points and 500m store catchments.
        Calculates exact metric distance to store centroid and flags micro store geofence entries.
        """
        logger.info(f"Loading GPS telemetry from: {self.gps_csv_path}")
        gps_raw = spark.read.option("header", "true").option("inferSchema", "true").csv(str(self.gps_csv_path))
        gps_raw.createOrReplaceTempView("gps_raw")

        # Check available columns in telemetry
        available_cols = gps_raw.columns
        calc_speed_expr = "CAST(CalculatedSpeed_mps AS Double)" if "CalculatedSpeed_mps" in available_cols else "CAST(Speed_mps AS Double)"
        step_dist_expr = "CAST(StepDistanceMeters AS Double)" if "StepDistanceMeters" in available_cols else "CAST(0.0 AS Double)"
        ping_seq_expr = "CAST(PingSequence AS Integer)" if "PingSequence" in available_cols else "ROW_NUMBER() OVER (PARTITION BY DeviceID ORDER BY Timestamp)"

        gps_filter_sql = f"""
            SELECT 
                DeviceID,
                Timestamp,
                CAST(Lat AS Double) AS Lat,
                CAST(Long AS Double) AS Long,
                CAST(HorizontalAccuracy AS Double) AS HorizontalAccuracy,
                CAST(Speed_mps AS Double) AS Speed_mps,
                {calc_speed_expr} AS CalculatedSpeed_mps,
                {step_dist_expr} AS StepDistanceMeters,
                MovementState,
                NearestPOI,
                CAST(DwellTimeSec AS Integer) AS DwellTimeSec,
                {ping_seq_expr} AS PingSequence,
                ST_Point(CAST(Long AS Double), CAST(Lat AS Double)) AS location_geom
            FROM gps_raw
            WHERE Lat IS NOT NULL AND Long IS NOT NULL
              AND Lat BETWEEN -90.0 AND 90.0
              AND Long BETWEEN -180.0 AND 180.0
        """
        gps_points = spark.sql(gps_filter_sql)
        gps_points.createOrReplaceTempView("gps_points")
        total_pings = gps_points.count()
        logger.info(f"Loaded {total_pings} valid GPS points for spatial join.")

        # Spatial Join via ST_Contains on catchment polygon and device point
        join_sql = f"""
            SELECT 
                g.DeviceID,
                g.Timestamp,
                g.Lat,
                g.Long,
                g.HorizontalAccuracy,
                g.Speed_mps,
                g.CalculatedSpeed_mps,
                g.StepDistanceMeters,
                g.MovementState,
                g.NearestPOI,
                g.DwellTimeSec,
                g.PingSequence,
                c.poi_id AS matched_poi_id,
                c.poi_name AS matched_poi_name,
                c.category AS matched_poi_category,
                c.store_geofence_radius_meters,
                c.catchment_radius_meters,
                ROUND(
                    ST_Distance(
                        ST_Transform(g.location_geom, '{SRC_CRS}', '{PROJECTED_CRS}'),
                        ST_Transform(c.store_geom, '{SRC_CRS}', '{PROJECTED_CRS}')
                    ),
                    2
                ) AS distance_to_store_meters,
                CASE 
                    WHEN ST_Distance(
                        ST_Transform(g.location_geom, '{SRC_CRS}', '{PROJECTED_CRS}'),
                        ST_Transform(c.store_geom, '{SRC_CRS}', '{PROJECTED_CRS}')
                    ) <= c.store_geofence_radius_meters 
                    THEN true 
                    ELSE false 
                END AS is_inside_store_geofence
            FROM gps_points g
            INNER JOIN store_catchments c
                ON ST_Contains(c.catchment_geom, g.location_geom)
        """
        joined_df = spark.sql(join_sql)
        return joined_df

    def export_catchments_csv(self, catchments_df: Any) -> Path:
        """Exports 500m catchment polygons with store metadata to CSV."""
        output_csv = self.output_dir / "store_catchments_500m.csv"
        cols_to_export = [
            "poi_id", "poi_name", "category", "latitude", "longitude",
            "store_geofence_radius_meters", "catchment_radius_meters",
            "catchment_area_sqm", "catchment_wkt"
        ]
        pdf = catchments_df.select(*cols_to_export).toPandas()
        pdf.to_csv(output_csv, index=False, encoding="utf-8")
        logger.info(f"Exported {len(pdf)} store catchments to CSV: {output_csv}")
        return output_csv

    def export_catchments_geojson(self, catchments_df: Any) -> Path:
        """Exports 500m catchment polygons to standard GeoJSON FeatureCollection."""
        import shapely.wkt
        output_geojson = self.output_dir / "store_catchments_500m.geojson"

        cols = [
            "poi_id", "poi_name", "category", "latitude", "longitude",
            "store_geofence_radius_meters", "catchment_radius_meters",
            "catchment_area_sqm", "catchment_wkt"
        ]
        rows = [r.asDict() for r in catchments_df.select(*cols).collect()]

        features = []
        for r in rows:
            geom = shapely.wkt.loads(r["catchment_wkt"])
            feature = {
                "type": "Feature",
                "geometry": geom.__geo_interface__,
                "properties": {
                    "poi_id": str(r["poi_id"]),
                    "poi_name": str(r["poi_name"]),
                    "category": str(r["category"]),
                    "latitude": float(r["latitude"]) if r["latitude"] is not None else None,
                    "longitude": float(r["longitude"]) if r["longitude"] is not None else None,
                    "store_geofence_radius_meters": float(r["store_geofence_radius_meters"]) if r["store_geofence_radius_meters"] is not None else 0.0,
                    "catchment_radius_meters": float(r["catchment_radius_meters"]),
                    "catchment_area_sqm": float(r["catchment_area_sqm"]) if r["catchment_area_sqm"] is not None else 0.0,
                }
            }
            features.append(feature)

        geojson_doc = {
            "type": "FeatureCollection",
            "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
            "features": features
        }

        with open(output_geojson, "w", encoding="utf-8") as f:
            json.dump(geojson_doc, f, indent=2)

        logger.info(f"Exported {len(features)} store catchments to GeoJSON: {output_geojson}")
        return output_geojson

    def export_spatial_matches(self, joined_df: Any, output_filename: Optional[str] = None) -> Dict[str, str]:
        """
        Exports GPS-to-store catchment spatial join results to CSV and Parquet.
        Avoids Hadoop Windows committer issues by streaming via PySpark local iterator / Pandas.
        """
        target_name = output_filename or getattr(self, "output_filename", "gps_catchment_matches.csv")
        output_csv = self.output_dir / target_name
        parquet_name = target_name.replace(".csv", ".parquet")
        output_parquet = self.output_dir / parquet_name

        cols_to_export = [
            "DeviceID", "Timestamp", "Lat", "Long", "HorizontalAccuracy",
            "Speed_mps", "CalculatedSpeed_mps", "StepDistanceMeters",
            "MovementState", "NearestPOI", "DwellTimeSec", "PingSequence",
            "matched_poi_id", "matched_poi_name", "matched_poi_category",
            "store_geofence_radius_meters", "catchment_radius_meters",
            "distance_to_store_meters", "is_inside_store_geofence"
        ]
        df_selected = joined_df.select(*cols_to_export)

        # Convert to Pandas for safe, portable multi-format export
        pdf = df_selected.toPandas()
        pdf.to_csv(output_csv, index=False, encoding="utf-8")
        logger.info(f"Exported {len(pdf)} spatial matches to CSV: {output_csv}")

        try:
            pdf.to_parquet(output_parquet, index=False, engine="pyarrow")
            logger.info(f"Exported spatial matches to Parquet: {output_parquet}")
            parquet_status = str(output_parquet)
        except Exception as e:
            logger.warning(f"Could not export Parquet format ({e}); CSV output is preserved.")
            parquet_status = "None"

        return {
            "csv_path": str(output_csv),
            "parquet_path": parquet_status,
            "total_match_records": len(pdf),
        }

    def execute_pipeline(self) -> Dict[str, Any]:
        """Executes full Day 2 catchment generation and spatial join workflow."""
        start_time = time.time()
        spark = get_sedona_spark_session(app_name="GeoPulse-Catchment-Join-Pipeline")

        try:
            # 1. Catchments
            catchments_df = self.generate_catchments(spark)
            catchment_csv = self.export_catchments_csv(catchments_df)
            catchment_geojson = self.export_catchments_geojson(catchments_df)

            # 2. Spatial Join
            joined_df = self.perform_spatial_join(spark, catchments_df)
            export_stats = self.export_spatial_matches(joined_df)

            # 3. Aggregate Summary Statistics
            joined_df.createOrReplaceTempView("spatial_matches")
            store_stats = spark.sql("""
                SELECT 
                    matched_poi_id,
                    matched_poi_name,
                    COUNT(*) AS match_count,
                    COUNT(DISTINCT DeviceID) AS unique_devices,
                    ROUND(AVG(distance_to_store_meters), 2) AS avg_distance_m,
                    MIN(distance_to_store_meters) AS min_distance_m,
                    MAX(distance_to_store_meters) AS max_distance_m,
                    SUM(CASE WHEN is_inside_store_geofence THEN 1 ELSE 0 END) AS geofence_hits
                FROM spatial_matches
                GROUP BY matched_poi_id, matched_poi_name
                ORDER BY match_count DESC
            """).toPandas().to_dict(orient="records")

            elapsed_sec = round(time.time() - start_time, 2)

            summary = {
                "status": "SUCCESS",
                "execution_time_seconds": elapsed_sec,
                "projected_crs": PROJECTED_CRS,
                "catchment_radius_meters": self.catchment_radius_m,
                "stores_processed": catchments_df.count(),
                "catchment_csv_path": str(catchment_csv),
                "catchment_geojson_path": str(catchment_geojson),
                "total_spatial_matches": export_stats["total_match_records"],
                "matches_csv_path": export_stats["csv_path"],
                "matches_parquet_path": export_stats["parquet_path"],
                "store_summary": store_stats,
            }
            return summary

        finally:
            spark.stop()


def main():
    processor = CatchmentSpatialJoinProcessor()
    summary = processor.execute_pipeline()

    print("\n" + "=" * 70)
    print("GEOPULSE 500M CATCHMENT & GPS SPATIAL JOIN SUMMARY")
    print("=" * 70)
    print(f"  Status                  : {summary['status']}")
    print(f"  Execution Time          : {summary['execution_time_seconds']}s")
    print(f"  Projected CRS           : {summary['projected_crs']}")
    print(f"  Catchment Radius        : {summary['catchment_radius_meters']}m")
    print(f"  Stores Processed        : {summary['stores_processed']}")
    print(f"  Total Spatial Matches   : {summary['total_spatial_matches']:,}")
    print(f"  Catchments CSV Output   : {summary['catchment_csv_path']}")
    print(f"  Catchments GeoJSON      : {summary['catchment_geojson_path']}")
    print(f"  Matches CSV Output      : {summary['matches_csv_path']}")
    print(f"  Matches Parquet Output  : {summary['matches_parquet_path']}")
    print("-" * 70)
    print(f"  {'Store Name':<38} | {'Matches':<8} | {'Avg Dist':<9} | {'Geofence Hits'}")
    print("-" * 70)
    for s in summary["store_summary"]:
        print(f"  {s['matched_poi_name']:<38} | {s['match_count']:<8} | {s['avg_distance_m']:<7}m | {s['geofence_hits']}")
    print("=" * 70 + "\n")


if __name__ == "__main__":
    main()
