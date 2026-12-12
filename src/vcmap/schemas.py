"""Shared constants, configuration and table schemas for vcmap.

Every hand-off between pipeline stages is a pandas DataFrame with the exact column
names defined here. The order of PRESSURES and DEPENDENCIES matches the column order of
the original workbook, so positional fixtures (lists of 38 values) line up.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------------------
# ENCORE dimensions: 13 pressures + 25 dependencies = 38
# --------------------------------------------------------------------------------------

PRESSURES: tuple[str, ...] = (
    "disturbances",
    "area_freshwater_use",
    "emissions_ghg",
    "area_seabed_use",
    "emissions_non_ghg_air",
    "other_biotic_extraction",
    "other_abiotic_extraction",
    "emissions_toxic_soil_water",
    "emissions_nutrient_soil_water",
    "solid_waste",
    "area_land_use",
    "volume_water_use",
    "invasive_species",
)

DEPENDENCIES: tuple[str, ...] = (
    "other_provisioning",
    "biomass_provisioning",
    "solid_waste_remediation",
    "soil_sediment_retention",
    "water_purification",
    "soil_quality_regulation",
    "dilution_atmosphere_ecosystems",
    "biological_control",
    "air_filtration",
    "flood_mitigation",
    "genetic_material",
    "global_climate_regulation",
    "water_supply",
    "nursery_habitat_maintenance",
    "noise_attenuation",
    "mediation_sensory_impacts",
    "local_climate_regulation",
    "pollination",
    "storm_mitigation",
    "water_flow_regulation",
    "rainfall_pattern_regulation",
    "recreation_services",
    "visual_amenity",
    "education_research",
    "spiritual_artistic_symbolic",
)

DIMENSIONS: tuple[str, ...] = PRESSURES + DEPENDENCIES

DIMENSION_LABELS: dict[str, str] = {
    "disturbances": "Disturbances (e.g. noise, light)",
    "area_freshwater_use": "Area of freshwater use",
    "emissions_ghg": "Emissions of GHG",
    "area_seabed_use": "Area of seabed use",
    "emissions_non_ghg_air": "Emissions of non-GHG air pollutants",
    "other_biotic_extraction": "Other biotic resource extraction",
    "other_abiotic_extraction": "Other abiotic resource extraction",
    "emissions_toxic_soil_water": "Emissions of toxic soil and water pollutants",
    "emissions_nutrient_soil_water": "Emissions of nutrient soil and water pollutants",
    "solid_waste": "Generation and release of solid waste",
    "area_land_use": "Area of land use",
    "volume_water_use": "Volume of water use",
    "invasive_species": "Introduction of invasive species",
    "other_provisioning": "Other provisioning services",
    "biomass_provisioning": "Biomass provisioning",
    "solid_waste_remediation": "Solid waste remediation",
    "soil_sediment_retention": "Soil and sediment retention",
    "water_purification": "Water purification",
    "soil_quality_regulation": "Soil quality regulation",
    "dilution_atmosphere_ecosystems": "Dilution by atmosphere and ecosystems",
    "biological_control": "Biological control",
    "air_filtration": "Air filtration",
    "flood_mitigation": "Flood mitigation services",
    "genetic_material": "Genetic material",
    "global_climate_regulation": "Global climate regulation",
    "water_supply": "Water supply",
    "nursery_habitat_maintenance": "Nursery population and habitat maintenance",
    "noise_attenuation": "Noise attenuation",
    "mediation_sensory_impacts": "Mediation of sensory impacts",
    "local_climate_regulation": "Local (micro and meso) climate regulation",
    "pollination": "Pollination",
    "storm_mitigation": "Storm mitigation",
    "water_flow_regulation": "Water flow regulation",
    "rainfall_pattern_regulation": "Rainfall pattern regulation",
    "recreation_services": "Recreation related services",
    "visual_amenity": "Visual amenity services",
    "education_research": "Education, scientific and research services",
    "spiritual_artistic_symbolic": "Spiritual, artistic and symbolic services",
}

KIND: dict[str, Literal["pressure", "dependency"]] = {
    **{d: "pressure" for d in PRESSURES},
    **{d: "dependency" for d in DEPENDENCIES},
}

assert len(PRESSURES) == 13
assert len(DEPENDENCIES) == 25
assert len(DIMENSIONS) == 38 == len(set(DIMENSIONS))
assert set(DIMENSION_LABELS) == set(DIMENSIONS) == set(KIND)

# --------------------------------------------------------------------------------------
# OECD ICIO sectors (50) and split areas
# --------------------------------------------------------------------------------------

ICIO_SECTORS: dict[str, str] = {
    "A01": "Agriculture and hunting",
    "A02": "Forestry and logging",
    "A03": "Fishing and aquaculture",
    "B05": "Mining of coal and lignite",
    "B06": "Extraction of crude petroleum and natural gas",
    "B07": "Mining of metal ores",
    "B08": "Other mining and quarrying",
    "B09": "Mining support service activities",
    "C10T12": "Manufacture of food products; beverages and tobacco products",
    "C13T15": "Manufacture of textiles, wearing apparel, leather and related products",
    "C16": "Manufacture of wood and of products of wood and cork",
    "C17_18": "Manufacture of paper and paper products; Printing and reproduction of recorded media",
    "C19": "Manufacture of coke and refined petroleum products",
    "C20": "Manufacture of chemicals and chemical products",
    "C21": "Manufacture of basic pharmaceutical products and pharmaceutical preparations",
    "C22": "Manufacture of rubber and plastic products",
    "C23": "Manufacture of other non-metallic mineral products",
    "C24A": "Manufacture of basic iron and steel",
    "C24B": "Manufacture of basic precious and other non-ferrous metals",
    "C25": "Manufacture of fabricated metal products",
    "C26": "Manufacture of computer, electronic and optical products",
    "C27": "Manufacture of electrical equipment",
    "C28": "Manufacture of machinery and equipment n.e.c.",
    "C29": "Manufacture of motor vehicles, trailers and semi-trailers",
    "C301": "Building of ships and boats",
    "C302T309": "Manufacture of other transport equipment",
    "C31T33": (
        "Manufacture of furniture; other manufacturing; "
        "repair and installation of machinery and equipment"
    ),
    "D": "Electricity, gas, steam and air conditioning supply",
    "E": "Water supply; sewerage, waste management and remediation activities",
    "F": "Construction",
    "G": "Wholesale and retail trade; repair of motor vehicles and motorcycles",
    "H49": "Land transport and transport via pipelines",
    "H50": "Water transport",
    "H51": "Air transport",
    "H52": "Warehousing and support activities for transportation",
    "H53": "Postal and courier activities",
    "I": "Accommodation and food service activities",
    "J58T60": (
        "Publishing, Motion picture, video, television programme production "
        "and broadcasting activities"
    ),
    "J61": "Telecommunications",
    "J62_63": "Computer programming and information service activities",
    "K": "Financial and insurance activities",
    "L": "Real estate activities",
    "M": "Professional, scientific and technical activities",
    "N": "Administrative and support service activities",
    "O": "Public administration and defence; compulsory social security",
    "P": "Education",
    "Q": "Human health and social work activities",
    "R": "Arts, entertainment and recreation activities",
    "S": "Other service activities",
    "T": (
        "Activities of households as employers; undifferentiated goods- and "
        "services-producing activities of households for own use"
    ),
}
assert len(ICIO_SECTORS) == 50

# In the ICIO 2025 edition, intermediate data for China and Mexico sits in two split areas.
SPLIT_AREAS: dict[str, tuple[str, str]] = {"CHN": ("CN1", "CN2"), "MEX": ("MX1", "MX2")}

Selection = Literal["top_n", "cum_threshold"]
Scope = Literal["all", "domestic"]

# --------------------------------------------------------------------------------------
# Configuration and containers
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RunConfig:
    year: int
    tiers: int = 3
    selection: Selection = "top_n"
    top_n: int = 4
    cum_threshold: float = 0.8
    scope: Scope = "all"
    icio_dir: Path | None = None
    icio_url_template: str | None = None
    cache_dir: Path | None = None
    sector_scores_path: Path | None = None  # None -> bundled table
    encore_path: Path | None = None  # if set, build sector scores from this ENCORE file
    encore_sheet: str | None = None  # sheet name when that workbook has several sheets with ENCORE headers
    out_dir: Path = Path("out")
    formats: tuple[str, ...] = ("xlsx", "html")


@dataclass
class IcioTable:
    year: int
    labels: list[str]  # "AREA_SECTOR", row order == column order, length n (4250)
    areas: list[str]  # per label
    sectors: list[str]  # per label
    Z: np.ndarray  # (n, n) float64 intermediate flows
    x: np.ndarray  # (n,) float64 gross output per industry column


@dataclass
class RunResult:
    config: RunConfig
    assets: pd.DataFrame  # ASSETS_MAPPED
    tiers: pd.DataFrame  # TIERS
    sector_scores: pd.DataFrame  # SECTOR_SCORES
    chain: pd.DataFrame  # CHAIN
    summary: pd.DataFrame  # SUMMARY
    totals: pd.DataFrame  # TOTALS
    contributions: pd.DataFrame  # CONTRIBUTIONS
    warnings: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------------------
# Column schemas (exact names and order)
# --------------------------------------------------------------------------------------

ASSETS_IN: list[str] = ["asset_id", "asset_name", "isic_code", "country", "weight"]  # weight optional
ASSETS_MAPPED: list[str] = ASSETS_IN + ["division", "icio_sector", "area", "focal"]  # focal = area_sector

# tier: int 1..k, rank: int 1.., value/share/cum_share/tier_total: float64
TIERS: list[str] = [
    "focal",
    "tier",
    "rank",
    "sector",
    "sector_name",
    "value",
    "share",
    "cum_share",
    "tier_total",
]

# SECTOR_SCORES: index = ICIO sector code (name SECTOR_SCORES_INDEX); columns = DIMENSIONS
# (int 0..5) followed by "n_activities".
SECTOR_SCORES_INDEX = "sector"

# ENCORE_ACTIVITIES: these columns, then DIMENSIONS (float64, NaN = N/A, ND or blank), then "n_nd".
ENCORE_ACTIVITIES: list[str] = ["isic_code", "division", "group", "level"]

# CHAIN: one row per asset x kept tier row; DIMENSIONS are int scores.
CHAIN: list[str] = ["asset_id", "focal", "tier", "rank", "sector", "share", *DIMENSIONS]

SUMMARY: list[str] = [
    "asset_id",
    "dimension",
    "kind",
    "cumulative",
    "maximum",
    "weighted",
    "weighted_norm",
]

CONTRIBUTIONS: list[str] = ["asset_id", "sector", "sector_name", "share_sum", "share_norm"]


def totals_columns(tiers: int = 3) -> list[str]:
    """TOTALS columns for a run with `tiers` tiers (one coverage column per tier)."""
    return [
        "asset_id",
        "kind",
        "total_cumulative",
        "total_maximum",
        "total_weighted",
        "total_weighted_norm",
        "captured_share_sum",
        *[f"coverage_tier{t}" for t in range(1, tiers + 1)],
    ]


TOTALS: list[str] = totals_columns(3)


def validate(df: pd.DataFrame, columns: list[str], name: str) -> None:
    """Raise ValueError naming the missing columns; extra columns are allowed."""
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise ValueError(f"{name}: missing columns {missing}")
