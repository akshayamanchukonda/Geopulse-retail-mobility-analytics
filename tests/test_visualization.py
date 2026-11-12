"""
Unit Tests for Kepler.gl Visualization Generation
Validates Kepler JSON schema conformity, HTML map generation, and layer structure.
"""

import json
import tempfile
import unittest
from pathlib import Path

from config.settings import SAMPLE_DATA_DIR
from src.visualization.create_kepler_map import KeplerMapBuilder


class TestVisualization(unittest.TestCase):
    """Test suite for KeplerMapBuilder."""

    def test_kepler_config_schema(self):
        """Verify Kepler JSON configuration adheres to expected schema structure."""
        builder = KeplerMapBuilder(SAMPLE_DATA_DIR / "sample_gps_pings.csv")
        config = builder.build_kepler_config()

        self.assertIn("version", config)
        self.assertEqual(config["version"], "v1")
        self.assertIn("config", config)
        vis_state = config["config"]["visState"]
        self.assertIn("layers", vis_state)
        self.assertIn("filters", vis_state)

        # Check layers: Point layer and Heatmap layer
        layer_types = [layer["type"] for layer in vis_state["layers"]]
        self.assertIn("point", layer_types)
        self.assertIn("heatmap", layer_types)

    def test_generate_html_map(self):
        """Verify standalone HTML map generation and asset creation."""
        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir)
            sample_file = SAMPLE_DATA_DIR / "sample_gps_pings.csv"
            builder = KeplerMapBuilder(sample_file, output_dir=out_dir)

            html_path, json_path = builder.generate_html_map(max_records=50)

            self.assertTrue(html_path.exists())
            self.assertTrue(json_path.exists())

            # Check JSON is valid
            with open(json_path, "r", encoding="utf-8") as f:
                loaded_json = json.load(f)
                self.assertEqual(loaded_json["version"], "v1")

            # Check HTML contains essential map elements
            with open(html_path, "r", encoding="utf-8") as f:
                html_text = f.read()
                self.assertIn("GeoPulse Mobility Explorer", html_text)
                self.assertIn("leaflet.js", html_text)
                self.assertIn("DEV_000001", html_text)
                self.assertIn("POI_MACYS_01", html_text)


if __name__ == "__main__":
    unittest.main()
