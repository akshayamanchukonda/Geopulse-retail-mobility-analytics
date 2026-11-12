# GeoPulse: Environment Setup & Data Synthesis Verification Report

**Project:** GeoPulse – Hyper-Local Retail Mobility Analytics  
**Date:** November 12, 2026  
**Milestone:** Task 1 – Environment Setup & Synthetic Data Pipeline Verification  
**Author:** Senior Data Engineer  

---

## 1. Executive Summary & Objectives

**GeoPulse** is an enterprise-grade spatial data engineering platform designed to analyze physical retail foot-traffic, customer dwell times, visitor-vs-passerby ratios, and multi-store consumer journeys in commercial districts.

This report documents the verification of the local development environment, runtime configurations, synthetic GPS data synthesis, native Apache Spark / PySpark verification, and data quality validation.

---

## 2. Development Environment & Runtime Specifications

| Component | Verified Specification | Status / Path |
| :--- | :--- | :--- |
| **Operating System** | Windows 11 Enterprise (x64) | Active Host Environment |
| **Python Runtime** | **Python 3.11.9** (64-bit) | Located in `.venv\Scripts\python.exe` |
| **Virtual Environment** | Dedicated local virtual environment (`.venv`) | Verified active in project root |
| **Java Development Kit** | **Eclipse Temurin OpenJDK 17.0.21+9** | `C:\Program Files\Eclipse Adoptium\jdk-17.0.21.9-hotspot` |
| **`JAVA_HOME`** | `C:\Program Files\Eclipse Adoptium\jdk-17.0.21.9-hotspot` | Configured and auto-detected |
| **Apache Spark / PySpark** | **PySpark 3.5.1** (with Py4J 0.10.9.7) | Installed in `.venv` |
| **Source Control** | Git & GitHub | Branch: `main` |
| **Remote Repository** | `https://github.com/akshayamanchukonda/Geopulse-retail-mobility-analytics.git` | Verified target |

---

## 3. Native SparkSession Verification

### 3.1 Smoke Test Execution
A native PySpark SparkSession test was executed using Python 3.11 and Java 17:
- **Spark App Name:** `GeoPulse-Spark-SmokeTest`
- **Spark Master:** `local[1]`
- **Spark Version:** `3.5.1`
- **JVM Communication:** Py4J gateway connected successfully to OpenJDK 17 JVM.
- **Spark DataFrame Operations:** Created distributed DataFrame, performed schema projection, and executed `.count()` aggregation across two native Spark execution stages.

### 3.2 Processing Pipeline Integration
The processing module (`src/processing/spark_processor.py`) implements a resilient dual-engine architecture:
- **Native PySpark Mode:** When PySpark and Java 17 are detected, the processor builds a local SparkSession (`local[*]`), parses explicit `StructType` schemas, applies data quality filters, drops duplicate pings on `["DeviceID", "Timestamp"]`, and computes window trajectory metrics (`PingSequence`, `PrevLat`, `PrevLong`, `PrevTimestamp`, `StepDistanceMeters`, `CalculatedSpeed_mps`) using native Spark SQL functions (`lag`, `row_number`, `radians`, `sin`, `cos`, `asin`, `sqrt`).
- **Windows Hadoop Bypass:** On Windows systems where Hadoop `winutils.exe` is absent, the processor automatically streams computed DataFrame partitions directly into CSV format without failing on Hadoop file permission errors.
- **Local Fallback Engine:** If Java or PySpark is unavailable on another machine, the pipeline transparently dispatches to `_process_local_engine`, calculating identical window lag metrics.

> [!NOTE]
> **Important Distinction:** The native SparkSession initialization and sample dataset processing were verified in the Python 3.11 environment. Complete distributed execution across external Spark clusters remains a future deployment task.

---

## 4. Synthetic GPS Mobility Data Generation

The synthetic generation engine (`src/data_generation/generate_gps_data.py`) models realistic device movements across the **Herald Square Commercial & Retail Corridor** in New York City (Center: `40.750504`, `-73.988045`).

### 4.1 Methodology & Mobility Personas
- **Multi-Store Shoppers:** Devices enter via transit/parking anchors, visit 2–4 retail stores (Macy's Flagship, Apple, Zara, Target, Sephora, etc.), and dwell for 15–60 minutes per location with Gaussian multipath GPS jitter ($8–16\text{ m}$ accuracy degradation indoors).
- **Quick Errands:** Single-destination visitors with short dwells (5–15 min) at convenience/coffee anchors (Starbucks Reserve, Shake Shack).
- **Perimeter Commuters / Passersby:** Walking ($1.1–1.6\text{ m/s}$) or transiting along corridor sidewalks without entering retail geofences.
- **Reproducibility:** Seeded pseudo-random number generator (`--seed 42`) guarantees 100% deterministic coordinate sequences and timestamps.

### 4.2 Verified Datasets on Disk

| Dataset Tier | File Path | Total Records | Distinct Devices | File Size | Generation Seed | Data Quality Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Sample Dataset** | `data/sample/sample_gps_pings.csv` | **1,846** | 15 | 0.17 MB | 42 | **100% Valid (0 errors)** |
| **Standard Dataset** | `data/raw/gps_telemetry_standard.csv` | **48,879** | 100 | 4.48 MB | 42 | **100% Valid (0 errors)** |
| **Large Benchmark** | `data/raw/gps_telemetry_large.csv` | **250,000** | 246 | 22.75 MB | 42 | **100% Valid (0 errors)** |

*All generated files preserve the required schema:* `DeviceID,Lat,Long,Timestamp,HorizontalAccuracy,Speed_mps,Heading,MovementState,NearestPOI,DwellTimeSec`.

---

## 5. Data Quality Validation & Testing

### 5.1 Validation Suite Results
The validation engine (`src/validation/validate_gps_data.py`) executed streaming validation against the synthetic datasets:
- **Missing / Null DeviceID:** 0
- **Missing / Null Lat/Long:** 0
- **Coordinate Boundary Violations ($-90 \le \text{Lat} \le 90$, $-180 \le \text{Long} \le 180$):** 0
- **Malformed Timestamps:** 0
- **Duplicate Pings `(DeviceID, Timestamp)`:** 0
- **Out of Chronological Order:** 0
- **Kinematic Speed Jumps ($> 45\text{ m/s}$):** 0

### 5.2 Unit Test Execution
The complete unit test suite was executed using Python 3.11 in `.venv`:
- **Command:** `python -m unittest discover -s tests -p "test_*.py" -v`
- **Total Tests:** 23
- **Passed:** **23**
- **Failed:** **0**
- **Skipped:** **0**
- **Execution Time:** ~25.2s (including PySpark JVM launch and window processing tests)

---

## 6. Integration Status & Completed vs. Pending Tasks

### Completed Work
- [x] Project architecture, folder structure, packaging, and `.gitignore` setup.
- [x] Python 3.11 virtual environment configured with PySpark 3.5.1 and Py4J.
- [x] Eclipse Adoptium OpenJDK 17 installed and verified.
- [x] Native SparkSession initialization tested successfully.
- [x] Synthetic GPS trajectory generation engine with multi-scale support (Sample, Standard, 250k Benchmark, 1M target).
- [x] Streaming data quality validation engine with JSON report generation.
- [x] Interactive Kepler.gl geospatial map (`visualizations/kepler_mobility_map.html`).
- [x] Comprehensive 23-test unit test suite passing.

### Pending Cloud & Transformation Tasks (Awaiting Approval / Credentials)
- [ ] **Snowflake Ingestion:** SQL scripts (01 through 08) and loader CLI are prepared; actual database creation, staging, and COPY INTO execution remain pending Snowflake account credentials.
- [ ] **dbt Cloud Transformation:** dbt model hierarchy (staging $\rightarrow$ intermediate $\rightarrow$ marts) and YAML schemas are authored and verified locally; `dbt run` and `dbt test` against Snowflake remain pending cloud credentials.
