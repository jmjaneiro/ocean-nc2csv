"""
4D Field Sample Match-up Engine for Marine Biology, Telemetry, Fisheries & Aquaculture.
Interpolates field logs (timestamp, lat, lon, [depth]) onto an xarray ocean grid,
with automatic nearest-wet-cell recovery for nearshore/estuarine stations.
"""

import io
import math
import numpy as np
import pandas as pd
import xarray as xr

from core.netcdf_engine import find_dimension

MAX_FREE_MATCHUP_ROWS = 2000


def generate_demo_field_samples() -> pd.DataFrame:
    """Generate 15 realistic Algarve telemetry, aquaculture cage, and cetacean sighting logs."""
    records = [
        {"station_id": "AQUA_ARM_01", "sector": "Aquaculture Cage (Sea Bream)", "timestamp": "2024-05-15 10:00", "lat": 37.005, "lon": -7.810, "depth_m": 5.0},
        {"station_id": "AQUA_OLH_02", "sector": "Aquaculture Longline (Mussel)", "timestamp": "2024-07-20 12:00", "lat": 36.990, "lon": -7.860, "depth_m": 2.0},
        {"station_id": "AQUA_SAG_03", "sector": "Offshore Pilot Cage", "timestamp": "2024-08-10 09:30", "lat": 36.980, "lon": -8.920, "depth_m": 10.0},
        {"station_id": "RIA_FOR_04", "sector": "Nearshore Lagoon Mouth", "timestamp": "2024-06-12 14:00", "lat": 37.120, "lon": -7.650, "depth_m": 1.0},
        {"station_id": "CET_DEL_05", "sector": "Common Dolphin Sighting", "timestamp": "2024-04-18 11:15", "lat": 36.740, "lon": -8.340, "depth_m": 0.0},
        {"station_id": "CET_BAL_06", "sector": "Minke Whale Sighting", "timestamp": "2024-05-22 15:40", "lat": 36.450, "lon": -8.620, "depth_m": 0.0},
        {"station_id": "TEL_TUN_07", "sector": "Bluefin Tuna Acoustic Tag", "timestamp": "2024-06-05 08:00", "lat": 36.620, "lon": -7.950, "depth_m": 25.0},
        {"station_id": "TEL_SHK_08", "sector": "Pelagic Shark Tag", "timestamp": "2024-09-14 06:30", "lat": 36.320, "lon": -8.120, "depth_m": 55.0},
        {"station_id": "FSH_TRW_09", "sector": "Benthic Trawl Haul #14", "timestamp": "2024-03-10 07:20", "lat": 36.790, "lon": -8.510, "depth_m": 80.0},
        {"station_id": "FSH_PUR_10", "sector": "Sardine Purse Seine Set", "timestamp": "2024-07-04 04:45", "lat": 36.910, "lon": -8.190, "depth_m": 12.0},
        {"station_id": "FSH_OCT_11", "sector": "Octopus Trap Line", "timestamp": "2024-10-03 10:00", "lat": 37.040, "lon": -8.280, "depth_m": 18.0},
        {"station_id": "BIO_PLK_12", "sector": "Ichthyoplankton Bongo Net", "timestamp": "2024-04-02 13:00", "lat": 36.850, "lon": -7.740, "depth_m": 15.0},
        {"station_id": "BIO_UPS_13", "sector": "Upwelling Front Station", "timestamp": "2024-08-25 16:10", "lat": 36.960, "lon": -8.980, "depth_m": 0.0},
        {"station_id": "AQUA_TAV_14", "sector": "Estuarine Nursery Monitoring", "timestamp": "2024-11-08 11:00", "lat": 37.140, "lon": -7.580, "depth_m": 2.0},
        {"station_id": "MON_CTD_15", "sector": "Offshore Reference CTD", "timestamp": "2024-02-19 09:00", "lat": 36.210, "lon": -8.000, "depth_m": 50.0},
    ]
    return pd.DataFrame(records)


def read_field_table(file_bytes: bytes, filename: str) -> pd.DataFrame:
    """Load uploaded .csv or .xlsx field records cleanly."""
    lower = filename.lower()
    if lower.endswith((".xlsx", ".xls")):
        df = pd.read_excel(io.BytesIO(file_bytes))
    else:
        raw_text = file_bytes.decode("utf-8-sig", errors="replace")
        # Auto-detect comma vs semicolon delimiter
        first_line = raw_text.splitlines()[0] if raw_text.splitlines() else ""
        sep = ";" if first_line.count(";") > first_line.count(",") else ","
        df = pd.read_csv(io.StringIO(raw_text), sep=sep)
    return df.iloc[:MAX_FREE_MATCHUP_ROWS].copy()


def guess_field_columns(df: pd.DataFrame) -> dict[str, str | None]:
    """Guess lat, lon, time, and depth column names from field log headers."""
    cols = list(df.columns)
    lower_cols = {c.lower().strip(): c for c in cols}

    def _pick(cands):
        for cand in cands:
            if cand in lower_cols:
                return lower_cols[cand]
        for lc, orig in lower_cols.items():
            if any(cand in lc for cand in cands):
                return orig
        return None

    return {
        "lat": _pick(["latitude", "lat", "y_lat", "decimallatitude"]),
        "lon": _pick(["longitude", "lon", "lng", "long", "x_lon", "decimallongitude"]),
        "time": _pick(["timestamp", "time", "datetime", "date", "data", "fecha"]),
        "depth": _pick(["depth_m", "depth", "profundidade", "prof", "z"]),
    }


def _haversine_km(lat1: float, lon1: float, lat2: np.ndarray, lon2: np.ndarray) -> np.ndarray:
    r = 6371.0
    p1 = np.radians(lat1)
    p2 = np.radians(lat2)
    dp = np.radians(lat2 - lat1)
    dl = np.radians(lon2 - lon1)
    a = np.sin(dp / 2.0) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2.0) ** 2
    return 2.0 * r * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def run_4d_matchup(
    field_df: pd.DataFrame,
    ds: xr.Dataset,
    lat_col: str,
    lon_col: str,
    time_col: str | None = None,
    depth_col: str | None = None,
    selected_vars: list[str] | None = None,
    coastal_search_km: float = 25.0,
) -> tuple[pd.DataFrame, dict]:
    """
    Match field records against an xarray Dataset via 4D linear interpolation,
    with automatic nearest-wet-cell recovery for coastal points near land masks.
    """
    lat_dim = find_dimension(ds, ["latitude", "lat", "nav_lat", "y"])
    lon_dim = find_dimension(ds, ["longitude", "lon", "nav_lon", "x"])
    time_dim = find_dimension(ds, ["time", "time_counter", "valid_time", "t", "date"])
    depth_dim = find_dimension(ds, ["depth", "deptht", "lev", "level", "z", "elevation"])

    if not lat_dim or not lon_dim:
        raise ValueError("Active NetCDF dataset has no recognizable latitude/longitude coordinates.")

    vars_to_extract = selected_vars or list(ds.data_vars.keys())
    out_df = field_df.iloc[:MAX_FREE_MATCHUP_ROWS].copy().reset_index(drop=True)

    lat_vals = pd.to_numeric(out_df[lat_col], errors="coerce").to_numpy(dtype=np.float64)
    lon_vals = pd.to_numeric(out_df[lon_col], errors="coerce").to_numpy(dtype=np.float64)

    grid_lats = np.asarray(ds[lat_dim].values, dtype=np.float64)
    grid_lons = np.asarray(ds[lon_dim].values, dtype=np.float64)
    lat_min, lat_max = float(np.nanmin(grid_lats)), float(np.nanmax(grid_lats))
    lon_min, lon_max = float(np.nanmin(grid_lons)), float(np.nanmax(grid_lons))

    # Build time target clamped to grid time span
    target_times = None
    if time_dim and time_dim in ds.coords:
        grid_times = pd.to_datetime(ds[time_dim].values)
        if time_col and time_col in out_df.columns:
            parsed_t = pd.to_datetime(out_df[time_col], errors="coerce")
            t_min, t_max = grid_times.min(), grid_times.max()
            target_times = parsed_t.fillna(t_min).clip(lower=t_min, upper=t_max).to_numpy()
        else:
            target_times = np.repeat(grid_times[0].to_datetime64(), len(out_df))

    # Build depth target clamped to grid depth span
    target_depths = None
    if depth_dim and depth_dim in ds.coords:
        grid_depths = np.asarray(ds[depth_dim].values, dtype=np.float64)
        z_min, z_max = float(np.nanmin(grid_depths)), float(np.nanmax(grid_depths))
        if depth_col and depth_col in out_df.columns:
            parsed_z = pd.to_numeric(out_df[depth_col], errors="coerce").fillna(z_min).to_numpy(dtype=np.float64)
            target_depths = np.clip(parsed_z, z_min, z_max)
        else:
            target_depths = np.full(len(out_df), z_min, dtype=np.float64)

    # Vectorized 4D interpolation
    ds_sub = ds[vars_to_extract]
    interp_coords = {
        lat_dim: xr.DataArray(lat_vals, dims="sample"),
        lon_dim: xr.DataArray(lon_vals, dims="sample"),
    }
    if time_dim and target_times is not None and time_dim in ds_sub.dims:
        interp_coords[time_dim] = xr.DataArray(target_times, dims="sample")
    if depth_dim and target_depths is not None and depth_dim in ds_sub.dims:
        interp_coords[depth_dim] = xr.DataArray(target_depths, dims="sample")

    matched = ds_sub.interp(interp_coords, method="linear")
    matched_cols = {v: np.asarray(matched[v].values, dtype=np.float64) for v in vars_to_extract}

    # Precompute wet mask for coastal fallback using first variable
    primary_var = vars_to_extract[0]
    sample_2d = ds_sub[primary_var]
    if time_dim and time_dim in sample_2d.dims:
        sample_2d = sample_2d.isel({time_dim: 0})
    if depth_dim and depth_dim in sample_2d.dims:
        sample_2d = sample_2d.isel({depth_dim: 0})

    wet_mask = np.isfinite(sample_2d.values)
    lon_mesh, lat_mesh = np.meshgrid(grid_lons, grid_lats)
    wet_lats = lat_mesh[wet_mask]
    wet_lons = lon_mesh[wet_mask]

    quality = []
    offsets_km = []

    for i in range(len(out_df)):
        la = lat_vals[i]
        lo = lon_vals[i]
        if not (np.isfinite(la) and np.isfinite(lo)):
            quality.append("out_of_bounds")
            offsets_km.append(np.nan)
            continue

        has_valid = any(np.isfinite(matched_cols[v][i]) for v in vars_to_extract)
        if has_valid:
            quality.append("interpolated_4d")
            offsets_km.append(0.0)
            continue

        # Check if within extended coastal envelope of the grid
        in_bbox_margin = (lat_min - 0.35 <= la <= lat_max + 0.35) and (lon_min - 0.35 <= lo <= lon_max + 0.35)
        if in_bbox_margin and len(wet_lats) > 0:
            dists = _haversine_km(la, lo, wet_lats, wet_lons)
            min_idx = int(np.argmin(dists))
            min_dist = float(dists[min_idx])
            if min_dist <= coastal_search_km:
                w_lat = float(wet_lats[min_idx])
                w_lon = float(wet_lons[min_idx])
                sel_dict = {lat_dim: w_lat, lon_dim: w_lon}
                if time_dim and target_times is not None and time_dim in ds_sub.dims:
                    sel_dict[time_dim] = target_times[i]
                if depth_dim and target_depths is not None and depth_dim in ds_sub.dims:
                    sel_dict[depth_dim] = target_depths[i]
                pt = ds_sub.sel(sel_dict, method="nearest")
                recovered = False
                for v in vars_to_extract:
                    val = float(pt[v].values)
                    if math.isfinite(val):
                        matched_cols[v][i] = val
                        recovered = True
                if recovered:
                    quality.append("nearest_wet_cell")
                    offsets_km.append(round(min_dist, 2))
                    continue

        quality.append("out_of_bounds")
        offsets_km.append(np.nan)

    for v in vars_to_extract:
        out_df[f"ocean_{v}"] = np.round(matched_cols[v], 4)

    out_df["match_quality"] = quality
    out_df["grid_offset_km"] = offsets_km

    stats = {
        "total": len(out_df),
        "interpolated_4d": int(sum(1 for q in quality if q == "interpolated_4d")),
        "nearest_wet_cell": int(sum(1 for q in quality if q == "nearest_wet_cell")),
        "out_of_bounds": int(sum(1 for q in quality if q == "out_of_bounds")),
    }
    return out_df, stats
