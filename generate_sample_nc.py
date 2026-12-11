"""
Generates a realistic 4D Algarve oceanographic NetCDF (.nc) demo dataset
(time, depth, latitude, longitude) with Temperature (thetao), Salinity (so),
Chlorophyll-a (chl), Dissolved Oxygen (o2), and Currents (uo, vo).
"""

import numpy as np
import pandas as pd
import xarray as xr


def generate_sample_dataset(seed: int = 42) -> xr.Dataset:
    rng = np.random.default_rng(seed)

    times = pd.date_range("2024-01-01", periods=12, freq="1MS")
    depths = np.array([0.0, 5.0, 10.0, 20.0, 50.0, 100.0])  # meters
    lats = np.linspace(36.0, 37.5, 16)  # Algarve / South Portugal Coast
    lons = np.linspace(-9.0, -7.0, 21)

    shape = (len(times), len(depths), len(lats), len(lons))

    t_idx = np.arange(len(times))[:, None, None, None]
    z_idx = depths[None, :, None, None]
    lat_grid = lats[None, None, :, None]
    lon_grid = lons[None, None, None, :]

    # Potential temperature (thetao, deg C) with realistic summer thermocline around 20-35 m
    sst_seasonal = 15.5 + 4.8 * np.sin((t_idx - 3) * np.pi / 6)
    thermo_step = 3.5 / (1.0 + np.exp(-(z_idx - 25.0) / 7.0))
    temp = sst_seasonal - thermo_step - (z_idx / 120.0) * 1.5 + 0.2 * rng.standard_normal(shape)

    # Salinity (so, PSU)
    salinity = (
        36.15
        + 0.15 * (lat_grid - 36.0)
        + 0.12 * (z_idx / 100.0)
        + 0.04 * rng.standard_normal(shape)
    )

    # Chlorophyll-a (chl, mg m-3): spring bloom & subsurface peak
    chl = (
        (0.75 + 0.8 * np.exp(-((t_idx - 4) ** 2) / 2.2))
        * np.exp(-((z_idx - 12.0) ** 2) / 900.0)
        * (1.0 + 0.08 * rng.standard_normal(shape))
    )
    chl = np.clip(chl, 0.05, 5.0)

    # Dissolved Oxygen (o2, mmol m-3): higher in cooler surface waters, decreases with depth
    o2 = 245.0 - 2.2 * (temp - 15.0) - 0.38 * z_idx + 2.5 * rng.standard_normal(shape)
    o2 = np.clip(o2, 160.0, 280.0)

    # Coastal current vectors (uo eastward, vo northward, m/s): Algarve coastal counter-current & upwelling
    depth_decay = np.exp(-z_idx / 65.0)
    uo = (0.22 + 0.14 * np.sin((t_idx - 2) * np.pi / 6)) * depth_decay + 0.04 * rng.standard_normal(shape)
    vo = (-0.10 + 0.08 * np.cos((t_idx - 5) * np.pi / 6)) * depth_decay + 0.03 * rng.standard_normal(shape)

    # Simplified coastal land mask (northeast Algarve shelf / Ria Formosa barrier edge)
    land_mask = (lat_grid > 37.08) & (lon_grid > -8.0)
    temp = np.where(land_mask, np.nan, temp)
    salinity = np.where(land_mask, np.nan, salinity)
    chl = np.where(land_mask, np.nan, chl)
    o2 = np.where(land_mask, np.nan, o2)
    uo = np.where(land_mask, np.nan, uo)
    vo = np.where(land_mask, np.nan, vo)

    ds = xr.Dataset(
        data_vars={
            "thetao": (
                ["time", "depth", "latitude", "longitude"],
                temp.astype(np.float32),
                {
                    "standard_name": "sea_water_potential_temperature",
                    "long_name": "Sea Water Potential Temperature",
                    "units": "degrees_C",
                },
            ),
            "so": (
                ["time", "depth", "latitude", "longitude"],
                salinity.astype(np.float32),
                {
                    "standard_name": "sea_water_salinity",
                    "long_name": "Practical Salinity",
                    "units": "PSU",
                },
            ),
            "chl": (
                ["time", "depth", "latitude", "longitude"],
                chl.astype(np.float32),
                {
                    "standard_name": "mass_concentration_of_chlorophyll_a_in_sea_water",
                    "long_name": "Chlorophyll-a Concentration",
                    "units": "mg m-3",
                },
            ),
            "o2": (
                ["time", "depth", "latitude", "longitude"],
                o2.astype(np.float32),
                {
                    "standard_name": "mole_concentration_of_dissolved_molecular_oxygen_in_sea_water",
                    "long_name": "Dissolved Oxygen Concentration",
                    "units": "mmol m-3",
                },
            ),
            "uo": (
                ["time", "depth", "latitude", "longitude"],
                uo.astype(np.float32),
                {
                    "standard_name": "eastward_sea_water_velocity",
                    "long_name": "Eastward Sea Water Velocity",
                    "units": "m s-1",
                },
            ),
            "vo": (
                ["time", "depth", "latitude", "longitude"],
                vo.astype(np.float32),
                {
                    "standard_name": "northward_sea_water_velocity",
                    "long_name": "Northward Sea Water Velocity",
                    "units": "m s-1",
                },
            ),
        },
        coords={
            "time": ("time", times),
            "depth": (
                "depth",
                depths,
                {"long_name": "Depth", "units": "m", "positive": "down"},
            ),
            "latitude": (
                "latitude",
                lats,
                {"long_name": "Latitude", "units": "degrees_north"},
            ),
            "longitude": (
                "longitude",
                lons,
                {"long_name": "Longitude", "units": "degrees_east"},
            ),
        },
        attrs={
            "title": "BlueData Studio Synthetic 4D Shelf Dataset - Algarve / South Portugal",
            "institution": "Tysera Environmental Business Intelligence (https://tysera.com)",
            "source": "BlueData OceanNC Studio Demo Grid (CF-1.8)",
            "Conventions": "CF-1.8",
        },
    )
    return ds


if __name__ == "__main__":
    ds = generate_sample_dataset()
    output_path = "exemplo_oceanografia_algarve.nc"
    ds.to_netcdf(output_path)
    print(f"Generated demo dataset successfully: {output_path}")
