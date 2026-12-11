"""
Derived oceanographic & atmospheric vector physics and water-column diagnostics.
Computes speed (m/s & knots), 0-360° direction, and thermocline depth in float32.
"""

import numpy as np
import pandas as pd

MS_TO_KNOTS = np.float32(1.9438445)

# (u_candidates, v_candidates, prefix, convention)
# convention: "going_to" for ocean currents (atan2(u, v)), "coming_from" for wind (atan2(-u, -v))
VECTOR_PAIR_SPECS = [
    (["uo", "u_curr", "ucur", "u_vel", "eastward_sea_water_velocity"],
     ["vo", "v_curr", "vcur", "v_vel", "northward_sea_water_velocity"],
     "current", "going_to"),
    (["ugos", "u_geo"], ["vgos", "v_geo"], "geostrophic_current", "going_to"),
    (["u10", "uas", "u_wind", "eastward_wind"],
     ["v10", "vas", "v_wind", "northward_wind"],
     "wind", "coming_from"),
    (["u"], ["v"], "vector", "going_to"),
]

TEMP_CANDIDATES = ["thetao", "temp", "temperature", "analysed_sst", "sst", "votemper", "to", "t"]


def detect_vector_pairs(var_names: list[str]) -> list[tuple[str, str, str, str]]:
    """Return matched (u_var, v_var, prefix, convention) tuples present in var_names."""
    lower_map = {v.lower(): v for v in var_names}
    found = []
    used = set()
    for u_cands, v_cands, prefix, convention in VECTOR_PAIR_SPECS:
        u_match = next((lower_map[c] for c in u_cands if c in lower_map), None)
        v_match = next((lower_map[c] for c in v_cands if c in lower_map), None)
        if u_match and v_match and u_match not in used and v_match not in used:
            found.append((u_match, v_match, prefix, convention))
            used.add(u_match)
            used.add(v_match)
    return found


def add_derived_vector_columns(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    """
    Compute speed (m/s), speed (knots), and compass bearing (0-360° True)
    for any detected horizontal vector pairs in df. Returns (df, labels_added).
    """
    pairs = detect_vector_pairs(list(df.columns))
    added = []
    for u_col, v_col, prefix, convention in pairs:
        u = df[u_col].to_numpy(dtype=np.float32, copy=False)
        v = df[v_col].to_numpy(dtype=np.float32, copy=False)
        speed_ms = np.hypot(u, v).astype(np.float32)
        speed_kn = (speed_ms * MS_TO_KNOTS).astype(np.float32)

        if convention == "coming_from":
            angle_rad = np.arctan2(-u, -v)
        else:
            angle_rad = np.arctan2(u, v)

        bearing_deg = np.mod(np.degrees(angle_rad), 360.0).astype(np.float32)
        # Preserve NaNs where u or v are NaN
        invalid = np.isnan(u) | np.isnan(v)
        bearing_deg = np.where(invalid, np.nan, bearing_deg)

        df[f"{prefix}_speed_ms"] = np.round(speed_ms, 4)
        df[f"{prefix}_speed_kn"] = np.round(speed_kn, 4)
        df[f"{prefix}_dir_deg"] = np.round(bearing_deg, 2)
        added.append(f"{u_col}/{v_col} → {prefix}_speed_ms, {prefix}_speed_kn, {prefix}_dir_deg")
    return df, added


def find_temp_variable(var_names: list[str]) -> str | None:
    """Locate the primary temperature variable name."""
    lower_map = {v.lower(): v for v in var_names}
    for cand in TEMP_CANDIDATES:
        if cand in lower_map:
            return lower_map[cand]
    return None


def compute_thermocline_profile(
    ds,
    temp_var: str,
    depth_dim: str,
    time_dim: str | None = None,
    time_idx: int = 0,
) -> dict | None:
    """
    Compute domain-mean vertical temperature profile, thermocline depth (max |dT/dz|),
    and surface-to-bottom stratification delta_T. Returns None if <3 depth levels.
    """
    if not depth_dim or depth_dim not in ds.sizes or temp_var not in ds:
        return None
    z_vals = np.asarray(ds[depth_dim].values, dtype=np.float64)
    if len(z_vals) < 3:
        return None

    da = ds[temp_var]
    if time_dim and time_dim in da.dims:
        da = da.isel({time_dim: time_idx})

    spatial_dims = [d for d in da.dims if d != depth_dim]
    profile = da.mean(dim=spatial_dims, skipna=True) if spatial_dims else da
    t_vals = np.asarray(profile.values, dtype=np.float64)

    valid = np.isfinite(z_vals) & np.isfinite(t_vals)
    z_vals = z_vals[valid]
    t_vals = t_vals[valid]
    if len(z_vals) < 3:
        return None

    order = np.argsort(z_vals)
    z_vals = z_vals[order]
    t_vals = t_vals[order]

    dz = np.diff(z_vals)
    dt = np.diff(t_vals)
    with np.errstate(divide="ignore", invalid="ignore"):
        grad = np.abs(np.where(dz != 0, dt / dz, 0.0))

    max_idx = int(np.argmax(grad))
    thermocline_z = float(0.5 * (z_vals[max_idx] + z_vals[max_idx + 1]))
    delta_t = float(t_vals[0] - t_vals[-1])

    return {
        "depths_m": z_vals,
        "temps_c": t_vals,
        "gradients_c_per_m": grad,
        "mid_depths_m": 0.5 * (z_vals[:-1] + z_vals[1:]),
        "thermocline_depth_m": round(thermocline_z, 2),
        "max_gradient_c_per_m": round(float(grad[max_idx]), 4),
        "delta_t_surface_bottom_c": round(delta_t, 2),
    }
