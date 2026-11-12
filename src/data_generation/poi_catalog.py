"""
Retail POI catalog alias for src.data_generation module.
Seamlessly imports and re-exports POICatalog and RetailPOI from src.generator.poi_catalog.
"""

from src.generator.poi_catalog import RetailPOI, POICatalog, DEFAULT_POIS

__all__ = ["RetailPOI", "POICatalog", "DEFAULT_POIS"]
