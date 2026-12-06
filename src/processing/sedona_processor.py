"""
GeoPulse Apache Sedona & PySpark Geospatial Processing Engine
Initializes distributed Spark sessions configured with Apache Sedona spatial extensions,
Kryo serializers, and Windows-safe classpath bindings without requiring external native binaries.
"""

import os
import sys
from pathlib import Path
from typing import Dict, Any, Optional

# Ensure project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.utils.logger import get_logger

logger = get_logger("sedona_processor")


def configure_java_runtime(java_home_path: Optional[str] = None) -> str:
    """
    Configures Java 11 runtime scoped strictly to the active Python process
    without modifying global Windows environment variables or registry settings.
    """
    default_jdk11 = r"C:\Program Files\Eclipse Adoptium\jdk-11.0.33.10-hotspot"
    default_jdk17 = r"C:\Program Files\Eclipse Adoptium\jdk-17.0.21.9-hotspot"
    linux_default_jdk = "/usr/lib/jvm/default-java"

    # Prioritize Java 11.0.33 per Week 2 specification, then Java 17, env JAVA_HOME, or Linux default
    if java_home_path and os.path.exists(java_home_path):
        target_jdk = java_home_path
    elif os.path.exists(default_jdk11):
        target_jdk = default_jdk11
    elif os.path.exists(default_jdk17):
        target_jdk = default_jdk17
    elif os.environ.get("JAVA_HOME") and os.path.exists(os.environ["JAVA_HOME"]):
        target_jdk = os.environ["JAVA_HOME"]
    elif os.path.exists(linux_default_jdk):
        target_jdk = linux_default_jdk
    else:
        target_jdk = os.environ.get("JAVA_HOME", "")

    if target_jdk and os.path.exists(target_jdk):
        os.environ["JAVA_HOME"] = target_jdk
        jdk_bin = os.path.join(target_jdk, "bin")
        current_path = os.environ.get("PATH", "")
        if jdk_bin not in current_path.split(os.pathsep):
            os.environ["PATH"] = f"{jdk_bin}{os.pathsep}{current_path}" if current_path else jdk_bin
        logger.info(f"Process JAVA_HOME configured: {target_jdk}")
    else:
        logger.warning("No Eclipse Adoptium JDK found; using default system Java runtime.")

    # Explicitly configure PySpark worker interpreters to match current .venv
    os.environ["PYSPARK_PYTHON"] = sys.executable
    os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable

    return os.environ.get("JAVA_HOME", "")


def get_sedona_spark_session(
    app_name: str = "GeoPulse-Sedona-Spatial-Analytics",
    master: str = "local[1]",
    enable_ui: bool = False,
) -> Any:
    """
    Builds and returns an active SparkSession with Apache Sedona spatial extensions registered.

    Windows-Safe Architecture:
    - Binds driver to localhost (127.0.0.1) to avoid interface resolution conflicts.
    - Uses local cached JARs via driver extraClassPath with a Java wildcard ('*') to avoid:
      1. Windows command-line 8191-character overflow limits.
      2. Dynamic 'addFile' invocations that require Windows 'winutils.exe' for POSIX chmod.
    - Falls back to dynamic Ivy package resolution if pre-cached JARs are not present.
    """
    configure_java_runtime()

    from pyspark.sql import SparkSession

    builder = (
        SparkSession.builder.appName(app_name)
        .master(master)
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.pyspark.python", sys.executable)
        .config("spark.pyspark.driver.python", sys.executable)
        .config("spark.ui.enabled", "true" if enable_ui else "false")
        .config("spark.serializer", "org.apache.spark.serializer.KryoSerializer")
        .config("spark.kryo.registrator", "org.apache.sedona.core.serde.SedonaKryoRegistrator")
        .config("spark.sql.extensions", "org.apache.sedona.sql.SedonaSqlExtensions")
    )

    # Check for pre-cached JARs in project-local .ivy_cache
    local_ivy_cache = PROJECT_ROOT / ".ivy_cache"
    local_jars_dir = local_ivy_cache / "jars"

    if local_jars_dir.exists() and any(local_jars_dir.glob("*.jar")):
        # Wildcard classpath: Java resolves all JARs without expanding into a long cmdline
        wildcard_path = str(local_jars_dir / "*")
        builder = (
            builder.config("spark.driver.extraClassPath", wildcard_path)
            .config("spark.executor.extraClassPath", wildcard_path)
        )
        logger.info(f"Configured Sedona classpath using cached JAR wildcard: {wildcard_path}")
    else:
        # Fallback: Redirect Ivy cache inside project directory and fetch from Maven Central mirror
        local_ivy_cache.mkdir(parents=True, exist_ok=True)
        builder = (
            builder.config("spark.jars.ivy", str(local_ivy_cache))
            .config("spark.jars.repositories", "https://maven-central.storage-download.googleapis.com/maven2/")
            .config("spark.jars.packages", "org.apache.sedona:sedona-spark-3.5_2.12:1.9.1")
        )
        logger.info(f"Configured Sedona dynamic Ivy resolution at: {local_ivy_cache}")

    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")

    # Register Sedona spatial SQL functions and types on the active JVM
    from sedona.spark import SedonaContext
    spark = SedonaContext.create(spark)
    logger.info("Apache SedonaContext registered successfully on active SparkSession.")

    return spark


def verify_sedona_spatial_engine(spark: Any) -> Dict[str, Any]:
    """
    Executes core spatial SQL functions (ST_Point, ST_AsText, ST_Distance)
    to verify that geometry construction and geometric evaluation operate correctly.
    """
    logger.info("Executing spatial SQL verification query: ST_AsText(ST_Point(1.0, 2.0))")
    df_point = spark.sql("SELECT ST_AsText(ST_Point(1.0, 2.0)) AS wkt")
    point_wkt = df_point.first()["wkt"]

    logger.info("Executing spatial distance verification query: ST_Distance((0,0) to (3,4))")
    df_dist = spark.sql("SELECT ST_Distance(ST_Point(0.0, 0.0), ST_Point(3.0, 4.0)) AS dist")
    distance_val = float(df_dist.first()["dist"])

    status = (point_wkt == "POINT (1 2)") and (abs(distance_val - 5.0) < 1e-6)

    return {
        "status": "PASSED" if status else "FAILED",
        "st_point_wkt": point_wkt,
        "st_distance_euclidean": distance_val,
        "spark_version": spark.version,
    }


if __name__ == "__main__":
    session = get_sedona_spark_session(app_name="GeoPulse-Sedona-Verification-CLI")
    try:
        results = verify_sedona_spatial_engine(session)
        print("\n" + "=" * 65)
        print("GEOPULSE APACHE SEDONA VERIFICATION RESULTS")
        print("=" * 65)
        for k, v in results.items():
            print(f"  {k:<25}: {v}")
        print("=" * 65 + "\n")
    finally:
        session.stop()
