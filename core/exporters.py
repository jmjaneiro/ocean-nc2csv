"""
Pure-Python tabular and GIS exporters for OceanNC Studio by Tysera:
- CSV (custom delimiter & decimal formatting, UTF-8 BOM for European Excel)
- Multi-tab Excel (.xlsx) with Ocean_Data, Summary_Stats, and Provenance_Citation
- OGC GeoPackage (.gpkg) built directly with sqlite3 + struct (zero GDAL bloat)
- GeoJSON (RFC 7946)
"""

from datetime import datetime, timezone
import io
import json
import os
import sqlite3
import struct
import tempfile

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

MAX_XLSX_ROWS = 250_000
MAX_GPKG_ROWS = 100_000
MAX_GEOJSON_ROWS = 25_000

GPKG_APPLICATION_ID = 1196444487  # "GPKG"
GPKG_USER_VERSION = 10200  # GeoPackage v1.2.0


def export_csv_bytes(df: pd.DataFrame, sep: str = ",", decimal: str = ".") -> bytes:
    """Serialize DataFrame to UTF-8 BOM CSV bytes."""
    buf = io.StringIO()
    df.to_csv(buf, sep=sep, decimal=decimal, index=False)
    return buf.getvalue().encode("utf-8-sig")


def _clean_cell_value(val):
    """Convert numpy/pandas scalars into native Python types safe for openpyxl/sqlite/json."""
    if pd.isna(val):
        return None
    if isinstance(val, (np.integer,)):
        return int(val)
    if isinstance(val, (np.floating,)):
        v = float(val)
        return None if not np.isfinite(v) else v
    if isinstance(val, (pd.Timestamp, np.datetime64)):
        return pd.Timestamp(val).isoformat()
    return val


def export_xlsx_bytes(
    df: pd.DataFrame,
    summary_df: pd.DataFrame,
    provenance: dict,
    sponsor: dict,
    lang: str = "en",
) -> tuple[bytes, bool]:
    """
    Build a 3-sheet formatted Excel workbook (.xlsx).
    Returns (xlsx_bytes, was_truncated_to_cap).
    """
    truncated = len(df) > MAX_XLSX_ROWS
    df_out = df.iloc[:MAX_XLSX_ROWS].copy()

    wb = Workbook()
    navy_fill = PatternFill("solid", fgColor="061117")
    accent_fill = PatternFill("solid", fgColor="0D2847")
    header_font = Font(name="Calibri", size=11, bold=True, color="38E8FF")
    title_font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")

    # Sheet 1: Ocean_Data
    ws_data = wb.active
    ws_data.title = "Ocean_Data"
    cols = list(df_out.columns)
    ws_data.append(cols)
    for col_idx in range(1, len(cols) + 1):
        cell = ws_data.cell(row=1, column=col_idx)
        cell.fill = navy_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws_data.freeze_panes = "A2"

    for row_tuple in df_out.itertuples(index=False, name=None):
        ws_data.append([_clean_cell_value(v) for v in row_tuple])

    # Sheet 2: Summary_Stats
    ws_stats = wb.create_sheet("Summary_Stats")
    if summary_df is not None and not summary_df.empty:
        stats_reset = summary_df.reset_index()
        s_cols = [str(c) for c in stats_reset.columns]
        ws_stats.append(s_cols)
        for col_idx in range(1, len(s_cols) + 1):
            c = ws_stats.cell(row=1, column=col_idx)
            c.fill = accent_fill
            c.font = header_font
        for row_tuple in stats_reset.itertuples(index=False, name=None):
            ws_stats.append([_clean_cell_value(v) for v in row_tuple])
    else:
        ws_stats.append(["No numeric summary columns available."])

    # Sheet 3: Provenance_Citation
    ws_prov = wb.create_sheet("Provenance_Citation")
    ws_prov.append(["BlueData • OceanNC Studio by Tysera — Data Provenance & Attribution", ""])
    ws_prov.merge_cells("A1:B1")
    ws_prov["A1"].fill = navy_fill
    ws_prov["A1"].font = title_font
    ws_prov["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws_prov.row_dimensions[1].height = 28

    sponsor_name = sponsor.get("name", "Tysera Open Science")
    sponsor_cat = sponsor.get("category", "")
    rows_meta = [
        ("Generated UTC", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")),
        ("Platform", "BlueData • OceanNC Studio (by Tysera EnvBI — https://tysera.com)"),
        ("Technology Partner", f"{sponsor_name} ({sponsor_cat})" if sponsor_cat else sponsor_name),
        ("Source File / Grid", str(provenance.get("source_file", "N/A"))),
        ("Rows Exported", str(len(df_out))),
        ("Truncated to 250k Cap", "Yes" if truncated else "No"),
        ("Language", lang.upper()),
        ("Global Title", str(provenance.get("title", "-"))),
        ("Institution / Origin", str(provenance.get("institution", "-"))),
        (
            "Suggested Citation",
            "Generated with BlueData • OceanNC Studio by Tysera (https://tysera.com). Verify original dataset license (e.g., Copernicus Marine / NOAA / ERA5) for publication.",
        ),
    ]
    for k, v in rows_meta:
        ws_prov.append([k, v])
    ws_prov.column_dimensions["A"].width = 28
    ws_prov.column_dimensions["B"].width = 88

    out_buf = io.BytesIO()
    wb.save(out_buf)
    return out_buf.getvalue(), truncated


def _wkb_gpkg_point(lon: float, lat: float, srs_id: int = 4326) -> bytes:
    """
    Build an OGC GeoPackage StandardGeoPackageBinary Point blob:
    magic 'GP' + version 0 + flags 0x01 (little-endian, no envelope) + srs_id (int32)
    + WKB Point (byteOrder=1, type=1, x=lon, y=lat).
    """
    return (
        b"GP\x00\x01"
        + struct.pack("<i", srs_id)
        + b"\x01"
        + struct.pack("<Idd", 1, float(lon), float(lat))
    )


def _sqlite_col_type(series: pd.Series) -> str:
    if pd.api.types.is_integer_dtype(series.dtype):
        return "INTEGER"
    if pd.api.types.is_float_dtype(series.dtype):
        return "REAL"
    return "TEXT"


def _sanitize_sql_ident(name: str, used: set[str]) -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in str(name)).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"col_{cleaned}"
    if cleaned.lower() in {"fid", "geom"}:
        cleaned = f"attr_{cleaned}"
    candidate = cleaned
    idx = 2
    while candidate.lower() in used:
        candidate = f"{cleaned}_{idx}"
        idx += 1
    used.add(candidate.lower())
    return candidate


def export_gpkg_bytes(
    df: pd.DataFrame,
    lat_col: str,
    lon_col: str,
    layer_name: str = "ocean_data",
) -> tuple[bytes, bool]:
    """
    Generate a QGIS/ArcGIS-ready OGC GeoPackage (.gpkg) in pure Python (sqlite3 + struct).
    Returns (gpkg_bytes, was_truncated_to_cap).
    """
    valid_df = df.dropna(subset=[lat_col, lon_col]).copy()
    truncated = len(valid_df) > MAX_GPKG_ROWS
    valid_df = valid_df.iloc[:MAX_GPKG_ROWS]

    used_names = {"fid", "geom"}
    col_mapping = [(col, _sanitize_sql_ident(col, used_names), _sqlite_col_type(valid_df[col])) for col in valid_df.columns]

    min_x = float(valid_df[lon_col].min()) if not valid_df.empty else -180.0
    max_x = float(valid_df[lon_col].max()) if not valid_df.empty else 180.0
    min_y = float(valid_df[lat_col].min()) if not valid_df.empty else -90.0
    max_y = float(valid_df[lat_col].max()) if not valid_df.empty else 90.0

    with tempfile.NamedTemporaryFile(delete=False, suffix=".gpkg") as tmp:
        tmp_path = tmp.name

    try:
        conn = sqlite3.connect(tmp_path)
        cur = conn.cursor()
        cur.execute(f"PRAGMA application_id = {GPKG_APPLICATION_ID}")
        cur.execute(f"PRAGMA user_version = {GPKG_USER_VERSION}")

        cur.execute(
            """
            CREATE TABLE gpkg_spatial_ref_sys (
                srs_name TEXT NOT NULL,
                srs_id INTEGER NOT NULL PRIMARY KEY,
                organization TEXT NOT NULL,
                organization_coordsys_id INTEGER NOT NULL,
                definition TEXT NOT NULL,
                description TEXT
            )
            """
        )
        cur.executemany(
            "INSERT INTO gpkg_spatial_ref_sys VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("Undefined cartesian SRS", -1, "NONE", -1, "undefined", "undefined cartesian coordinate reference system"),
                ("Undefined geographic SRS", 0, "NONE", 0, "undefined", "undefined geographic coordinate reference system"),
                (
                    "WGS 84 geodetic",
                    4326,
                    "EPSG",
                    4326,
                    'GEOGCS["WGS 84",DATUM["WGS_1984",SPHEROID["WGS 84",6378137,298.257223563,AUTHORITY["EPSG","7030"]],AUTHORITY["EPSG","6326"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","4326"]]',
                    "longitude/latitude coordinates in decimal degrees on the WGS 84 spheroid",
                ),
            ],
        )

        cur.execute(
            """
            CREATE TABLE gpkg_contents (
                table_name TEXT NOT NULL PRIMARY KEY,
                data_type TEXT NOT NULL,
                identifier TEXT UNIQUE,
                description TEXT DEFAULT '',
                last_change DATETIME NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                min_x DOUBLE,
                min_y DOUBLE,
                max_x DOUBLE,
                max_y DOUBLE,
                srs_id INTEGER,
                CONSTRAINT fk_gc_r_srs_id FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys(srs_id)
            )
            """
        )

        cur.execute(
            """
            CREATE TABLE gpkg_geometry_columns (
                table_name TEXT NOT NULL,
                column_name TEXT NOT NULL,
                geometry_type_name TEXT NOT NULL,
                srs_id INTEGER NOT NULL,
                z TINYINT NOT NULL,
                m TINYINT NOT NULL,
                CONSTRAINT pk_geom_cols PRIMARY KEY (table_name, column_name),
                CONSTRAINT fk_gc_tn FOREIGN KEY (table_name) REFERENCES gpkg_contents(table_name),
                CONSTRAINT fk_gc_srs FOREIGN KEY (srs_id) REFERENCES gpkg_spatial_ref_sys(srs_id)
            )
            """
        )

        attr_defs = ", ".join([f'"{sql_col}" {sql_type}' for _, sql_col, sql_type in col_mapping])
        cur.execute(f'CREATE TABLE "{layer_name}" (fid INTEGER PRIMARY KEY AUTOINCREMENT, geom BLOB, {attr_defs})')

        cur.execute(
            """
            INSERT INTO gpkg_contents (table_name, data_type, identifier, description, min_x, min_y, max_x, max_y, srs_id)
            VALUES (?, 'features', ?, ?, ?, ?, ?, ?, 4326)
            """,
            (
                layer_name,
                layer_name,
                "Generated by BlueData OceanNC Studio (Tysera)",
                min_x,
                min_y,
                max_x,
                max_y,
            ),
        )
        cur.execute(
            """
            INSERT INTO gpkg_geometry_columns (table_name, column_name, geometry_type_name, srs_id, z, m)
            VALUES (?, 'geom', 'POINT', 4326, 0, 0)
            """,
            (layer_name,),
        )

        placeholders = ", ".join(["?"] * (1 + len(col_mapping)))
        col_names_sql = ", ".join(['"geom"'] + [f'"{sql_col}"' for _, sql_col, _ in col_mapping])
        insert_sql = f'INSERT INTO "{layer_name}" ({col_names_sql}) VALUES ({placeholders})'

        lat_idx = list(valid_df.columns).index(lat_col)
        lon_idx = list(valid_df.columns).index(lon_col)

        batch = []
        for row_tuple in valid_df.itertuples(index=False, name=None):
            geom_blob = _wkb_gpkg_point(float(row_tuple[lon_idx]), float(row_tuple[lat_idx]), 4326)
            cleaned_attrs = [_clean_cell_value(v) for v in row_tuple]
            batch.append((geom_blob, *cleaned_attrs))

        cur.executemany(insert_sql, batch)
        conn.commit()
        conn.close()

        with open(tmp_path, "rb") as f:
            return f.read(), truncated
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass


def export_geojson_bytes(df: pd.DataFrame, lat_col: str, lon_col: str) -> tuple[bytes, bool]:
    """Serialize spatial DataFrame into RFC 7946 GeoJSON bytes (capped at 25,000 points)."""
    valid_df = df.dropna(subset=[lat_col, lon_col]).copy()
    truncated = len(valid_df) > MAX_GEOJSON_ROWS
    valid_df = valid_df.iloc[:MAX_GEOJSON_ROWS]

    lat_idx = list(valid_df.columns).index(lat_col)
    lon_idx = list(valid_df.columns).index(lon_col)
    cols = list(valid_df.columns)

    features = []
    for row_tuple in valid_df.itertuples(index=False, name=None):
        lon_v = float(row_tuple[lon_idx])
        lat_v = float(row_tuple[lat_idx])
        props = {
            str(cols[i]): _clean_cell_value(row_tuple[i])
            for i in range(len(cols))
            if i not in (lat_idx, lon_idx)
        }
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon_v, lat_v]},
                "properties": props,
            }
        )

    payload = {
        "type": "FeatureCollection",
        "metadata": {
            "generator": "BlueData • OceanNC Studio by Tysera (https://tysera.com)",
            "crs": "EPSG:4326",
        },
        "features": features,
    }
    return json.dumps(payload, ensure_ascii=False).encode("utf-8"), truncated
