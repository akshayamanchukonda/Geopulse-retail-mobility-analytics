# GeoPulse Retail Mobility Analytics — Spatial Analytics Environment Verification

## Document Overview
- **Project:** GeoPulse Retail Mobility Analytics
- **Milestone:** Week 2 – Day 1 Environment Setup & Verification
- **Target OS:** Windows 11 (64-bit)
- **Primary Runtime:** Python 3.11.9 (`.venv`)
- **Distributed Engine:** PySpark 3.5.1 on OpenJDK 11.0.33 (Temurin Hotspot)
- **Geospatial Engine:** Apache Sedona 1.9.1 (Maven Artifact `sedona-spark-3.5_2.12:1.9.1`)

---

## 1. Verified Software & Runtime Environment

| Component | Verified Version | Installation Path / Coordinates | Status |
| :--- | :--- | :--- | :---: |
| **Python** | `3.11.9 (64-bit)` | `.\.venv\Scripts\python.exe` | ✅ Verified |
| **PySpark** | `3.5.1` (Scala 2.12) | `.\.venv\Lib\site-packages\pyspark` | ✅ Verified |
| **Apache Sedona** | `1.9.1` | `.\.venv\Lib\site-packages\sedona` | ✅ Verified |
| **Java Runtime** | `OpenJDK 11.0.33` (Temurin) | `C:\Program Files\Eclipse Adoptium\jdk-11.0.33.10-hotspot` | ✅ Verified |
| **Java (Preserved)**| `OpenJDK 17.0.21` (Temurin) | `C:\Program Files\Eclipse Adoptium\jdk-17.0.21.9-hotspot` | ✅ Preserved |
| **Shapely** | `2.2.0` | `.\.venv\Lib\site-packages\shapely` | ✅ Verified |
| **Pandas** | `3.1.1` | `.\.venv\Lib\site-packages\pandas` | ✅ Verified |
| **Py4J** | `0.10.9.7` | `.\.venv\Lib\site-packages\py4j` | ✅ Verified |

Dependency integrity was verified with `python -m pip check`, reporting **"No broken requirements found."**

---

## 2. Technical Investigation & Root-Cause Diagnosis

During initial setup on Windows, two distinct JVM-level failures were encountered and resolved without altering global Windows system configuration or downloading untrusted native binaries:

### Failure 1: Apache Ivy Permission Error (`C:\Users\Dell\.ivy2\cache`)
- **Symptom:** PySpark initialization failed with `[JAVA_GATEWAY_EXITED] Java gateway process exited before sending its port number.`
- **Underlying Exception:**
  ```text
  java.io.FileNotFoundException: C:\Users\Dell\.ivy2\cache\resolved-org.apache.spark-spark-submit-parent-...-1.0.xml (Access is denied)
      at java.base/java.io.FileOutputStream.open0(Native Method)
      at org.apache.ivy.core.resolve.ResolveEngine.resolve(ResolveEngine.java:259)
  ```
- **Root Cause:** Apache Spark's embedded dependency resolver (Apache Ivy) defaulted to writing temporary resolution descriptors into `C:\Users\Dell\.ivy2\cache`, where write permissions were restricted by Windows filesystem policies.
- **Resolution:** Redirected Ivy cache directory to a project-local writable folder (`.ivy_cache`) via `spark.jars.ivy`. Added `.ivy_cache/` to `.gitignore` to prevent cache bloat in the Git repository.

### Failure 2: Hadoop `winutils.exe` / `addFile` Invocation on Windows
- **Symptom:** PySpark threw `py4j.protocol.Py4JJavaError: An error occurred while calling None.org.apache.spark.api.java.JavaSparkContext : java.lang.RuntimeException: java.io.FileNotFoundException: HADOOP_HOME and hadoop.home.dir are unset.`
- **Root Cause:** When JAR packages are supplied dynamically via `--packages` or `spark.jars.packages`, `SparkContext` attempts to distribute all 61 transitive JARs to workers using `addFile()` -> `Utils.fetchFile()` -> `FileUtil.chmod()`. On Windows, `FileUtil.chmod()` queries `Shell.getWinUtilsPath()`, which crashes if `winutils.exe` is absent.
- **Resolution:** Rather than downloading unverified `winutils.exe` third-party binaries, we implemented a pure JVM classpath pattern:
  - Downloaded dependencies once into `.ivy_cache\jars\`.
  - Configured `spark.driver.extraClassPath` and `spark.executor.extraClassPath` with a Java wildcard:
    `C:\Users\...\.ivy_cache\jars\*`
  - Because wildcard expansion loads classes directly via the JVM ClassLoader at startup, `SparkContext.addFile` and `FileUtil.chmod` are never called, completely bypassing `winutils.exe` while respecting the Windows 8191-character command line length limit.

---

## 3. Sedona Spatial Engine Verification Results

The spatial engine was verified through Python unit tests (`tests/test_sedona_environment.py`) and the CLI processor module (`src/processing/sedona_processor.py`).

### Verification 1: Spatial Geometry Construction & Text Output
- **SQL Executed:**
  ```sql
  SELECT ST_AsText(ST_Point(1.0, 2.0)) AS wkt
  ```
- **Result:**
  ```text
  +-----------+
  |wkt        |
  +-----------+
  |POINT (1 2)|
  +-----------+
  ```
- **Assertion:** `POINT (1 2)` — **PASSED**

### Verification 2: Euclidean Metric Distance
- **SQL Executed:**
  ```sql
  SELECT ST_Distance(ST_Point(0.0, 0.0), ST_Point(3.0, 4.0)) AS dist
  ```
- **Result:** `5.0000000000` — **PASSED**

### Verification 3: Point-in-Polygon Geofence Evaluation
- **SQL Executed:**
  ```sql
  SELECT ST_Contains(
      ST_PolygonFromEnvelope(-73.9910, 40.7490, -73.9870, 40.7520),
      ST_Point(-73.9892, 40.7508)
  ) AS is_inside
  ```
- **Result:** `true` (Macy's Herald Square centroid correctly contained within the study area envelope) — **PASSED**

---

## 4. Architectural Notes on Store Geofences vs. Retail Catchments

Per Week 2 technical design specifications:
1. **Store Physical Geofences:**
   - Represented by `radius_meters` (20m to 55m) in `data/reference/retail_locations.csv`.
   - Used exclusively for micro-proximity attribution, store entry detection, and dwell duration accounting.
   - **Must never be modified, overwritten, or reinterpreted.**
2. **Retail Catchment Polygons (500 Meters):**
   - Will be constructed as a **distinct spatial polygon layer** in subsequent Week 2 tasks.
   - Used for macro-mobility catchment analysis, trade area reach, and competitive overlap studies.

---

## 5. Automated Regression Test Execution

Full unit test suite was executed across all Week 1 and Week 2 modules:

```powershell
.\.venv\Scripts\python.exe -m unittest discover tests
```

**Results:**
```text
Ran 44 tests in 34.161s
OK (44 passing tests, 0 failures, 0 errors)
```
- 42 Week 1 tests (kinematics, Haversine trigonometry, dbt integrity, Snowflake DDL & staging validation, Kepler.gl mapping).
- 2 Week 2 Day 1 tests (Sedona spatial engine verification, point/envelope predicates).
