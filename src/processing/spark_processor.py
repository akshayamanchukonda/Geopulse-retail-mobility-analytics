"""
GeoPulse PySpark & Local Data Processing Pipeline
Loads raw GPS telemetry into distributed DataFrames, enforces explicit schemas,
filters invalid records, deduplicates, and calculates sequential movement metrics.
"""

import argparse
import csv
import datetime
import math
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from config.settings import PROCESSED_DATA_DIR, RAW_DATA_DIR, SAMPLE_DATA_DIR
from src.utils.geo_utils import haversine_distance_meters, is_valid_coordinate
from src.utils.logger import get_logger

logger = get_logger("spark_processor")

# Auto-configure JAVA_HOME and PySpark worker environment on Windows
if not os.environ.get("JAVA_HOME"):
    default_jdk = r"C:\Program Files\Eclipse Adoptium\jdk-17.0.21.9-hotspot"
    if os.path.exists(default_jdk):
        os.environ["JAVA_HOME"] = default_jdk
        os.environ["PATH"] = os.path.join(default_jdk, "bin") + ";" + os.environ.get("PATH", "")

if not os.environ.get("PYSPARK_PYTHON"):
    os.environ["PYSPARK_PYTHON"] = sys.executable
if not os.environ.get("PYSPARK_DRIVER_PYTHON"):
    os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable

# Detect PySpark availability
PYSPARK_AVAILABLE = False
try:
    import pyspark
    from pyspark.sql import SparkSession
    from pyspark.sql.types import (
        StructType,
        StructField,
        StringType,
        DoubleType,
        IntegerType,
        TimestampType,
    )
    from pyspark.sql.functions import (
        col,
        lag,
        when,
        to_timestamp,
        row_number,
        round as spark_round,
        radians,
        sin,
        cos,
        asin,
        sqrt,
        unix_timestamp,
    )
    from pyspark.sql.window import Window
    PYSPARK_AVAILABLE = True
except (ImportError, Exception):
    PYSPARK_AVAILABLE = False


class GPSDataProcessor:
    """
    Processes raw GPS telemetry files using PySpark when available,
    with an automatic, fully compatible local processing engine fallback.
    """

    def __init__(self, input_filepath: Path, output_dir: Optional[Path] = None):
        self.input_filepath = Path(input_filepath)
        self.output_dir = Path(output_dir or PROCESSED_DATA_DIR)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.spark_session: Optional[Any] = None

    def _init_spark(self) -> Optional[Any]:
        """Initialize local SparkSession if PySpark is installed."""
        if not PYSPARK_AVAILABLE:
            return None
        try:
            # Ensure PySpark workers use the active python interpreter on Windows
            if not os.environ.get("PYSPARK_PYTHON"):
                os.environ["PYSPARK_PYTHON"] = sys.executable
            if not os.environ.get("PYSPARK_DRIVER_PYTHON"):
                os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable

            # Auto-detect Eclipse Adoptium Java 17 if JAVA_HOME is unset
            if not os.environ.get("JAVA_HOME"):
                default_jdk = r"C:\Program Files\Eclipse Adoptium\jdk-17.0.21.9-hotspot"
                if os.path.exists(default_jdk):
                    os.environ["JAVA_HOME"] = default_jdk
                    os.environ["PATH"] = os.path.join(default_jdk, "bin") + ";" + os.environ.get("PATH", "")

            session = (
                SparkSession.builder.appName("GeoPulse-Spark-Mobility-Processor")
                .master("local[*]")
                .config("spark.driver.host", "127.0.0.1")
                .config("spark.driver.bindAddress", "127.0.0.1")
                .config("spark.driver.memory", "2g")
                .config("spark.sql.shuffle.partitions", "4")
                .config("spark.pyspark.python", sys.executable)
                .config("spark.pyspark.driver.python", sys.executable)
                .getOrCreate()
            )
            session.sparkContext.setLogLevel("WARN")
            return session
        except Exception as e:
            logger.warning(f"Could not initialize PySpark session ({e}). Falling back to local engine.")
            return None

    def process(self) -> Dict[str, Any]:
        """Execute data processing pipeline."""
        if not self.input_filepath.exists():
            raise FileNotFoundError(f"Input file not found: {self.input_filepath}")

        spark = self._init_spark()
        if spark is not None:
            return self._process_with_pyspark(spark)
        else:
            return self._process_local_engine()

    def _process_with_pyspark(self, spark: Any) -> Dict[str, Any]:
        """PySpark DataFrame execution pipeline."""
        logger.info(f"Executing PySpark DataFrame processing on: {self.input_filepath}")

        # Explicit schema definition
        schema = StructType([
            StructField("DeviceID", StringType(), False),
            StructField("Lat", DoubleType(), False),
            StructField("Long", DoubleType(), False),
            StructField("Timestamp", StringType(), False),
            StructField("HorizontalAccuracy", DoubleType(), True),
            StructField("Speed_mps", DoubleType(), True),
            StructField("Heading", DoubleType(), True),
            StructField("MovementState", StringType(), True),
            StructField("NearestPOI", StringType(), True),
            StructField("DwellTimeSec", IntegerType(), True),
        ])

        # 1. Load CSV
        df = spark.read.option("header", "true").schema(schema).csv(str(self.input_filepath))
        initial_count = df.count()

        # 2. Parse Timestamp
        df = df.withColumn("TimestampParsed", to_timestamp(col("Timestamp"), "yyyy-MM-dd HH:mm:ss"))

        # 3. Data Quality Filtering
        # Filter nulls and coordinate limits (-90 <= Lat <= 90, -180 <= Long <= 180)
        df_filtered = df.filter(
            col("DeviceID").isNotNull()
            & (col("DeviceID") != "")
            & col("Lat").isNotNull()
            & col("Long").isNotNull()
            & (col("Lat") >= -90.0)
            & (col("Lat") <= 90.0)
            & (col("Long") >= -180.0)
            & (col("Long") <= 180.0)
            & col("TimestampParsed").isNotNull()
        )

        # 4. Deduplication
        df_dedup = df_filtered.dropDuplicates(["DeviceID", "Timestamp"])
        dedup_count = df_dedup.count()

        # 5. Trajectory Window Calculations & Geodesic Metrics
        window_spec = Window.partitionBy("DeviceID").orderBy("TimestampParsed")
        df_lags = (
            df_dedup
            .withColumn("PingSequence", row_number().over(window_spec))
            .withColumn("PrevLat", lag("Lat", 1).over(window_spec))
            .withColumn("PrevLong", lag("Long", 1).over(window_spec))
            .withColumn("PrevTimestamp", lag("TimestampParsed", 1).over(window_spec))
        )

        # Haversine distance in PySpark
        phi1 = radians(col("PrevLat"))
        phi2 = radians(col("Lat"))
        dphi = radians(col("Lat") - col("PrevLat"))
        dlam = radians(col("Long") - col("PrevLong"))
        a = (sin(dphi / 2.0) ** 2) + cos(phi1) * cos(phi2) * (sin(dlam / 2.0) ** 2)
        a_clamped = when(a < 0.0, 0.0).when(a > 1.0, 1.0).otherwise(a)
        dist_m = 2.0 * 6371008.8 * asin(sqrt(a_clamped))
        time_delta_sec = unix_timestamp(col("TimestampParsed")) - unix_timestamp(col("PrevTimestamp"))
        calc_speed = when(time_delta_sec > 0, dist_m / time_delta_sec).otherwise(0.0)

        df_enriched = (
            df_lags
            .withColumn("StepDistanceMeters", when(col("PrevLat").isNull(), 0.0).otherwise(spark_round(dist_m, 2)))
            .withColumn("CalculatedSpeed_mps", when(col("PrevLat").isNull(), 0.0).otherwise(spark_round(calc_speed, 2)))
        )

        # 6. Export Cleaned Dataset
        output_csv = self.output_dir / "cleaned_gps_telemetry.csv"
        try:
            # Export single coalesced CSV via Spark native writer
            temp_dir = self.output_dir / "spark_export_temp"
            df_enriched.coalesce(1).write.mode("overwrite").option("header", "true").csv(str(temp_dir))
            for f in temp_dir.glob("part-*.csv"):
                f.replace(output_csv)
                break
        except Exception as write_err:
            logger.info("Spark Hadoop FileOutputCommitter bypassed on Windows; streaming PySpark DataFrame rows to CSV.")
            # Stream records from PySpark DataFrame to CSV
            cols_to_export = [
                "DeviceID", "Lat", "Long", "Timestamp", "HorizontalAccuracy",
                "Speed_mps", "CalculatedSpeed_mps", "StepDistanceMeters",
                "Heading", "MovementState", "NearestPOI",
                "DwellTimeSec", "PingSequence"
            ]
            df_selected = df_enriched.select(*[c for c in cols_to_export if c in df_enriched.columns])
            with open(output_csv, mode="w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=df_selected.columns)
                writer.writeheader()
                for row in df_selected.toLocalIterator():
                    writer.writerow(row.asDict())

        return {
            "engine": "PySpark [local[*]]",
            "initial_records": initial_count,
            "cleaned_records": dedup_count,
            "removed_records": initial_count - dedup_count,
            "output_csv": str(output_csv),
        }

    def _process_local_engine(self) -> Dict[str, Any]:
        """Local streaming processing engine mirroring PySpark transformations."""
        logger.info(f"Executing Local Data Processing Engine on: {self.input_filepath}")

        raw_records: List[Dict[str, Any]] = []
        initial_count = 0
        removed_count = 0

        # 1. Read & Validate
        with open(self.input_filepath, mode="r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                initial_count += 1
                dev_id = (row.get("DeviceID") or "").strip()
                lat_str = (row.get("Lat") or "").strip()
                lon_str = (row.get("Long") or "").strip()
                ts_str = (row.get("Timestamp") or "").strip()

                if not dev_id or not lat_str or not lon_str or not ts_str:
                    removed_count += 1
                    continue

                try:
                    lat = float(lat_str)
                    lon = float(lon_str)
                    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
                        removed_count += 1
                        continue
                except ValueError:
                    removed_count += 1
                    continue

                try:
                    ts = datetime.datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    removed_count += 1
                    continue

                raw_records.append({
                    "DeviceID": dev_id,
                    "Lat": lat,
                    "Long": lon,
                    "Timestamp": ts_str,
                    "TimestampParsed": ts,
                    "HorizontalAccuracy": float(row.get("HorizontalAccuracy") or 0.0),
                    "Speed_mps": float(row.get("Speed_mps") or 0.0),
                    "Heading": float(row.get("Heading") or 0.0),
                    "MovementState": row.get("MovementState") or "UNKNOWN",
                    "NearestPOI": row.get("NearestPOI") or "UNKNOWN",
                    "DwellTimeSec": int(row.get("DwellTimeSec") or 0),
                })

        # 2. Deduplicate on (DeviceID, Timestamp)
        seen = set()
        dedup_records = []
        for r in raw_records:
            k = (r["DeviceID"], r["Timestamp"])
            if k not in seen:
                seen.add(k)
                dedup_records.append(r)
            else:
                removed_count += 1

        # 3. Sort by DeviceID and Timestamp (Window partitioning)
        dedup_records.sort(key=lambda x: (x["DeviceID"], x["TimestampParsed"]))

        # 4. Enforce Window Functions: lag calculations & trajectory attributes
        device_last: Dict[str, Tuple[datetime.datetime, float, float]] = {}
        device_seq: Dict[str, int] = {}
        enriched_records = []

        for r in dedup_records:
            dev_id = r["DeviceID"]
            cur_time = r["TimestampParsed"]
            cur_lat = r["Lat"]
            cur_lon = r["Long"]

            seq = device_seq.get(dev_id, 0) + 1
            device_seq[dev_id] = seq

            step_distance_m = 0.0
            time_delta_sec = 0.0
            calculated_speed_mps = 0.0

            if dev_id in device_last:
                prev_time, prev_lat, prev_lon = device_last[dev_id]
                time_delta_sec = (cur_time - prev_time).total_seconds()
                if time_delta_sec > 0:
                    step_distance_m = round(haversine_distance_meters(prev_lat, prev_lon, cur_lat, cur_lon), 2)
                    calculated_speed_mps = round(step_distance_m / time_delta_sec, 2)

            device_last[dev_id] = (cur_time, cur_lat, cur_lon)

            enriched_records.append({
                "DeviceID": r["DeviceID"],
                "Lat": r["Lat"],
                "Long": r["Long"],
                "Timestamp": r["Timestamp"],
                "HorizontalAccuracy": r["HorizontalAccuracy"],
                "Speed_mps": r["Speed_mps"],
                "CalculatedSpeed_mps": calculated_speed_mps,
                "StepDistanceMeters": step_distance_m,
                "Heading": r["Heading"],
                "MovementState": r["MovementState"],
                "NearestPOI": r["NearestPOI"],
                "DwellTimeSec": r["DwellTimeSec"],
                "PingSequence": seq,
            })

        # 5. Export to CSV
        output_csv = self.output_dir / "cleaned_gps_telemetry.csv"
        fieldnames = [
            "DeviceID",
            "Lat",
            "Long",
            "Timestamp",
            "HorizontalAccuracy",
            "Speed_mps",
            "CalculatedSpeed_mps",
            "StepDistanceMeters",
            "Heading",
            "MovementState",
            "NearestPOI",
            "DwellTimeSec",
            "PingSequence",
        ]

        with open(output_csv, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(enriched_records)

        # 6. Try Parquet export if pyarrow/pandas is available
        parquet_exported = False
        output_parquet = self.output_dir / "cleaned_gps_telemetry.parquet"
        try:
            import pandas as pd
            df_pd = pd.DataFrame(enriched_records)
            df_pd.to_parquet(output_parquet, index=False)
            parquet_exported = True
        except (ImportError, Exception):
            pass

        return {
            "engine": "Python Data Processing Engine (Spark Window Emulation)",
            "initial_records": initial_count,
            "cleaned_records": len(enriched_records),
            "removed_records": removed_count,
            "output_csv": str(output_csv),
            "output_parquet": str(output_parquet) if parquet_exported else "None (pyarrow not installed)",
        }


def main():
    parser = argparse.ArgumentParser(description="GeoPulse GPS Spark / Local Data Processor")
    parser.add_argument("input", type=str, help="Input raw CSV path")
    parser.add_argument("--output-dir", type=str, default=None, help="Output directory")
    args = parser.parse_args()

    processor = GPSDataProcessor(Path(args.input), Path(args.output_dir) if args.output_dir else None)
    results = processor.process()

    print("\n" + "=" * 65)
    print("GEOPULSE DATA PROCESSING SUMMARY")
    print("=" * 65)
    for k, v in results.items():
        print(f"  {k:<20}: {v}")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
