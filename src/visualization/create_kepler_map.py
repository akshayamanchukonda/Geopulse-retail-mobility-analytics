"""
Kepler.gl Geospatial Mobility Map Builder
Loads synthetic GPS telemetry and generates both official Kepler.gl JSON configuration
and a self-contained interactive geospatial HTML visualization for retail mobility analytics.
"""

import argparse
import csv
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from config.settings import VISUALIZATIONS_DIR, SAMPLE_DATA_DIR, RAW_DATA_DIR, REFERENCE_DATA_DIR
from src.generator.poi_catalog import DEFAULT_POIS
from src.utils.logger import get_logger

logger = get_logger("kepler_map")


class KeplerMapBuilder:
    """
    Builds Kepler.gl configuration and interactive retail mobility maps.
    """

    def __init__(self, data_filepath: Path, output_dir: Optional[Path] = None):
        self.data_filepath = Path(data_filepath)
        self.output_dir = Path(output_dir or VISUALIZATIONS_DIR)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def load_data(self, max_records: int = 5000) -> List[Dict[str, Any]]:
        """Load and sample records for smooth web visualization."""
        if not self.data_filepath.exists():
            raise FileNotFoundError(f"GPS telemetry data file not found: {self.data_filepath}")

        records: List[Dict[str, Any]] = []
        with open(self.data_filepath, mode="r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    records.append({
                        "DeviceID": row["DeviceID"],
                        "Lat": float(row["Lat"]),
                        "Long": float(row["Long"]),
                        "Timestamp": row["Timestamp"],
                        "Speed_mps": float(row.get("Speed_mps") or 0.0),
                        "Heading": float(row.get("Heading") or 0.0),
                        "MovementState": row.get("MovementState", "UNKNOWN"),
                        "NearestPOI": row.get("NearestPOI", "UNKNOWN"),
                        "DwellTimeSec": int(row.get("DwellTimeSec") or 0),
                    })
                except (ValueError, KeyError):
                    continue

                if len(records) >= max_records:
                    break

        return records

    def build_kepler_config(self) -> Dict[str, Any]:
        """
        Generates the standard Kepler.gl schema v1 configuration.
        Configures Point, Heatmap, and Line/Trip layers with temporal filters.
        """
        return {
            "version": "v1",
            "config": {
                "visState": {
                    "filters": [
                        {
                            "dataId": "geopulse_gps_pings",
                            "id": "filter_timestamp",
                            "name": ["Timestamp"],
                            "type": "timeRange",
                            "enlarged": True,
                            "isAnimating": False,
                        }
                    ],
                    "layers": [
                        {
                            "id": "layer_device_points",
                            "type": "point",
                            "config": {
                                "dataId": "geopulse_gps_pings",
                                "label": "Device Pings",
                                "color": [30, 144, 255],
                                "columns": {"lat": "Lat", "lng": "Long"},
                                "isVisible": True,
                                "visConfig": {
                                    "radius": 6,
                                    "fixedRadius": False,
                                    "opacity": 0.8,
                                    "outline": False,
                                    "thickness": 2,
                                    "colorRange": {
                                        "name": "Global Warming",
                                        "type": "sequential",
                                        "category": "Uber",
                                        "colors": ["#5A1846", "#900C3F", "#C70039", "#E3611E", "#F1920E", "#FFC300"],
                                    },
                                },
                            },
                        },
                        {
                            "id": "layer_foot_traffic_heatmap",
                            "type": "heatmap",
                            "config": {
                                "dataId": "geopulse_gps_pings",
                                "label": "Foot Traffic Density Heatmap",
                                "color": [255, 69, 0],
                                "columns": {"lat": "Lat", "lng": "Long"},
                                "isVisible": True,
                                "visConfig": {
                                    "opacity": 0.75,
                                    "radius": 25,
                                    "colorRange": {
                                        "name": "Uber Viz Heatmap",
                                        "type": "sequential",
                                        "colors": ["#12094c", "#411475", "#6b1c8c", "#94258f", "#bd3187", "#e1416e", "#f56b5c", "#fc9c74", "#fec89e"],
                                    },
                                },
                            },
                        },
                    ],
                    "interactionConfig": {
                        "tooltip": {
                            "fieldsToShow": {
                                "geopulse_gps_pings": [
                                    {"name": "DeviceID", "format": None},
                                    {"name": "Timestamp", "format": None},
                                    {"name": "MovementState", "format": None},
                                    {"name": "NearestPOI", "format": None},
                                    {"name": "Speed_mps", "format": None},
                                    {"name": "DwellTimeSec", "format": None},
                                ]
                            },
                            "enabled": True,
                        }
                    },
                },
                "mapState": {
                    "bearing": 0,
                    "dragRotate": False,
                    "latitude": 40.7505,
                    "longitude": -73.9880,
                    "pitch": 45,
                    "zoom": 15.5,
                    "isSplit": False,
                },
                "mapStyle": {
                    "styleType": "dark",
                    "topLayerGroups": {},
                    "visibleLayerGroups": {
                        "label": True,
                        "road": True,
                        "building": True,
                        "water": True,
                    },
                },
            },
        }

    def generate_html_map(self, max_records: int = 3000) -> Tuple[Path, Path]:
        """
        Builds the standalone interactive HTML visualization and Kepler.gl JSON config.
        """
        records = self.load_data(max_records=max_records)
        kepler_config = self.build_kepler_config()

        # Export Kepler JSON Config
        config_path = self.output_dir / "kepler_config.json"
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(kepler_config, f, indent=2)

        # Prepare POI catalog data for HTML
        poi_data = [
            {
                "id": p.poi_id,
                "name": p.poi_name,
                "category": p.category,
                "lat": p.latitude,
                "lon": p.longitude,
                "radius": p.radius_meters,
            }
            for p in DEFAULT_POIS
        ]

        # Distinct devices
        devices = sorted(list(set(r["DeviceID"] for r in records)))
        distinct_states = sorted(list(set(r["MovementState"] for r in records)))

        # HTML generation with modern styling, dark theme, timeline scrubber, and layer toggles
        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>GeoPulse – Hyper-Local Retail Mobility Analytics Map</title>
    <!-- Leaflet & Heatmap CDN -->
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <script src="https://unpkg.com/leaflet.heat@0.2.0/dist/leaflet-heat.js"></script>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }}
        body {{ background: #0f172a; color: #f8fafc; overflow: hidden; height: 100vh; display: flex; flex-direction: column; }}
        header {{ background: #1e293b; border-bottom: 1px solid #334155; padding: 12px 24px; display: flex; justify-content: space-between; align-items: center; z-index: 1000; }}
        .header-title {{ display: flex; align-items: center; gap: 12px; }}
        .badge {{ background: #3b82f6; color: white; padding: 3px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }}
        .main-container {{ display: flex; flex: 1; height: calc(100vh - 60px); position: relative; }}
        #map {{ flex: 1; height: 100%; z-index: 1; }}
        .sidebar {{ width: 340px; background: rgba(15, 23, 42, 0.95); backdrop-filter: blur(8px); border-left: 1px solid #334155; padding: 20px; overflow-y: auto; z-index: 1000; display: flex; flex-direction: column; gap: 18px; }}
        .card {{ background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 14px; }}
        .card-title {{ font-size: 13px; font-weight: 600; color: #94a3b8; text-transform: uppercase; margin-bottom: 10px; letter-spacing: 0.5px; }}
        .stat-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
        .stat-box {{ background: #0f172a; border-radius: 6px; padding: 10px; border: 1px solid #334155; }}
        .stat-val {{ font-size: 20px; font-weight: 700; color: #38bdf8; }}
        .stat-lbl {{ font-size: 11px; color: #64748b; margin-top: 2px; }}
        .control-group {{ margin-bottom: 12px; }}
        label {{ font-size: 12px; color: #cbd5e1; display: block; margin-bottom: 5px; }}
        select, input[type=range] {{ width: 100%; background: #0f172a; border: 1px solid #475569; color: #f8fafc; padding: 8px; border-radius: 6px; font-size: 13px; }}
        .layer-toggle {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; font-size: 13px; }}
        .switch {{ position: relative; display: inline-block; width: 38px; height: 20px; }}
        .switch input {{ opacity: 0; width: 0; height: 0; }}
        .slider {{ position: absolute; cursor: pointer; top: 0; left: 0; right: 0; bottom: 0; background-color: #334155; transition: .3s; border-radius: 20px; }}
        .slider:before {{ position: absolute; content: ""; height: 14px; width: 14px; left: 3px; bottom: 3px; background-color: white; transition: .3s; border-radius: 50%; }}
        input:checked + .slider {{ background-color: #38bdf8; }}
        input:checked + .slider:before {{ transform: translateX(18px); }}
        .timeline-controls {{ display: flex; align-items: center; gap: 8px; margin-top: 8px; }}
        .btn {{ background: #3b82f6; color: white; border: none; border-radius: 6px; padding: 6px 14px; cursor: pointer; font-size: 12px; font-weight: 600; }}
        .btn:hover {{ background: #2563eb; }}
        .poi-legend {{ max-height: 160px; overflow-y: auto; font-size: 12px; }}
        .poi-item {{ display: flex; align-items: center; gap: 8px; padding: 4px 0; border-bottom: 1px solid #1e293b; }}
        .poi-dot {{ width: 10px; height: 10px; border-radius: 50%; background: #f59e0b; }}
    </style>
</head>
<body>
    <header>
        <div class="header-title">
            <h2 style="font-size: 18px; font-weight: 600;">GeoPulse Mobility Explorer</h2>
            <span class="badge">Week 1 – Kepler.gl Visualizer</span>
        </div>
        <div style="font-size: 13px; color: #94a3b8;">
            Study Corridor: <strong>Herald Square & 34th St, NYC</strong>
        </div>
    </header>

    <div class="main-container">
        <div id="map"></div>

        <div class="sidebar">
            <div class="card">
                <div class="card-title">Dataset Metrics</div>
                <div class="stat-grid">
                    <div class="stat-box">
                        <div class="stat-val" id="stat-pings">{len(records):,}</div>
                        <div class="stat-lbl">GPS Pings Visualized</div>
                    </div>
                    <div class="stat-box">
                        <div class="stat-val">{len(devices)}</div>
                        <div class="stat-lbl">Tracked Devices</div>
                    </div>
                    <div class="stat-box">
                        <div class="stat-val">{len(poi_data)}</div>
                        <div class="stat-lbl">Retail POIs</div>
                    </div>
                    <div class="stat-box">
                        <div class="stat-val">30s</div>
                        <div class="stat-lbl">Sampling Interval</div>
                    </div>
                </div>
            </div>

            <div class="card">
                <div class="card-title">Kepler.gl Layer Toggles</div>
                <div class="layer-toggle">
                    <span>Device GPS Points</span>
                    <label class="switch"><input type="checkbox" id="toggle-points" checked><span class="slider"></span></label>
                </div>
                <div class="layer-toggle">
                    <span>Foot Traffic Heatmap</span>
                    <label class="switch"><input type="checkbox" id="toggle-heat" checked><span class="slider"></span></label>
                </div>
                <div class="layer-toggle">
                    <span>Movement Trajectories</span>
                    <label class="switch"><input type="checkbox" id="toggle-paths" checked><span class="slider"></span></label>
                </div>
                <div class="layer-toggle">
                    <span>Retail Store Geofences</span>
                    <label class="switch"><input type="checkbox" id="toggle-pois" checked><span class="slider"></span></label>
                </div>
            </div>

            <div class="card">
                <div class="card-title">Temporal Filter / Playback</div>
                <label>Time Scrubber: <span id="current-time-lbl" style="color: #38bdf8; font-weight: 600;">Full Window</span></label>
                <input type="range" id="time-slider" min="0" max="{max(1, len(records) - 1)}" value="{max(1, len(records) - 1)}">
                <div class="timeline-controls">
                    <button class="btn" id="play-btn">Play</button>
                    <button class="btn" style="background: #475569;" id="reset-btn">Reset</button>
                </div>
            </div>

            <div class="card">
                <div class="card-title">Device Filter</div>
                <select id="device-select">
                    <option value="ALL">Show All Devices ({len(devices)})</option>
                    {"".join(f'<option value="{d}">{d}</option>' for d in devices)}
                </select>
            </div>

            <div class="card">
                <div class="card-title">Retail Anchors (POIs)</div>
                <div class="poi-legend">
                    {"".join(f'<div class="poi-item"><div class="poi-dot"></div><div><strong>{p["name"]}</strong><br><span style="color:#64748b; font-size:11px;">{p["category"]}</span></div></div>' for p in poi_data)}
                </div>
            </div>
        </div>
    </div>

    <script>
        const gpsData = {json.dumps(records)};
        const poiData = {json.dumps(poi_data)};

        // Initialize Map centered on Herald Square Corridor
        const map = L.map('map', {{
            center: [40.750504, -73.988045],
            zoom: 16,
            zoomControl: false
        }});
        L.control.zoom({{ position: 'bottomright' }}).addTo(map);

        // CartoDB Dark Matter Tiles (Kepler.gl dark theme style)
        L.tileLayer('https://{{s}}.basemaps.cartocdn.com/dark_all/{{z}}/{{x}}/{{y}}{{r}}.png', {{
            attribution: '&copy; CartoDB & OpenStreetMap contributors',
            maxZoom: 19
        }}).addTo(map);

        // Layers
        const pointGroup = L.layerGroup().addTo(map);
        const pathGroup = L.layerGroup().addTo(map);
        const poiGroup = L.layerGroup().addTo(map);
        let heatLayer = null;

        // Device Colors
        const deviceColors = {{}};
        const colorPalette = ['#38bdf8', '#f43f5e', '#10b981', '#fbbf24', '#a855f7', '#ec4899', '#14b8a6', '#f97316'];
        let colorIdx = 0;

        function getDeviceColor(devId) {{
            if (!deviceColors[devId]) {{
                deviceColors[devId] = colorPalette[colorIdx % colorPalette.length];
                colorIdx++;
            }}
            return deviceColors[devId];
        }}

        // Render Retail POIs
        poiData.forEach(poi => {{
            const circle = L.circle([poi.lat, poi.lon], {{
                color: '#f59e0b',
                fillColor: '#f59e0b',
                fillOpacity: 0.15,
                weight: 1.5,
                radius: poi.radius
            }}).bindPopup(`<strong>${{poi.name}}</strong><br>Category: ${{poi.category}}<br>Geofence Radius: ${{poi.radius}}m`);
            poiGroup.addLayer(circle);

            const marker = L.circleMarker([poi.lat, poi.lon], {{
                color: '#fbbf24',
                fillColor: '#f59e0b',
                fillOpacity: 0.9,
                radius: 4
            }}).bindTooltip(poi.name, {{ permanent: false, direction: 'top' }});
            poiGroup.addLayer(marker);
        }});

        function renderData(dataToRender) {{
            pointGroup.clearLayers();
            pathGroup.clearLayers();
            if (heatLayer) map.removeLayer(heatLayer);

            const heatPoints = [];
            const deviceTracks = {{}};

            dataToRender.forEach(r => {{
                // Heatmap point: [lat, lng, intensity]
                heatPoints.push([r.Lat, r.Long, r.MovementState === 'DWELLING' ? 1.0 : 0.5]);

                // Point marker
                const color = getDeviceColor(r.DeviceID);
                const marker = L.circleMarker([r.Lat, r.Long], {{
                    radius: r.MovementState === 'DWELLING' ? 5 : 4,
                    fillColor: color,
                    color: '#ffffff',
                    weight: 0.5,
                    opacity: 0.9,
                    fillOpacity: 0.8
                }}).bindPopup(`
                    <strong>Device:</strong> ${{r.DeviceID}}<br>
                    <strong>Timestamp:</strong> ${{r.Timestamp}}<br>
                    <strong>State:</strong> ${{r.MovementState}}<br>
                    <strong>Speed:</strong> ${{r.Speed_mps}} m/s<br>
                    <strong>Nearest Store:</strong> ${{r.NearestPOI}}<br>
                    <strong>Dwell Time:</strong> ${{Math.round(r.DwellTimeSec / 60)}} min
                `);
                pointGroup.addLayer(marker);

                // Group by device for trajectories
                if (!deviceTracks[r.DeviceID]) deviceTracks[r.DeviceID] = [];
                deviceTracks[r.DeviceID].push([r.Lat, r.Long]);
            }});

            // Draw Trajectory Lines
            for (const [devId, coords] of Object.entries(deviceTracks)) {{
                if (coords.length > 1) {{
                    const poly = L.polyline(coords, {{
                        color: getDeviceColor(devId),
                        weight: 2,
                        opacity: 0.65,
                        dashArray: '4, 4'
                    }});
                    pathGroup.addLayer(poly);
                }}
            }}

            // Render Heatmap
            heatLayer = L.heatLayer(heatPoints, {{
                radius: 20,
                blur: 15,
                maxZoom: 17,
                gradient: {{0.2: '#0284c7', 0.5: '#10b981', 0.8: '#f59e0b', 1.0: '#ef4444'}}
            }});
            if (document.getElementById('toggle-heat').checked) {{
                heatLayer.addTo(map);
            }}

            document.getElementById('stat-pings').innerText = dataToRender.length.toLocaleString();
        }}

        // Initial render
        renderData(gpsData);

        // UI Event Handlers
        document.getElementById('toggle-points').addEventListener('change', e => {{
            if (e.target.checked) map.addLayer(pointGroup); else map.removeLayer(pointGroup);
        }});
        document.getElementById('toggle-paths').addEventListener('change', e => {{
            if (e.target.checked) map.addLayer(pathGroup); else map.removeLayer(pathGroup);
        }});
        document.getElementById('toggle-pois').addEventListener('change', e => {{
            if (e.target.checked) map.addLayer(poiGroup); else map.removeLayer(poiGroup);
        }});
        document.getElementById('toggle-heat').addEventListener('change', e => {{
            if (heatLayer) {{
                if (e.target.checked) map.addLayer(heatLayer); else map.removeLayer(heatLayer);
            }}
        }});

        // Filter by Device
        document.getElementById('device-select').addEventListener('change', e => {{
            const selected = e.target.value;
            if (selected === 'ALL') {{
                renderData(gpsData);
            }} else {{
                renderData(gpsData.filter(r => r.DeviceID === selected));
            }}
        }});

        // Time Slider Scrubber
        const slider = document.getElementById('time-slider');
        const timeLbl = document.getElementById('current-time-lbl');
        slider.addEventListener('input', e => {{
            const maxIdx = parseInt(e.target.value);
            const subset = gpsData.slice(0, maxIdx + 1);
            if (subset.length > 0) {{
                timeLbl.innerText = subset[subset.length - 1].Timestamp;
                renderData(subset);
            }}
        }});

        // Play/Pause Scrubber
        let isPlaying = false;
        let playInterval = null;
        document.getElementById('play-btn').addEventListener('click', e => {{
            isPlaying = !isPlaying;
            if (isPlaying) {{
                e.target.innerText = 'Pause';
                playInterval = setInterval(() => {{
                    let cur = parseInt(slider.value);
                    if (cur >= gpsData.length - 1) cur = 0;
                    slider.value = cur + 20;
                    slider.dispatchEvent(new Event('input'));
                }}, 300);
            }} else {{
                e.target.innerText = 'Play';
                clearInterval(playInterval);
            }}
        }});

        document.getElementById('reset-btn').addEventListener('click', () => {{
            isPlaying = false;
            clearInterval(playInterval);
            document.getElementById('play-btn').innerText = 'Play';
            slider.value = gpsData.length - 1;
            timeLbl.innerText = 'Full Window';
            renderData(gpsData);
        }});
    </script>
</body>
</html>
"""
        html_path = self.output_dir / "kepler_mobility_map.html"
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        logger.info(f"Kepler configuration exported to: {config_path}")
        logger.info(f"Interactive Kepler mobility map generated at: {html_path}")

        return html_path, config_path


def main():
    parser = argparse.ArgumentParser(description="GeoPulse Kepler.gl Geospatial Map Builder")
    parser.add_argument(
        "--file",
        type=str,
        default=None,
        help="Input GPS CSV file (defaults to data/sample/sample_gps_pings.csv)",
    )
    parser.add_argument(
        "--max-records",
        type=int,
        default=3000,
        help="Maximum records to visualize on map (default: 3000)",
    )
    args = parser.parse_args()

    input_file = Path(args.file) if args.file else (SAMPLE_DATA_DIR / "sample_gps_pings.csv")
    if not input_file.exists():
        input_file = RAW_DATA_DIR / "gps_telemetry_standard.csv"

    builder = KeplerMapBuilder(input_file)
    html_path, config_path = builder.generate_html_map(max_records=args.max_records)

    print("\n" + "=" * 65)
    print("GEOPULSE KEPLER.GL GEOSPATIAL VISUALIZATION")
    print("=" * 65)
    print(f"Interactive HTML Map : {html_path}")
    print(f"Kepler.gl JSON Config: {config_path}")
    print("\nHow to open:")
    print(f"  Double-click or open in browser: {html_path.resolve()}")
    print("  Or upload dataset + kepler_config.json to: https://kepler.gl/demo")
    print("=" * 65 + "\n")


if __name__ == "__main__":
    main()
