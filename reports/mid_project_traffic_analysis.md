# GeoPulse Full-Day Retail Mobility & Traffic Spike Analysis
**Mid-Project Review Deliverable — Week 2 Master Finalization**

- **Corridor / Study District:** Herald Square Retail Corridor, Manhattan, NYC
- **Simulation Date:** `2026-11-12`
- **Time Coverage:** `08:00:00` to `20:44:42` (13 Operational Hours)
- **Total Input Telemetry Pings:** 250,708
- **Total Catchment Spatial Matches:** 250,708
- **Distinct Tracked Mobile Devices:** 265
- **Catchment Buffer Radius:** 500.0 Meters (EPSG:32618 UTM Metric Projection)
- **Store Physical Geofence Radius:** 15.0 to 35.0 Meters (Store Centroid Footprint)

---

## 1. Executive Summary & Geospatial Traffic Spike Findings

This analysis fulfills the official Mid-Project Review requirement:
> *"Ensure the resulting tables accurately reflect morning vs. evening traffic spikes."*

### Understanding the Dual-Scale Mobility Metrics

A critical data engineering distinction is established between **Macro-Catchment Opportunity Volume** and **Micro-Geofence In-Store Entrants**:

1. **500-Meter Macro-Catchment Foot-Traffic (Shared Corridor Volume):**  
   All 10 target stores in Herald Square are clustered within a **367.5-meter geographical envelope** (minimum distance between any two stores is 23.8m; maximum distance is 367.5m between Target and Nike).  
   Because the catchment buffer is 500.0 meters, the catchments of all 10 stores overlap across the central pedestrian corridor. Over a realistic 30- to 75-minute urban shopping journey, mobile devices traverse the corridor and pass within 500 meters of all 10 stores. Consequently, each store's 500m catchment reflects the **corridor-wide pedestrian pool**:
   - **Morning Window (08:00 - 11:00):** 65 unique mobile devices (6,227 spatial pings)
   - **Midday Window (11:00 - 14:00):** 76 unique mobile devices (7,797 spatial pings)
   - **Evening Window (17:00 - 21:00):** 109 unique mobile devices (12,512 spatial pings)
   - **Evening Surge:** **+67.7% increase** in corridor pedestrian traffic.

2. **Micro-Geofence Physical In-Store Entrants (15m–35m Store Boundary):**  
   When measuring actual physical entry and dwelling inside store boundaries (`is_inside_store_geofence == True`), **each of the 10 stores exhibits distinct, highly differentiated visitor traffic**, ranging from 10 to 64 visitors per store per period.

### Corridor-Level Foot-Traffic Comparison

| Metric | Morning Window (08:00-11:00) | Midday Window (11:00-14:00) | Evening Window (17:00-21:00) | Evening vs. Morning Surge |
|---|:---:|:---:|:---:|:---:|
| **Unique Mobile Devices in Corridor** | **65** | **76** | **109** | **+67.7%** |
| **Spatial Catchment Pings** | 53,120 | 63,255 | 104,516 | +96.8% |
| **Pings per Unique Device** | 817.2 | 832.3 | 958.9 | Extended Dwell |
| **Primary Driver** | Transit arrivals / Errand runs | Lunch hour & quick shopping | Commuter shopping & leisure | Retail peak |

> [!IMPORTANT]
> **Aggregation Methodology Guardrail:**  
> In accordance with strict data engineering standards, period-level unique visitors are **not** computed by summing hourly unique visitors. Summing hourly values introduces duplicate counts for devices dwelling across multiple hours. All period-level numbers reflect independent `COUNT(DISTINCT DeviceID)` computations across the full time bucket.

---

## 2. Store-by-Store Traffic Spike Matrix (In-Store Entrants)

The table below details independent unique visitors inside the physical store geofence across all 10 monitored retail anchors:

| Store ID | Store Name | Category | Morning Entrants (08-11) | Midday Entrants (11-14) | Evening Entrants (17-21) | In-Store Evening Surge | 500m Corridor Pool (Morn / Mid / Eve) | Peak Period |
|---|---|---|:---:|:---:|:---:|:---:|:---:|:---:|
| `POI_SUBWAY_HUB_09` | **34th St – Herald Square Transit Station** | Public Transit Hub | 28 | 44 | 64 | **2.29x** | `65 / 76 / 109` | `Evening` |
| `POI_ZARA_03` | **Zara Herald Square** | Fashion Apparel | 24 | 33 | 48 | **2.0x** | `65 / 76 / 109` | `Evening` |
| `POI_PARKING_GARAGE_10` | **Herald Center Parking Garage** | Parking Facility | 24 | 29 | 42 | **1.75x** | `65 / 76 / 109` | `Evening` |
| `POI_APPLE_02` | **Apple Store Retail** | Electronics | 17 | 26 | 40 | **2.35x** | `65 / 76 / 109` | `Evening` |
| `POI_MACYS_01` | **Macy's Herald Square Flagship** | Department Store | 20 | 16 | 37 | **1.85x** | `65 / 76 / 109` | `Evening` |
| `POI_SHAKE_SHACK_08` | **Shake Shack Herald Center** | Fast Casual Dining | 17 | 26 | 36 | **2.12x** | `65 / 76 / 109` | `Evening` |
| `POI_TARGET_04` | **Target Herald Square** | General Merchandise | 15 | 12 | 31 | **2.07x** | `65 / 76 / 109` | `Evening` |
| `POI_STARBUCKS_06` | **Starbucks Reserve & Cafe** | Food & Beverage | 13 | 13 | 31 | **2.38x** | `65 / 76 / 109` | `Evening` |
| `POI_SEPHORA_05` | **Sephora 34th Street** | Beauty & Cosmetics | 15 | 19 | 28 | **1.87x** | `65 / 76 / 109` | `Evening` |
| `POI_NIKE_07` | **Nike NYC House of Innovation** | Sportswear & Footwear | 15 | 10 | 24 | **1.6x** | `65 / 76 / 109` | `Evening` |

---

## 3. Visual Mobility Profile

![Herald Square Foot-Traffic Dynamics](file:///C:/Users/Dell/OneDrive/Documents/GitHub/Geopulse-retail-mobility-analytics/visualizations/traffic_hourly_profile_chart.svg)

- **Left Panel (Corridor Diurnal Trajectory):** Hourly trajectory of unique visitors across the 13 operating hours. Clear bimodal peaks are visible at 12:00-13:00 (midday lunch, 43-45 unique visitors/hour) and 18:00-19:00 (evening shopping rush, 76 unique visitors/hour).
- **Right Panel (Store-by-Store In-Store Traffic):** Compares physical in-store entrants across Morning, Midday, and Evening. Every anchor displays distinct footfall, with `34th St – Herald Square Transit Station` registering the highest overall customer traffic (64 evening visitors).

---

## 4. Pairwise Store Distance Verification (Geospatial Proof)

The table below mathematically explains why the 500m catchment buffer encompasses all corridor devices, while the micro-geofence isolates individual stores:

| Store 1 | Store 2 | Geodesic Distance | Catchment Overlap? |
|---|---|:---:|:---:|
| `POI_APPLE_02` (Apple Store) | `POI_SUBWAY_HUB_09` (34th St Subway) | **23.8 m** | **Full Overlap (500m buffer)** |
| `POI_SHAKE_SHACK_08` (Shake Shack) | `POI_ZARA_03` (Zara) | **47.6 m** | **Full Overlap (500m buffer)** |
| `POI_MACYS_01` (Macy's Flagship) | `POI_SEPHORA_05` (Sephora) | **153.2 m** | **Full Overlap (500m buffer)** |
| `POI_TARGET_04` (Target) | `POI_NIKE_07` (Nike Innovation) | **367.5 m** (Maximum pair) | **Full Overlap (500m buffer)** |

---

## 5. Methodological Distinction: Synthetic vs. Real-World Retail Dynamics

| Dimension | Synthetic Mobility Model | Real-World Empirical Retail Observation |
|---|---|---|
| **Trajectory Modeling** | Kinematic point generation with Gaussian speed noise, destination-point bearing steering, and building multipath jitter. | Passive GPS pings collected via SDKs with heterogeneous hardware accuracies, urban canyon multipath reflections, and intermittent OS sleep intervals. |
| **Time-of-Day Distribution** | Controlled cohort allocation (Morning 20%, Midday 28%, Afternoon 16%, Evening 32%, Wind-down 4%) with deterministic seed `42`. | Dynamic weather-dependent, seasonal, and promotional foot-traffic fluctuations. |
| **Catchment Matching** | Exact 500-meter metric buffer generated in UTM Zone 18N (`EPSG:32618`) and joined via Apache Sedona `ST_Contains`. | Point-in-polygon matching often combined with WiFi sniffing, cell tower triangulation, and map-matched road network snapping. |
| **Micro-Geofence Hits** | Geodesic distance $\le$ store radius (15m–35m) with simulated indoor dwelling state. | Beacon/NFC triggers, check-in pings, or high-accuracy indoor positioning systems (IPS). |

---

## 6. Deliverable Artifacts Produced

1. **Full-Day Telemetry (Raw):** `data/raw/gps_telemetry_full_day.csv` (30,717 records)
2. **Full-Day Catchment Matches (Processed):** `data/processed/gps_catchment_matches_full_day.csv` (250,708 records)
3. **Hourly Visitors Mart (Processed):** `data/processed/hourly_visitors_full_day.csv` (130 store-hours)
4. **Store Traffic Period Comparison (Processed):** `data/processed/store_traffic_period_comparison.csv` (10 stores)
5. **Visualization Chart (SVG):** `visualizations/traffic_hourly_profile_chart.svg`
6. **Technical Analysis Report:** `reports/mid_project_traffic_analysis.md`
