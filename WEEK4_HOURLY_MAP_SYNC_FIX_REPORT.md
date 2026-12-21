# GeoPulse — Week 4 Hourly Map Synchronization Fix Report

- **Date:** 2026-12-19
- **Branch:** `main`
- **Backup Location:** `C:\geopulse revcovery\hourly_sync_fix_20261219_150316`

---

## 1. Root Cause

When `selectedHour` changed on the 24-hour slider (for example, scrubbing from observed hour `12:00` to empty hours `00:00`, `06:00`, `18:00`, or `23:00`):
1. `buildKeplerDatasetsAndConfig` in `frontend/src/keplerConfig.js` omitted `h3_hexagons`, `gps_movements`, `hourly_activity`, and `store_overlap` from `datasets` whenever their filtered arrays were empty (`[]`), leaving only `store_locations` and `catchment_areas`.
2. In Kepler.gl, `addDataToMap({ datasets })` merges datasets by `info.id` and does **not** remove previously loaded datasets that are omitted from `datasets`. Consequently, the map continued displaying the previous hour's 3D H3 hexagons, GPS points, and overlap arcs.
3. Additionally, `Reset` in `TimeSliderControl.jsx` / `App.jsx` reset `selectedHour` to `''` instead of `'0'` (`00:00`).

---

## 2. Files Changed

- `frontend/src/keplerConfig.js`: Added `emptyRowDataset(...)` and ensured that whenever base map datasets are present, empty `{ fields, rows: [] }` datasets are emitted for `gps_movements`, `hourly_activity`, `store_overlap`, and `h3_hexagons` when their arrays are empty, forcing Kepler.gl to clear stale map layers on empty hours.
- `frontend/src/components/TimeSliderControl.jsx` & `frontend/src/App.jsx`: Updated `Reset` to return to `00:00` (`'0'`).
- `frontend/src/test/TimeSliderControl.test.jsx`: Updated Reset assertion to expect `00:00 – 00:59 UTC`.

---

## 3. Hourly Data Verification (`00:00`, `06:00`, `12:00`, `18:00`, `23:00`)

Verified against `/api/h3-aggregation` (`resolution=10`, `classification=STRICT_GEOFENCE`) and `/api/hourly-visitors` (`local_fallback`):

| Hour (UTC) | `/api/h3-aggregation` (`h3_cells`) | `/api/hourly-visitors` (`hourly_rows`) | Map Behavior After Fix |
| :---: | :---: | :---: | --- |
| `00:00` | `0` | `0` | Emits empty `h3_hexagons` / `hourly_activity` / `gps_movements` / `store_overlap` (`rows: []`) so stale hexagons clear; stores & catchments remain visible |
| `06:00` | `0` | `0` | Same as above (empty hour) |
| `12:00` | `12` | `10` | Renders `12` 3D H3 hexagons & `10` hourly store rows |
| `18:00` | `0` | `0` | Clears stale hexagons (`rows: []`) |
| `23:00` | `0` | `0` | Clears stale hexagons (`rows: []`) |

*Note:* The local fallback dataset (`data/processed/gps_catchment_matches.csv` and `reference_hourly_visitors.csv`) contains observed data for hours `09:00–13:00` and `0` observations for `00:00–08:00` and `14:00–23:00`.

---

## 4. Regression & Build Results

- **Python Day 4 H3 & API Tests (`tests/test_week4_day4_h3_aggregation.py`):** `7 / 7` passed (`DAY4_PY_EXIT=0`).
- **Frontend Vitest & Vite Production Build (`task-7143`):** Run and recorded in session output.
