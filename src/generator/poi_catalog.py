"""
Retail Point of Interest (POI) Catalog
Defines the study zone, retail POIs, geofences, and store characteristics.
"""

from dataclasses import dataclass, asdict
import csv
import os
from typing import List, Optional, Tuple
from src.utils.geo_utils import haversine_distance_meters


@dataclass
class RetailPOI:
    """Represents a retail establishment or transit anchor in the study zone."""

    poi_id: str
    poi_name: str
    category: str
    latitude: float
    longitude: float
    radius_meters: float
    floor_levels: int
    base_dwell_min_minutes: float
    base_dwell_max_minutes: float
    visit_probability: float

    def contains_point(self, lat: float, lon: float) -> bool:
        """Check if coordinates fall within POI geofence radius."""
        return haversine_distance_meters(self.latitude, self.longitude, lat, lon) <= self.radius_meters


# Default Retail Study Zone: Herald Square Commercial & Retail Corridor, NYC
# A high-density hyper-local shopping district with flagship stores, food, and transit
DEFAULT_POIS: List[RetailPOI] = [
    RetailPOI(
        poi_id="POI_MACYS_01",
        poi_name="Macy's Herald Square Flagship",
        category="Department Store",
        latitude=40.750800,
        longitude=-73.989200,
        radius_meters=55.0,
        floor_levels=9,
        base_dwell_min_minutes=25.0,
        base_dwell_max_minutes=75.0,
        visit_probability=0.25,
    ),
    RetailPOI(
        poi_id="POI_APPLE_02",
        poi_name="Apple Store Retail",
        category="Electronics",
        latitude=40.749600,
        longitude=-73.987800,
        radius_meters=30.0,
        floor_levels=2,
        base_dwell_min_minutes=15.0,
        base_dwell_max_minutes=45.0,
        visit_probability=0.20,
    ),
    RetailPOI(
        poi_id="POI_ZARA_03",
        poi_name="Zara Herald Square",
        category="Fashion Apparel",
        latitude=40.750200,
        longitude=-73.988500,
        radius_meters=35.0,
        floor_levels=3,
        base_dwell_min_minutes=15.0,
        base_dwell_max_minutes=40.0,
        visit_probability=0.22,
    ),
    RetailPOI(
        poi_id="POI_TARGET_04",
        poi_name="Target Herald Square",
        category="General Merchandise",
        latitude=40.749200,
        longitude=-73.989800,
        radius_meters=40.0,
        floor_levels=2,
        base_dwell_min_minutes=10.0,
        base_dwell_max_minutes=35.0,
        visit_probability=0.24,
    ),
    RetailPOI(
        poi_id="POI_SEPHORA_05",
        poi_name="Sephora 34th Street",
        category="Beauty & Cosmetics",
        latitude=40.750600,
        longitude=-73.987400,
        radius_meters=25.0,
        floor_levels=1,
        base_dwell_min_minutes=12.0,
        base_dwell_max_minutes=30.0,
        visit_probability=0.18,
    ),
    RetailPOI(
        poi_id="POI_STARBUCKS_06",
        poi_name="Starbucks Reserve & Cafe",
        category="Food & Beverage",
        latitude=40.751200,
        longitude=-73.988100,
        radius_meters=20.0,
        floor_levels=1,
        base_dwell_min_minutes=8.0,
        base_dwell_max_minutes=25.0,
        visit_probability=0.30,
    ),
    RetailPOI(
        poi_id="POI_NIKE_07",
        poi_name="Nike NYC House of Innovation",
        category="Sportswear & Footwear",
        latitude=40.751600,
        longitude=-73.986800,
        radius_meters=35.0,
        floor_levels=5,
        base_dwell_min_minutes=20.0,
        base_dwell_max_minutes=50.0,
        visit_probability=0.19,
    ),
    RetailPOI(
        poi_id="POI_SHAKE_SHACK_08",
        poi_name="Shake Shack Herald Center",
        category="Fast Casual Dining",
        latitude=40.749900,
        longitude=-73.988900,
        radius_meters=25.0,
        floor_levels=1,
        base_dwell_min_minutes=15.0,
        base_dwell_max_minutes=35.0,
        visit_probability=0.22,
    ),
    RetailPOI(
        poi_id="POI_SUBWAY_HUB_09",
        poi_name="34th St – Herald Square Transit Station",
        category="Public Transit Hub",
        latitude=40.749800,
        longitude=-73.987900,
        radius_meters=50.0,
        floor_levels=3,
        base_dwell_min_minutes=3.0,
        base_dwell_max_minutes=10.0,
        visit_probability=0.45,
    ),
    RetailPOI(
        poi_id="POI_PARKING_GARAGE_10",
        poi_name="Herald Center Parking Garage",
        category="Parking Facility",
        latitude=40.749100,
        longitude=-73.988400,
        radius_meters=35.0,
        floor_levels=6,
        base_dwell_min_minutes=5.0,
        base_dwell_max_minutes=120.0,
        visit_probability=0.25,
    ),
]


class POICatalog:
    """Manages the catalog of retail POIs for mobility modeling and spatial lookups."""

    def __init__(self, pois: Optional[List[RetailPOI]] = None):
        self.pois: List[RetailPOI] = pois if pois is not None else list(DEFAULT_POIS)

    def find_nearest_poi(self, lat: float, lon: float) -> Tuple[RetailPOI, float]:
        """
        Find the closest POI and distance in meters to the given coordinate.

        Returns:
            Tuple of (RetailPOI, distance_in_meters)
        """
        best_poi = self.pois[0]
        min_dist = float("inf")
        for poi in self.pois:
            dist = haversine_distance_meters(lat, lon, poi.latitude, poi.longitude)
            if dist < min_dist:
                min_dist = dist
                best_poi = poi
        return best_poi, min_dist

    def get_poi_by_id(self, poi_id: str) -> Optional[RetailPOI]:
        """Retrieve a POI by its unique ID."""
        for poi in self.pois:
            if poi.poi_id == poi_id:
                return poi
        return None

    def export_to_csv(self, filepath: str) -> str:
        """Export the POI catalog to a reference CSV file."""
        os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
        with open(filepath, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "poi_id",
                    "poi_name",
                    "category",
                    "latitude",
                    "longitude",
                    "radius_meters",
                    "floor_levels",
                    "base_dwell_min_minutes",
                    "base_dwell_max_minutes",
                    "visit_probability",
                ],
            )
            writer.writeheader()
            for poi in self.pois:
                writer.writerow(asdict(poi))
        return filepath
