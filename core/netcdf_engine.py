"""
Session-managed NetCDF ingestion, dimension identification, lazy subsetting,
and operational summary statistics (including P10/P50/P90/P95 percentiles).
"""

import os
import tempfile
import numpy as np
import pandas as pd
import xarray as xr


def find_dimension(ds: xr.Dataset, candidates: list[str]) -> str | None:
    """Locate canonical coordinate/dimension name in an xarray Dataset."""
    for cand in candidates:
        for dim in ds.sizes:
            if cand.lower() == str(dim).lower():
                return str(dim)
        for coord in ds.coords:
            if cand.lower() == str(coord).lower():
                return str(coord)
    return None


def get_dataset_summary(ds: xr.Dataset) -> tuple[dict[str, int], int]:
    """Compute dimension sizes and raw theoretical grid point count using ds.sizes."""
    dim_sizes = {str(k): int(v) for k, v in ds.sizes.items()}
    total_points = 1
    for size in dim_sizes.values():
        total_points *= size
    return dim_sizes, total_points


def _cleanup_path(path: str | None):
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


def open_uploaded_netcdf(uploaded_bytes: bytes, filename: str, session_state: dict) -> tuple[xr.Dataset, str]:
    """
    Persist uploaded NetCDF to a managed temporary path tied to the user's session
    so lazy xarray reads stay valid across filters, replacing any previous temp file.
    """
    suffix = ".nc4" if ".nc4" in filename.lower() else ".nc"
    prev_ds = session_state.get("active_nc_ds")
    prev_path = session_state.get("active_nc_path")
    if prev_ds is not None:
        try:
            prev_ds.close()
        except Exception:
            pass
    if prev_path and prev_path.startswith(os.path.join(tempfile.gettempdir(), "bluedata_nc_")):
        _cleanup_path(prev_path)

    with tempfile.NamedTemporaryFile(delete=False, prefix="bluedata_nc_", suffix=suffix) as tmp_file:
        tmp_file.write(uploaded_bytes)
        tmp_path = tmp_file.name

    try:
        ds = xr.open_dataset(tmp_path)
    except Exception:
        _cleanup_path(tmp_path)
        raise

    session_state["active_nc_ds"] = ds
    session_state["active_nc_path"] = tmp_path
    return ds, tmp_path


def apply_lazy_filters(
    ds: xr.Dataset,
    selected_vars: list[str],
    depth_dim: str | None = None,
    chosen_z_idx: int | None = None,
    time_dim: str | None = None,
    chosen_t_idx: int | None = None,
    lat_dim: str | None = None,
    lon_dim: str | None = None,
    crop_bounds: tuple[float, float, float, float] | None = None,
) -> xr.Dataset:
    """Apply depth, time, and spatial bounding-box slicing lazily before DataFrame conversion."""
    filtered = ds[selected_vars]

    if depth_dim and depth_dim in filtered.sizes and chosen_z_idx is not None:
        filtered = filtered.isel({depth_dim: chosen_z_idx})

    if time_dim and time_dim in filtered.sizes and chosen_t_idx is not None:
        filtered = filtered.isel({time_dim: chosen_t_idx})

    if crop_bounds and lat_dim and lon_dim and lat_dim in filtered.coords and lon_dim in filtered.coords:
        lat_min, lat_max, lon_min, lon_max = crop_bounds
        lat_lo, lat_hi = min(lat_min, lat_max), max(lat_min, lat_max)
        lon_lo, lon_hi = min(lon_min, lon_max), max(lon_min, lon_max)

        # Support ascending or descending coordinate arrays cleanly
        lat_vals = filtered[lat_dim].values
        lon_vals = filtered[lon_dim].values
        lat_slice = slice(lat_hi, lat_lo) if (len(lat_vals) > 1 and lat_vals[0] > lat_vals[-1]) else slice(lat_lo, lat_hi)
        lon_slice = slice(lon_hi, lon_lo) if (len(lon_vals) > 1 and lon_vals[0] > lon_vals[-1]) else slice(lon_lo, lon_hi)
        filtered = filtered.sel({lat_dim: lat_slice, lon_dim: lon_slice})

    return filtered


def compute_operational_percentiles(df: pd.DataFrame) -> pd.DataFrame:
    """Compute P10, P50 (Median), P90, P95, Min, Max for numeric columns."""
    num_df = df.select_dtypes(include=[np.number])
    if num_df.empty:
        return pd.DataFrame()
    pcts = num_df.quantile([0.10, 0.50, 0.90, 0.95]).T
    pcts.columns = ["P10", "P50 (Median)", "P90", "P95"]
    pcts["Min"] = num_df.min()
    pcts["Max"] = num_df.max()
    pcts["Valid N"] = num_df.count()
    return pcts.round(4)
