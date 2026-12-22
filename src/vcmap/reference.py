"""Fixed lists: sectors, economies, ENCORE dimensions and the ISIC-to-sector mapping."""

from __future__ import annotations

import re

# ICIO sector code: (official name, short label for charts, ISIC Rev. 4 divisions)
_SECTORS: dict[str, tuple[str, str, str]] = {
    "A01": ("Agriculture and hunting", "Farming", "01"),
    "A02": ("Forestry and logging", "Forestry", "02"),
    "A03": ("Fishing and aquaculture", "Fishing", "03"),
    "B05": ("Mining of coal and lignite", "Coal mining", "05"),
    "B06": ("Extraction of crude petroleum and natural gas", "Oil and gas", "06"),
    "B07": ("Mining of metal ores", "Metal ores", "07"),
    "B08": ("Other mining and quarrying", "Quarrying", "08"),
    "B09": ("Mining support service activities", "Mining support", "09"),
    "C10T12": ("Manufacture of food products; beverages and tobacco products", "Food and drink", "10 11 12"),
    "C13T15": ("Manufacture of textiles, wearing apparel, leather and related products", "Textiles", "13 14 15"),
    "C16": ("Manufacture of wood and of products of wood and cork", "Wood products", "16"),
    "C17_18": (
        "Manufacture of paper and paper products; Printing and reproduction of recorded media",
        "Paper and print",
        "17 18",
    ),
    "C19": ("Manufacture of coke and refined petroleum products", "Refined fuels", "19"),
    "C20": ("Manufacture of chemicals and chemical products", "Chemicals", "20"),
    "C21": ("Manufacture of basic pharmaceutical products and pharmaceutical preparations", "Pharma", "21"),
    "C22": ("Manufacture of rubber and plastic products", "Plastics", "22"),
    "C23": ("Manufacture of other non-metallic mineral products", "Glass and cement", "23"),
    "C24A": ("Manufacture of basic iron and steel", "Iron and steel", ""),
    "C24B": ("Manufacture of basic precious and other non-ferrous metals", "Other metals", ""),
    "C25": ("Manufacture of fabricated metal products", "Metal products", "25"),
    "C26": ("Manufacture of computer, electronic and optical products", "Electronics", "26"),
    "C27": ("Manufacture of electrical equipment", "Electrical gear", "27"),
    "C28": ("Manufacture of machinery and equipment n.e.c.", "Machinery", "28"),
    "C29": ("Manufacture of motor vehicles, trailers and semi-trailers", "Vehicles", "29"),
    "C301": ("Building of ships and boats", "Shipbuilding", ""),
    "C302T309": ("Manufacture of other transport equipment", "Aircraft and rail", ""),
    "C31T33": (
        "Manufacture of furniture; other manufacturing; repair and installation of machinery and equipment",
        "Furniture, repair",
        "31 32 33",
    ),
    "D": ("Electricity, gas, steam and air conditioning supply", "Electricity, gas", "35"),
    "E": ("Water supply; sewerage, waste management and remediation activities", "Water and waste", "36 37 38 39"),
    "F": ("Construction", "Construction", "41 42 43"),
    "G": ("Wholesale and retail trade; repair of motor vehicles and motorcycles", "Wholesale, retail", "45 46 47"),
    "H49": ("Land transport and transport via pipelines", "Road and rail", "49"),
    "H50": ("Water transport", "Shipping", "50"),
    "H51": ("Air transport", "Air transport", "51"),
    "H52": ("Warehousing and support activities for transportation", "Warehousing", "52"),
    "H53": ("Postal and courier activities", "Post", "53"),
    "I": ("Accommodation and food service activities", "Hotels, catering", "55 56"),
    "J58T60": (
        "Publishing, Motion picture, video, television programme production and broadcasting activities",
        "Media",
        "58 59 60",
    ),
    "J61": ("Telecommunications", "Telecoms", "61"),
    "J62_63": ("Computer programming and information service activities", "IT services", "62 63"),
    "K": ("Financial and insurance activities", "Finance", "64 65 66"),
    "L": ("Real estate activities", "Real estate", "68"),
    "M": ("Professional, scientific and technical activities", "Professional services", "69 70 71 72 73 74 75"),
    "N": ("Administrative and support service activities", "Support services", "77 78 79 80 81 82"),
    "O": ("Public administration and defence; compulsory social security", "Government", "84"),
    "P": ("Education", "Education", "85"),
    "Q": ("Human health and social work activities", "Health", "86 87 88"),
    "R": ("Arts, entertainment and recreation activities", "Arts, leisure", "90 91 92 93"),
    "S": ("Other service activities", "Other services", "94 95 96"),
    "T": (
        "Activities of households as employers; undifferentiated goods- and services-producing activities "
        "of households for own use",
        "Households",
        "97 98",
    ),
}

SECTORS: dict[str, str] = {code: name for code, (name, _, _) in _SECTORS.items()}
SHORT_NAMES: dict[str, str] = {code: short for code, (_, short, _) in _SECTORS.items()}

_DIVISION = {division: code for code, (_, _, isic) in _SECTORS.items() for division in isic.split()}
# Two ISIC divisions are split between ICIO sectors, so the 3-digit group decides.
# Casting (243) belongs to both metal sectors unless the 4-digit class says which.
_GROUP = {
    "241": ("C24A",),
    "242": ("C24B",),
    "243": ("C24A", "C24B"),
    "2431": ("C24A",),
    "2432": ("C24B",),
    "301": ("C301",),
    "302": ("C302T309",),
    "303": ("C302T309",),
    "304": ("C302T309",),
    "309": ("C302T309",),
}
# ISIC classes of divisions 01 to 09 as they look once a spreadsheet has dropped the leading zero.
_LOST_ZERO = set(
    "111 112 113 114 115 116 119 121 122 123 124 125 126 127 128 129 130 141 142 143 144 145 146 149 150 161 162 163 "
    "164 170 210 220 230 240 311 312 321 322 510 520 610 620 710 721 729 810 891 892 893 899 910 990".split()
)
_CODE = re.compile(r"(?:[A-U]_)?(\d{1,2})(?:_(\d{1,3}))?(?:_(\d{1,4}))?|(\d{3,4})", re.ASCII)


def sectors_of(isic: str) -> tuple[str, ...]:
    """ICIO sectors of an ISIC Rev. 4 code: plain digits (`1050`) or the ENCORE style (`C_10_105`)."""
    text = str(isic).strip().upper()
    match = _CODE.fullmatch(text)
    if not match:
        raise ValueError(f"cannot read the activity code {isic!r}; use ISIC digits such as 1050 or 10")
    division, group, cls, plain = match.groups()
    if plain:
        if plain in _LOST_ZERO:
            raise ValueError(
                f"activity code {plain} may be 0{plain} without its leading zero; "
                f"write 0{plain} or the division {plain[:2]}"
            )
        levels = [plain[:2], plain[:3], plain]
    else:  # ENCORE drops leading zeros: A_1_11_111 is class 0111
        levels = [part.zfill(size) for part, size in ((division, 2), (group, 3), (cls, 4)) if part]
    division, digits = levels[0], levels[-1]
    if any(not digits.startswith(level) for level in levels):
        raise ValueError(f"activity code {isic!r} contradicts itself")
    if division in _DIVISION:
        return (_DIVISION[division],)
    if division in ("24", "30"):
        if len(digits) == 2:
            return tuple(dict.fromkeys(s for g, found in _GROUP.items() if g.startswith(division) for s in found))
        found = _GROUP.get(digits) or _GROUP.get(digits[:3])
        if found:
            return found
    raise ValueError(f"activity code {isic!r} has no sector in the OECD tables")


def sector_of(activity: str) -> str:
    """The one ICIO sector of a company: an ISIC code, or an ICIO sector code such as `C10T12`."""
    text = str(activity).strip().upper()
    if text in SECTORS:
        return text
    found = sectors_of(text)
    if len(found) > 1:
        raise ValueError(f"activity code {activity!r} covers {' and '.join(found)}; add a digit or name the sector")
    return found[0]


# Economy code: (name, latitude, longitude). Coordinates are rounded and only place the circle on the map.
ECONOMIES: dict[str, tuple[str, float, float]] = {
    "AGO": ("Angola", -12, 18), "ARE": ("United Arab Emirates", 24, 54), "ARG": ("Argentina", -35, -64),
    "AUS": ("Australia", -25, 134), "AUT": ("Austria", 47.5, 14.5), "BEL": ("Belgium", 50.6, 4.6),
    "BGD": ("Bangladesh", 24, 90), "BGR": ("Bulgaria", 42.7, 25.4), "BLR": ("Belarus", 53.5, 28),
    "BRA": ("Brazil", -11, -52), "BRN": ("Brunei Darussalam", 4.5, 114.7), "CAN": ("Canada", 55, -102),
    "CHE": ("Switzerland", 46.8, 8.2), "CHL": ("Chile", -33, -71), "CHN": ("China", 34, 105),
    "CIV": ("Côte d'Ivoire", 7.6, -5.5), "CMR": ("Cameroon", 5.5, 12.4), "COD": ("DR Congo", -3, 23.6),
    "COL": ("Colombia", 4, -73), "CRI": ("Costa Rica", 9.8, -84), "CYP": ("Cyprus", 35, 33),
    "CZE": ("Czechia", 49.8, 15.4), "DEU": ("Germany", 51.2, 10.4), "DNK": ("Denmark", 56, 9.5),
    "EGY": ("Egypt", 26.6, 30), "ESP": ("Spain", 40.2, -3.6), "EST": ("Estonia", 58.7, 25.5),
    "FIN": ("Finland", 63, 26.3), "FRA": ("France", 46.6, 2.4), "GBR": ("United Kingdom", 53.5, -2),
    "GRC": ("Greece", 39.2, 22.5), "HKG": ("Hong Kong, China", 22.3, 114.2), "HRV": ("Croatia", 45.2, 16),
    "HUN": ("Hungary", 47.1, 19.4), "IDN": ("Indonesia", -4, 116), "IND": ("India", 22, 79),
    "IRL": ("Ireland", 53.2, -8), "ISL": ("Iceland", 65, -18.6), "ISR": ("Israel", 31.4, 35),
    "ITA": ("Italy", 42.8, 12.5), "JOR": ("Jordan", 31.2, 36.8), "JPN": ("Japan", 36.5, 138.5),
    "KAZ": ("Kazakhstan", 48, 67), "KHM": ("Cambodia", 12.7, 105), "KOR": ("Korea", 36.4, 127.8),
    "LAO": ("Lao PDR", 18.5, 103.8), "LTU": ("Lithuania", 55.3, 23.9), "LUX": ("Luxembourg", 49.8, 6.1),
    "LVA": ("Latvia", 56.9, 25), "MAR": ("Morocco", 32, -6.3), "MEX": ("Mexico", 24, -102.5),
    "MLT": ("Malta", 35.9, 14.4), "MMR": ("Myanmar", 21, 96.5), "MYS": ("Malaysia", 3.8, 102),
    "NGA": ("Nigeria", 9.6, 8), "NLD": ("Netherlands", 52.2, 5.5), "NOR": ("Norway", 61.5, 9),
    "NZL": ("New Zealand", -41.5, 172.8), "PAK": ("Pakistan", 30, 69.4), "PER": ("Peru", -9.2, -75),
    "PHL": ("Philippines", 12, 122.8), "POL": ("Poland", 52.1, 19.4), "PRT": ("Portugal", 39.6, -8),
    "ROU": ("Romania", 45.9, 25), "RUS": ("Russian Federation", 58, 60), "SAU": ("Saudi Arabia", 24, 44.5),
    "SEN": ("Senegal", 14.4, -14.5), "SGP": ("Singapore", 1.35, 103.8), "STP": ("São Tomé and Príncipe", 0.4, 6.7),
    "SVK": ("Slovak Republic", 48.7, 19.5), "SVN": ("Slovenia", 46.1, 14.8), "SWE": ("Sweden", 61, 15.5),
    "THA": ("Thailand", 15.2, 101), "TUN": ("Tunisia", 34, 9.6), "TUR": ("Türkiye", 39, 35.2),
    "TWN": ("Chinese Taipei", 23.7, 121), "UKR": ("Ukraine", 49, 31.4), "USA": ("United States", 39.5, -98),
    "VNM": ("Viet Nam", 16, 107.8), "ZAF": ("South Africa", -29, 25), "ROW": ("Rest of the world", -38, 72),
}  # fmt: skip

# The OECD publishes China and Mexico in two parts each (exporters under special regimes are separate).
SPLIT_ECONOMIES = {"CN1": "CHN", "CN2": "CHN", "MX1": "MEX", "MX2": "MEX"}

# ENCORE dimensions in the order of the bundled score table.
PRESSURES: dict[str, str] = {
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
}
DEPENDENCIES: dict[str, str] = {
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
DIMENSIONS: dict[str, str] = {**PRESSURES, **DEPENDENCIES}

CAVEAT = (
    "Potential materiality at sector level, per unit of output. "
    "Ratings of N/A and ND (no data) count as 0."
)
SOURCES = (
    "OECD (2025) OECD Inter-Country Input-Output Database, http://oe.cd/icio. "
    "This is an adaptation of an original work by the OECD. The opinions expressed and arguments employed in this "
    "adaptation should not be reported as representing the official views of the OECD or of its Member countries.",
    "ENCORE Partners (Global Canopy, UNEP FI, and UNEP-WCMC) (2024). ENCORE: Exploring Natural Capital "
    "Opportunities, Risks and Exposure. October 2024 version, Cambridge, UK: the ENCORE Partners. "
    "https://encorenature.org, https://doi.org/10.34892/dz3x-y059. Adapted ratings, licensed CC BY-SA 4.0.",
)
