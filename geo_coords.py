"""
Geographic coordinate conversion module for Marine Biology, Aquaculture,
Fisheries & Operational Oceanography.
"""

import re


def dd_to_dms(val: float, is_lat: bool = True):
    """Convert Decimal Degrees (DD) to Degrees, Minutes, Seconds (DMS)."""
    hemi = ("N" if val >= 0 else "S") if is_lat else ("E" if val >= 0 else "W")
    abs_v = abs(val)
    d = int(abs_v)
    m_full = (abs_v - d) * 60
    m = int(m_full)
    s = (m_full - m) * 60
    if round(s, 2) >= 60.0:
        s = 0.0
        m += 1
    if m >= 60:
        m = 0
        d += 1
    formatted = f"{d}° {m:02d}' {s:05.2f}\" {hemi}"
    return d, m, s, hemi, formatted


def dd_to_dmm(val: float, is_lat: bool = True):
    """Convert Decimal Degrees (DD) to Degrees & Decimal Minutes (DMM - Nautical GPS)."""
    hemi = ("N" if val >= 0 else "S") if is_lat else ("E" if val >= 0 else "W")
    abs_v = abs(val)
    d = int(abs_v)
    m = (abs_v - d) * 60
    if round(m, 4) >= 60.0:
        m = 0.0
        d += 1
    formatted = f"{d}° {m:06.3f}' {hemi}"
    return d, m, hemi, formatted


def dd_to_cardinal(val: float, is_lat: bool = True, decimals: int = 6):
    """Return cardinal coordinate notation with N S E W (e.g. 37.015000° N, 7.935000° W)."""
    hemi = ("N" if val >= 0 else "S") if is_lat else ("E" if val >= 0 else "W")
    return f"{abs(val):.{decimals}f}° {hemi}"


def dms_to_dd(d: int, m: int, s: float, hemi: str) -> float:
    """Convert DMS to signed Decimal Degrees (DD)."""
    dd = float(d) + float(m) / 60.0 + float(s) / 3600.0
    return -dd if hemi.upper() in ["S", "W"] else dd


def dmm_to_dd(d: int, m: float, hemi: str) -> float:
    """Convert DMM to signed Decimal Degrees (DD)."""
    dd = float(d) + float(m) / 60.0
    return -dd if hemi.upper() in ["S", "W"] else dd


def parse_coordinate_string(text: str):
    """
    Flexible coordinate string parser supporting:
    - '37.015, -7.935'
    - '37.015 N, 7.935 W' or '37.015N 7.935W'
    - '37° 00' 54" N, 7° 56' 06" W'
    - '37 00.900 N, 7 56.100 W'
    """
    if not text:
        return None

    cleaned = text.strip().replace(";", ",").replace("\t", " ")

    m_dms = re.search(
        r"(\d+)\s*°?\s*(\d+)\s*[\'′]?\s*(\d+(?:\.\d+)?)\s*[\"″]?\s*([NSns])"
        r"[\s,;]*"
        r"(\d+)\s*°?\s*(\d+)\s*[\'′]?\s*(\d+(?:\.\d+)?)\s*[\"″]?\s*([EWew])",
        cleaned,
    )
    if m_dms:
        lat = dms_to_dd(
            int(m_dms.group(1)),
            int(m_dms.group(2)),
            float(m_dms.group(3)),
            m_dms.group(4),
        )
        lon = dms_to_dd(
            int(m_dms.group(5)),
            int(m_dms.group(6)),
            float(m_dms.group(7)),
            m_dms.group(8),
        )
        return lat, lon

    m_dmm = re.search(
        r"(\d+)\s*°?\s*(\d+(?:\.\d+)?)\s*[\'′]?\s*([NSns])"
        r"[\s,;]*"
        r"(\d+)\s*°?\s*(\d+(?:\.\d+)?)\s*[\'′]?\s*([EWew])",
        cleaned,
    )
    if m_dmm:
        lat = dmm_to_dd(
            int(m_dmm.group(1)), float(m_dmm.group(2)), m_dmm.group(3)
        )
        lon = dmm_to_dd(
            int(m_dmm.group(4)), float(m_dmm.group(5)), m_dmm.group(6)
        )
        return lat, lon

    m_dd_card = re.search(
        r"(\d+(?:\.\d+)?)\s*°?\s*([NSns])[\s,;]*(\d+(?:\.\d+)?)\s*°?\s*([EWew])",
        cleaned,
    )
    if m_dd_card:
        lat = float(m_dd_card.group(1)) * (
            -1 if m_dd_card.group(2).upper() == "S" else 1
        )
        lon = float(m_dd_card.group(3)) * (
            -1 if m_dd_card.group(4).upper() == "W" else 1
        )
        return lat, lon

    m_num = re.search(
        r"([+-]?\d+(?:\.\d+)?)\s*[\s,;]\s*([+-]?\d+(?:\.\d+)?)", cleaned
    )
    if m_num:
        lat = float(m_num.group(1))
        lon = float(m_num.group(2))
        if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
            return lat, lon

    return None


PRESET_LOCATIONS = {
    "Custom / Map Click": None,
    "🇵🇹 Ria Formosa Lagoon (Algarve Aquaculture Hub)": (36.9850, -7.9250),
    "🇵🇹 Algarve South Shelf (Offshore Cages)": (36.8500, -8.1500),
    "🇵🇹 Nazaré Submarine Canyon (Buoy)": (39.5500, -9.2000),
    "🇵🇹 Faial–Pico Channel (Azores Pelagic)": (38.5200, -28.5800),
    "🇪🇸 Ría de Arousa (Galicia Mussel Rafts)": (42.5400, -8.9300),
    "🇪🇸 Strait of Gibraltar / Alboran Sea": (36.0200, -5.2500),
    "🇫🇷 Rade de Brest (Brittany Marine Hub)": (48.3500, -4.4800),
    "🇫🇷 Golfe du Lion (Mediterranean Shelf)": (43.1500, 3.4500),
    "🇳🇴 Hardangerfjord (Salmon Aquaculture)": (60.1500, 6.0200),
}
