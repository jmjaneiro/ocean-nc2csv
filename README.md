# BlueData • OceanNC Studio by Tysera

Free, multi-language (**EN / PT / ES / FR**) oceanographic workbench built for **Marine Biologists, Aquaculture Operators, Fisheries Analysts, and Coastal Researchers**.

Turn complex 3D/4D **NetCDF (`.nc`, `.nc4`)** grids (Copernicus Marine, NOAA, ERA5, ROMS, NEMO) into analysis-ready **CSV**, **multi-tab Excel (`.xlsx`)**, and **QGIS GeoPackage (`.gpkg`) / GeoJSON** outputs, run **4D Field Sample Match-ups** on telemetry and aquaculture logs, and convert nautical coordinates directly on an interactive **global bathymetric map with depth isolines**.

---

## Key Capabilities

1. **NetCDF → Excel & GIS Studio**
   - **iPadOS / Safari Compatible**: No rigid browser upload extension blocks.
   - **Lazy Subsetting & Memory Guardrails**: Slices depth, time, and bounding boxes in `xarray` before materializing DataFrames; bounded concurrency semaphore + 150 MB free-tier cap.
   - **Derived Oceanographic Physics**: Automatically detects horizontal vector pairs (`uo/vo`, `u10/v10`, etc.) to compute **Speed (`m/s` & `knots`)** and **Compass Bearing (`0–360°`)**, plus **Thermocline Depth (`max |dT/dz|`)** and **Stratification Index (`ΔT`)**.
   - **Multi-Format Exports**: UTF-8 BOM CSV (custom comma/semicolon & decimal), formatted 3-sheet `.xlsx` (with `Summary_Stats` and `Provenance_Citation`), and pure-Python OGC **GeoPackage (`.gpkg`)** / GeoJSON for QGIS & ArcGIS.
2. **4D Field Sample Match-up**
   - Upload field logs (`.csv` or `.xlsx` up to 2,000 rows: acoustic telemetry, cetacean sightings, fishing hauls, aquaculture cages) and match them in 4D (`time`, `depth`, `lat`, `lon`).
   - **Coastal Wet-Cell Recovery**: Automatically rescues nearshore/estuarine stations masked by coarse ocean model land boundaries and flags `grid_offset_km`.
3. **Bathymetric Map & Coordinate Converter**
   - Interactive Folium map (ESRI / GEBCO / NOAA Ocean Base + Depth Isolines) positioned above real-time **Cardinal (`N S E W`)**, **Decimal Degrees (`DD`)**, **Nautical GPS (`DMM`)**, and **Nautical Charts (`DMS`)** cards.
4. **4 Languages & Sponsor-Ready Architecture**
   - Switchable in UI or via URL query params: `?lang=en|pt|es|fr` and `?partner=demo_ctd|demo_telemetry|founding_slot`.

---

## Local Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Low-Cost Production Deployment (Docker / Hugging Face Spaces / Hetzner / Mac Mini)

```bash
docker build -t bluedata-studio .
docker run -p 7860:7860 bluedata-studio
```

Optional environment variables:
- `CF_ANALYTICS_TOKEN`: Cloudflare Web Analytics token (cookieless traffic reporting for sponsor Media Kits).
- `LEADS_WEBHOOK_URL`: Optional HTTP endpoint (e.g., Cloudflare Worker / Telegram webhook) to forward opt-in lead registrations.

---

**Powered by [Tysera — Environmental Business Intelligence](https://tysera.com)**
For coastal downscaling (<500 m MOHID/SOMA), sensor QA/QC, GEV extreme-value forensic reports, or OEM GUI/API integration, visit [tysera.com](https://tysera.com/en/).
