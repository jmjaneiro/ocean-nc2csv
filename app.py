"""
BlueData Studio • OceanNC Studio by Tysera
Free multi-language (EN/PT/ES/FR) workbench for Marine Biology, Aquaculture & Fisheries:
NetCDF 4D extraction, derived currents & thermocline, 4D Field Sample Match-up,
QGIS GeoPackage / Excel exports, and global bathymetric coordinate converter.
"""

import os
import folium
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from streamlit_folium import st_folium
import xarray as xr

import geo_coords as gc
from core.exporters import (
    MAX_GPKG_ROWS,
    MAX_XLSX_ROWS,
    export_csv_bytes,
    export_geojson_bytes,
    export_gpkg_bytes,
    export_xlsx_bytes,
)
from core.leads import is_valid_email, save_lead
from core.matchup import (
    MAX_FREE_MATCHUP_ROWS,
    generate_demo_field_samples,
    guess_field_columns,
    read_field_table,
    run_4d_matchup,
)
from core.netcdf_engine import (
    apply_lazy_filters,
    compute_operational_percentiles,
    find_dimension,
    get_dataset_summary,
    open_uploaded_netcdf,
)
from core.runtime_guard import (
    MAX_FREE_UPLOAD_BYTES,
    MAX_FREE_UPLOAD_MB,
    managed_compute_slot,
    prune_stale_temp_files,
    read_metrics,
    record_metric,
)
from core.vectors import (
    add_derived_vector_columns,
    compute_thermocline_profile,
    detect_vector_pairs,
    find_temp_variable,
)
from i18n import DEFAULT_LANG, SECTOR_OPTIONS, SUPPORTED_LANGS, t
from ui.branding import (
    get_base64_image,
    inject_cloudflare_analytics,
    inject_theme_css,
    load_active_sponsor,
    render_footer,
    render_hero_and_partner_strip,
    render_tysera_cta,
)

# ---------------------------------------------------------
# 1. Page Config, Language & Branding Initialization
# ---------------------------------------------------------
st.set_page_config(
    page_title="BlueData • OceanNC Studio by Tysera",
    page_icon="🌊",
    layout="wide",
    initial_sidebar_state="expanded",
)

prune_stale_temp_files()

qp_lang = st.query_params.get("lang", DEFAULT_LANG)
if isinstance(qp_lang, list):
    qp_lang = qp_lang[0] if qp_lang else DEFAULT_LANG
if qp_lang not in SUPPORTED_LANGS:
    qp_lang = DEFAULT_LANG

if "lang" not in st.session_state:
    st.session_state["lang"] = qp_lang

qp_partner = st.query_params.get("partner", "")
if isinstance(qp_partner, list):
    qp_partner = qp_partner[0] if qp_partner else ""

bg_base64 = get_base64_image("assets/background_wave.jpg")
logo_base64 = get_base64_image("assets/logo.png") or get_base64_image("logo.png")
inject_theme_css(bg_base64)
inject_cloudflare_analytics()


def _load_demo_dataset() -> tuple[xr.Dataset, str]:
    sample_file = "exemplo_oceanografia_algarve.nc"
    if not os.path.exists(sample_file):
        from generate_sample_nc import generate_sample_dataset

        ds_sample = generate_sample_dataset()
        ds_sample.to_netcdf(sample_file)
    ds_loaded = xr.open_dataset(sample_file)
    return ds_loaded, "exemplo_oceanografia_algarve.nc (Algarve 4D Demo)"


# ---------------------------------------------------------
# 2. Sidebar (Language, Context, Presets, Sponsor & Tysera)
# ---------------------------------------------------------
lang_keys = list(SUPPORTED_LANGS.keys())
with st.sidebar:
    selected_lang = st.selectbox(
        t("sidebar_lang_label", st.session_state["lang"]),
        options=lang_keys,
        index=lang_keys.index(st.session_state["lang"]),
        format_func=lambda code: SUPPORTED_LANGS[code],
        key="sidebar_lang_select",
    )
    if selected_lang != st.session_state["lang"]:
        st.session_state["lang"] = selected_lang
        st.query_params["lang"] = selected_lang
        st.rerun()

    lang = st.session_state["lang"]
    sponsor = load_active_sponsor(qp_partner)

    if os.path.exists("assets/background_wave.jpg"):
        st.image("assets/background_wave.jpg", use_container_width=True)

    st.markdown(f"### {t('sidebar_context_title', lang)}")
    st.info(t("sidebar_context_body", lang))

    st.markdown("---")
    st.markdown(f"### {t('sidebar_presets_title', lang)}")
    st.caption(t("sidebar_presets_caption", lang))

    if st.button(t("preset_surface", lang), use_container_width=True):
        st.session_state["depth_preset_mode"] = "surface"
    if st.button(t("preset_all", lang), use_container_width=True):
        st.session_state["depth_preset_mode"] = "all"

    st.markdown("---")
    st.markdown(f"### {t('sidebar_partner_title', lang)}")
    s_tagline = sponsor.get("tagline", {}).get(lang) or sponsor.get("tagline", {}).get("en", "")
    s_cta = sponsor.get("cta_label", {}).get(lang) or sponsor.get("cta_label", {}).get("en") or t("partner_cta", lang)
    st.markdown(f"**{sponsor.get('name', '')}**  \n{s_tagline}")
    st.link_button(s_cta, sponsor.get("cta_url", "https://tysera.com/en/"), use_container_width=True)

    st.markdown("---")
    st.markdown(f"### {t('sidebar_tysera_title', lang)}")
    st.caption(t("sidebar_tysera_body", lang))
    tysera_url = "https://tysera.com/" if lang == "pt" else "https://tysera.com/en/"
    st.link_button(t("sidebar_tysera_cta", lang), tysera_url, use_container_width=True)


lang = st.session_state["lang"]
sponsor = load_active_sponsor(qp_partner)
render_hero_and_partner_strip(lang, logo_base64, sponsor)


# ---------------------------------------------------------
# 3. Helper: Pro Exports Unlock Gate (Lead Magnet + Academic Mode)
# ---------------------------------------------------------
def _render_pro_unlock_and_exports(
    df: pd.DataFrame,
    summary_df: pd.DataFrame,
    provenance: dict,
    base_name: str,
    lat_col: str | None,
    lon_col: str | None,
    csv_sep: str,
    decimal_sep: str,
    source_tab: str,
):
    st.markdown(f"#### {t('export_header', lang)}")

    csv_bytes = export_csv_bytes(df, sep=csv_sep, decimal=decimal_sep)
    st.download_button(
        label=t("btn_dl_csv", lang, kb=len(csv_bytes) / 1024),
        data=csv_bytes,
        file_name=f"{base_name}.csv",
        mime="text/csv",
        type="primary",
        use_container_width=True,
        key=f"dl_csv_{source_tab}",
    )

    if not st.session_state.get("exports_unlocked", False):
        with st.container(border=True):
            st.markdown(f"##### {t('lead_gate_title', lang)}")
            st.caption(t("lead_gate_desc", lang))
            with st.form(key=f"lead_form_{source_tab}"):
                col_e1, col_e2 = st.columns(2)
                with col_e1:
                    email_val = st.text_input(t("lead_email_label", lang), placeholder="name@institute-or-farm.com")
                    sector_val = st.selectbox(
                        t("lead_sector_label", lang),
                        options=SECTOR_OPTIONS.get(lang, SECTOR_OPTIONS["en"]),
                    )
                with col_e2:
                    org_val = st.text_input(t("lead_org_label", lang))
                    gdpr_val = st.checkbox(t("lead_gdpr_label", lang), value=True)
                    followup_val = st.checkbox(t("lead_followup_label", lang), value=False)

                sub_c1, sub_c2 = st.columns(2)
                with sub_c1:
                    submitted = st.form_submit_button(t("lead_submit_btn", lang), type="primary", use_container_width=True)
                with sub_c2:
                    academic_bypass = st.form_submit_button(t("lead_skip_btn", lang), use_container_width=True)

                if submitted:
                    if not is_valid_email(email_val):
                        st.warning(t("lead_invalid_email", lang))
                    else:
                        save_lead(email_val, org_val, sector_val, lang, gdpr_val, followup_val, source_tab)
                        st.session_state["exports_unlocked"] = True
                        st.success(t("lead_saved_ok", lang))
                        st.rerun()
                elif academic_bypass:
                    st.session_state["exports_unlocked"] = True
                    st.rerun()
        return

    # Unlocked Pro Exports (.xlsx, .gpkg, .geojson)
    ex_cols = st.columns(3)
    with ex_cols[0]:
        xlsx_bytes, xlsx_trunc = export_xlsx_bytes(df, summary_df, provenance, sponsor, lang=lang)
        st.download_button(
            label=t("btn_dl_xlsx", lang, kb=len(xlsx_bytes) / 1024),
            data=xlsx_bytes,
            file_name=f"{base_name}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
            key=f"dl_xlsx_{source_tab}",
        )
        if xlsx_trunc:
            st.caption(f"⚠️ {t('export_xlsx_cap_warn', lang)} ({MAX_XLSX_ROWS:,})")

    if lat_col and lon_col and lat_col in df.columns and lon_col in df.columns:
        with ex_cols[1]:
            gpkg_bytes, gpkg_trunc = export_gpkg_bytes(df, lat_col, lon_col, layer_name="ocean_data")
            st.download_button(
                label=t("btn_dl_gpkg", lang, kb=len(gpkg_bytes) / 1024),
                data=gpkg_bytes,
                file_name=f"{base_name}.gpkg",
                mime="application/geopackage+sqlite3",
                use_container_width=True,
                key=f"dl_gpkg_{source_tab}",
            )
            if gpkg_trunc:
                st.caption(f"⚠️ {t('export_gpkg_cap_warn', lang)} ({MAX_GPKG_ROWS:,})")

        with ex_cols[2]:
            geojson_bytes, _ = export_geojson_bytes(df, lat_col, lon_col)
            st.download_button(
                label=t("btn_dl_geojson", lang, kb=len(geojson_bytes) / 1024),
                data=geojson_bytes,
                file_name=f"{base_name}.geojson",
                mime="application/geo+json",
                use_container_width=True,
                key=f"dl_geojson_{source_tab}",
            )


# ---------------------------------------------------------
# 4. TAB 1: NetCDF -> Excel & GIS Studio
# ---------------------------------------------------------
def render_netcdf_tab():
    st.markdown(f'<div class="step-pill">{t("step_import", lang)}</div>', unsafe_allow_html=True)

    col_up, col_sample = st.columns([3, 1])
    with col_up:
        # IMPORTANT: Do NOT pass type=[...] so iPadOS / Safari never greys out .nc files
        uploaded_file = st.file_uploader(
            t("uploader_label", lang),
            help=t("uploader_help", lang),
            key="nc_file_uploader",
        )
    with col_sample:
        st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
        load_sample = st.button(
            t("demo_btn", lang),
            use_container_width=True,
            help=t("demo_btn_help", lang),
        )

    if uploaded_file is not None:
        file_bytes = uploaded_file.getvalue()
        size_mb = len(file_bytes) / (1024 * 1024)
        if len(file_bytes) > MAX_FREE_UPLOAD_BYTES:
            st.error(t("upload_too_large", lang, size_mb=size_mb, max_mb=MAX_FREE_UPLOAD_MB))
            render_tysera_cta(
                t("cta_api_title", lang),
                t("cta_api_body", lang),
                t("cta_api_btn", lang),
                lang=lang,
            )
            return

        sig = f"{uploaded_file.name}:{len(file_bytes)}"
        if st.session_state.get("active_nc_sig") != sig:
            try:
                open_uploaded_netcdf(file_bytes, uploaded_file.name, st.session_state)
                st.session_state["active_nc_sig"] = sig
                st.session_state["active_nc_filename"] = uploaded_file.name
                st.session_state["sample_loaded"] = False
                st.session_state.pop("processed_ready", None)
            except Exception:
                st.error(t("nc_read_error", lang, filename=uploaded_file.name))
                st.info(t("nc_read_hint", lang))
                return

    elif load_sample:
        ds_demo, demo_name = _load_demo_dataset()
        st.session_state["active_nc_ds"] = ds_demo
        st.session_state["active_nc_filename"] = demo_name
        st.session_state["active_nc_sig"] = "demo_algarve"
        st.session_state["sample_loaded"] = True
        st.session_state.pop("processed_ready", None)

    ds = st.session_state.get("active_nc_ds")
    filename = st.session_state.get("active_nc_filename", "")

    if ds is None:
        return

    st.markdown("---")
    st.markdown(f'<div class="step-pill">{t("step_diag", lang, filename=filename)}</div>', unsafe_allow_html=True)

    time_dim = find_dimension(ds, ["time", "time_counter", "valid_time", "t", "date"])
    depth_dim = find_dimension(ds, ["depth", "deptht", "lev", "level", "z", "elevation"])
    lat_dim = find_dimension(ds, ["latitude", "lat", "nav_lat", "y"])
    lon_dim = find_dimension(ds, ["longitude", "lon", "nav_lon", "x"])

    dim_sizes, total_raw_points = get_dataset_summary(ds)
    data_vars = list(ds.data_vars.keys()) or list(ds.variables.keys())

    # KPIs
    kpi_col1, kpi_col2, kpi_col3, kpi_col4 = st.columns(4)
    with kpi_col1:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">{t("kpi_dim_label", lang)}</div>
                <div class="kpi-value">{len(ds.sizes)}D</div>
                <div class="kpi-desc">{t("kpi_dim_4d", lang) if (time_dim and depth_dim) else t("kpi_dim_grid", lang)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with kpi_col2:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">{t("kpi_vars_label", lang)}</div>
                <div class="kpi-value">{len(data_vars)}</div>
                <div class="kpi-desc">{t("kpi_vars_desc", lang)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with kpi_col3:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">{t("kpi_points_label", lang)}</div>
                <div class="kpi-value">{total_raw_points:,}</div>
                <div class="kpi-desc">{t("kpi_points_desc", lang)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with kpi_col4:
        pct_excel = min(100.0, (total_raw_points / 1_048_576) * 100)
        status_color = "#14b8a6" if total_raw_points <= 1_048_576 else "#ef4444"
        status_text = t("kpi_excel_safe", lang) if total_raw_points <= 1_048_576 else t("kpi_excel_exceeds", lang)
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">{t("kpi_excel_label", lang)}</div>
                <div class="kpi-value" style="color: {status_color};">{status_text}</div>
                <div class="kpi-desc">{t("kpi_excel_desc", lang, pct=pct_excel)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with st.expander(t("expander_inspect", lang)):
        tab_dims, tab_attrs = st.tabs([t("tab_dims", lang), t("tab_attrs", lang)])
        with tab_dims:
            dim_records = []
            for d, sz in dim_sizes.items():
                kind = t("dim_other", lang)
                detail = "-"
                if d == time_dim:
                    kind = t("dim_time", lang)
                    t_vals = ds[d].values
                    detail = f"{str(t_vals[0])[:10]} → {str(t_vals[-1])[:10]}"
                elif d == depth_dim:
                    kind = t("dim_depth", lang)
                    z_vals = ds[d].values
                    unit = ds[d].attrs.get("units", "m")
                    detail = f"{float(z_vals[0]):.1f} – {float(z_vals[-1]):.1f} {unit}"
                elif d == lat_dim:
                    kind = t("dim_lat", lang)
                    l_vals = ds[d].values
                    detail = f"{float(np.min(l_vals)):.2f}° – {float(np.max(l_vals)):.2f}°"
                elif d == lon_dim:
                    kind = t("dim_lon", lang)
                    lo_vals = ds[d].values
                    detail = f"{float(np.min(lo_vals)):.2f}° – {float(np.max(lo_vals)):.2f}°"
                dim_records.append(
                    {
                        t("col_dim", lang): d,
                        t("col_class", lang): kind,
                        t("col_points", lang): sz,
                        t("col_range", lang): detail,
                    }
                )
            st.dataframe(pd.DataFrame(dim_records), use_container_width=True)
        with tab_attrs:
            if ds.attrs:
                st.json(dict(ds.attrs))
            else:
                st.caption(t("no_global_attrs", lang))

    # Filters & Derived Physics
    st.markdown("---")
    st.markdown(f'<div class="step-pill">{t("step_filters", lang)}</div>', unsafe_allow_html=True)

    f_col1, f_col2 = st.columns(2)
    with f_col1:
        st.markdown(f"##### {t('sec_vars', lang)}")
        opt_all = t("vars_all_opt", lang, n=len(data_vars))
        opt_custom = t("vars_custom_opt", lang)
        var_dropdown_options = [opt_all, opt_custom] + data_vars

        param_choice = st.selectbox(
            t("vars_select_label", lang),
            options=var_dropdown_options,
            format_func=lambda x: (
                x
                if x in (opt_all, opt_custom)
                else f"{x} — {ds[x].attrs.get('long_name', x)}"
                + (f" ({ds[x].attrs.get('units', '')})" if ds[x].attrs.get("units") else "")
            ),
            index=0,
            help=t("vars_select_help", lang),
        )

        if param_choice == opt_all:
            selected_vars = data_vars
            st.caption(t("vars_all_selected", lang, cols=", ".join(data_vars)))
        elif param_choice == opt_custom:
            selected_vars = []
            cols_chk = st.columns(2)
            for idx, v in enumerate(data_vars):
                with cols_chk[idx % 2]:
                    if st.checkbox(v, value=True, key=f"chk_var_{v}", help=ds[v].attrs.get("long_name", v)):
                        selected_vars.append(v)
            if not selected_vars:
                st.warning(t("vars_min_warn", lang))
                return
        else:
            selected_vars = [param_choice]
            st.caption(t("vars_only_selected", lang, var=param_choice))

        # Derived physics options
        detected_vectors = detect_vector_pairs(selected_vars)
        temp_var = find_temp_variable(data_vars)
        st.markdown(f"###### {t('sec_derived', lang)}")
        compute_vectors = st.checkbox(
            t("opt_vectors", lang),
            value=bool(detected_vectors),
            disabled=not bool(detected_vectors),
            help=t("opt_vectors_help", lang),
        )
        if detected_vectors:
            pair_labels = ", ".join(f"{u}/{v}" for u, v, _, _ in detected_vectors)
            st.caption(t("vectors_detected", lang, pairs=pair_labels))

        has_thermo_inputs = bool(temp_var and depth_dim and depth_dim in ds.sizes and ds.sizes[depth_dim] >= 3)
        compute_thermo = st.checkbox(
            t("opt_thermocline", lang),
            value=has_thermo_inputs,
            disabled=not has_thermo_inputs,
            help=t("opt_thermocline_help", lang),
        )

    with f_col2:
        st.markdown(f"##### {t('sec_depth', lang)}")
        if depth_dim and depth_dim in ds.sizes:
            z_vals = ds[depth_dim].values
            z_unit = ds[depth_dim].attrs.get("units", "m")
            default_z_mode = 2 if st.session_state.get("depth_preset_mode") == "all" else 0

            depth_opts = [t("depth_surface", lang), t("depth_specific", lang), t("depth_all", lang)]
            depth_mode = st.radio(
                t("depth_detected", lang, n=len(z_vals), dim=depth_dim),
                depth_opts,
                index=default_z_mode,
            )

            if depth_mode == depth_opts[0]:
                chosen_z_idx = 0
            elif depth_mode == depth_opts[1]:
                z_options = [f"{float(val):.1f} {z_unit} (#{i})" for i, val in enumerate(z_vals)]
                chosen_z_str = st.selectbox(t("depth_select_level", lang), options=z_options)
                chosen_z_idx = z_options.index(chosen_z_str)
            else:
                chosen_z_idx = None
        else:
            st.caption(t("depth_none", lang))
            chosen_z_idx = None

    f_col3, f_col4 = st.columns(2)
    with f_col3:
        st.markdown(f"##### {t('sec_time', lang)}")
        if time_dim and time_dim in ds.sizes:
            t_vals = ds[time_dim].values
            time_opts = [t("time_all", lang), t("time_specific", lang)]
            time_mode = st.radio(
                t("time_detected", lang, n=len(t_vals), dim=time_dim),
                time_opts,
                index=0,
            )
            chosen_t_idx = None
            if time_mode == time_opts[1]:
                t_str_list = [str(tv)[:19] for tv in t_vals]
                chosen_t_str = st.selectbox(t("time_select_step", lang), options=t_str_list)
                chosen_t_idx = t_str_list.index(chosen_t_str)
        else:
            st.caption(t("time_none", lang))
            chosen_t_idx = None

    with f_col4:
        st.markdown(f"##### {t('sec_bbox', lang)}")
        enable_crop = st.checkbox(t("bbox_enable", lang), value=False)
        crop_bounds = None
        if enable_crop and lat_dim and lon_dim:
            all_lats = ds[lat_dim].values
            all_lons = ds[lon_dim].values
            c_l1, c_l2 = st.columns(2)
            with c_l1:
                lat_min_in = st.number_input(t("bbox_lat_min", lang), value=float(np.min(all_lats)), step=0.1, format="%.2f", key="inp_c_lat_min")
            with c_l2:
                lat_max_in = st.number_input(t("bbox_lat_max", lang), value=float(np.max(all_lats)), step=0.1, format="%.2f", key="inp_c_lat_max")
            c_lo1, c_lo2 = st.columns(2)
            with c_lo1:
                lon_min_in = st.number_input(t("bbox_lon_min", lang), value=float(np.min(all_lons)), step=0.1, format="%.2f", key="inp_c_lon_min")
            with c_lo2:
                lon_max_in = st.number_input(t("bbox_lon_max", lang), value=float(np.max(all_lons)), step=0.1, format="%.2f", key="inp_c_lon_max")
            crop_bounds = (lat_min_in, lat_max_in, lon_min_in, lon_max_in)
        elif enable_crop:
            st.caption(t("bbox_missing", lang))

    # Formatting & Cleanup
    st.markdown(f"##### {t('sec_cleanup', lang)}")
    opt1, opt2, opt3 = st.columns(3)
    with opt1:
        clean_nans = st.checkbox(t("opt_clean_nans", lang), value=True, help=t("opt_clean_nans_help", lang))
    with opt2:
        csv_sep_opts = [t("csv_sep_comma", lang), t("csv_sep_semi", lang)]
        csv_sep_choice = st.selectbox(t("csv_sep_label", lang), csv_sep_opts, index=0 if lang == "en" else 1)
        csv_sep = ";" if csv_sep_choice == csv_sep_opts[1] else ","
    with opt3:
        dec_opts = [t("dec_dot", lang), t("dec_comma", lang)]
        dec_choice = st.selectbox(t("dec_sep_label", lang), dec_opts, index=0 if csv_sep == "," else 1)
        decimal_sep = "," if dec_choice == dec_opts[1] else "."

    try:
        filtered_ds = apply_lazy_filters(
            ds,
            selected_vars=selected_vars,
            depth_dim=depth_dim,
            chosen_z_idx=chosen_z_idx,
            time_dim=time_dim,
            chosen_t_idx=chosen_t_idx,
            lat_dim=lat_dim,
            lon_dim=lon_dim,
            crop_bounds=crop_bounds,
        )
    except Exception as exc:
        st.warning(t("bbox_warn", lang, err=str(exc)))
        filtered_ds = ds[selected_vars]

    _, estimated_rows = get_dataset_summary(filtered_ds)

    st.markdown("---")
    st.markdown(f"##### {t('est_title', lang)}")
    usage_ratio = estimated_rows / 1_048_576
    usage_pct = min(100.0, usage_ratio * 100)
    fill_class = "capacity-fill-safe" if usage_ratio <= 1.0 else "capacity-fill-warn"
    st.markdown(
        f"""
        <div style="display: flex; justify-content: space-between; font-size: 0.85rem; color: #94a3b8;">
            <span>{t("est_rows", lang, rows=estimated_rows)}</span>
            <span>{t("est_limit", lang)}</span>
        </div>
        <div class="capacity-container">
            <div class="{fill_class}" style="width: {usage_pct:.1f}%;"></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if estimated_rows > 1_048_576:
        st.error(t("est_warn", lang, rows=estimated_rows))
    else:
        st.success(t("est_ok", lang, rows=estimated_rows))

    # Visualization & Export
    st.markdown("---")
    st.markdown(f'<div class="step-pill">{t("step_viz_export", lang)}</div>', unsafe_allow_html=True)

    with st.expander(t("expander_viz", lang), expanded=True):
        viz_tab_map, viz_tab_profile, viz_tab_thermo = st.tabs(
            [t("viz_map_tab", lang), t("viz_prof_tab", lang), t("viz_thermo_tab", lang)]
        )
        with viz_tab_map:
            if lat_dim and lon_dim and len(selected_vars) > 0:
                first_var = selected_vars[0]
                slice_2d = filtered_ds[first_var]
                for d in list(slice_2d.dims):
                    if d not in [lat_dim, lon_dim]:
                        slice_2d = slice_2d.isel({d: 0})
                fig_map = px.imshow(
                    slice_2d.values,
                    x=slice_2d[lon_dim].values,
                    y=slice_2d[lat_dim].values,
                    labels={"x": "Longitude (°)", "y": "Latitude (°)", "color": first_var},
                    color_continuous_scale="Viridis",
                    origin="lower",
                    title=t("viz_map_title", lang, var=first_var, unit=ds[first_var].attrs.get("units", "")),
                )
                fig_map.update_layout(template="plotly_dark", margin=dict(l=40, r=40, t=48, b=40), height=370)
                st.plotly_chart(fig_map, use_container_width=True)
            else:
                st.caption(t("viz_no_spatial", lang))

        with viz_tab_profile:
            if depth_dim and depth_dim in ds.sizes and len(selected_vars) > 0:
                first_var = selected_vars[0]
                var_data = ds[first_var]
                mean_dims = [d for d in var_data.dims if d not in (depth_dim, time_dim)]
                prof_series = var_data.mean(dim=mean_dims, skipna=True) if mean_dims else var_data
                if time_dim and time_dim in prof_series.dims:
                    prof_series = prof_series.isel({time_dim: chosen_t_idx or 0})

                fig_prof = go.Figure()
                fig_prof.add_trace(
                    go.Scatter(
                        x=prof_series.values,
                        y=ds[depth_dim].values,
                        mode="lines+markers",
                        line=dict(color="#38e8ff", width=3),
                        marker=dict(size=8, color="#14b8a6"),
                        name=first_var,
                    )
                )
                fig_prof.update_layout(
                    template="plotly_dark",
                    title=t("viz_prof_title", lang, var=first_var),
                    xaxis_title=f"{first_var} ({ds[first_var].attrs.get('units', '')})",
                    yaxis_title=f"Depth ({ds[depth_dim].attrs.get('units', 'm')})",
                    yaxis=dict(autorange="reversed"),
                    margin=dict(l=40, r=40, t=48, b=40),
                    height=370,
                )
                st.plotly_chart(fig_prof, use_container_width=True)
            else:
                st.caption(t("viz_no_depth", lang))

        with viz_tab_thermo:
            if compute_thermo and has_thermo_inputs and temp_var and depth_dim:
                thermo = compute_thermocline_profile(
                    ds, temp_var=temp_var, depth_dim=depth_dim, time_dim=time_dim, time_idx=chosen_t_idx or 0
                )
                if thermo:
                    tm1, tm2 = st.columns(2)
                    tm1.metric(t("viz_thermo_metric", lang), f"{thermo['thermocline_depth_m']} m", f"|dT/dz| = {thermo['max_gradient_c_per_m']} °C/m")
                    tm2.metric(t("viz_strat_metric", lang), f"{thermo['delta_t_surface_bottom_c']} °C")
                    fig_th = go.Figure()
                    fig_th.add_trace(
                        go.Scatter(
                            x=thermo["temps_c"],
                            y=thermo["depths_m"],
                            mode="lines+markers",
                            name=temp_var,
                            line=dict(color="#38e8ff", width=3),
                        )
                    )
                    fig_th.add_hline(
                        y=thermo["thermocline_depth_m"],
                        line_dash="dash",
                        line_color="#f5a623",
                        annotation_text=f"Thermocline ({thermo['thermocline_depth_m']} m)",
                    )
                    fig_th.update_layout(
                        template="plotly_dark",
                        yaxis=dict(autorange="reversed", title="Depth (m)"),
                        xaxis_title="Temperature (°C)",
                        height=330,
                        margin=dict(l=40, r=40, t=30, b=40),
                    )
                    st.plotly_chart(fig_th, use_container_width=True)
                else:
                    st.caption(t("viz_no_thermo", lang))
            else:
                st.caption(t("viz_no_thermo", lang))

    col_btn, _ = st.columns([2, 1])
    with col_btn:
        generate_table = st.button(t("btn_process", lang), type="primary", use_container_width=True)

    if generate_table:
        with st.spinner(t("sponsor_processing_msg", lang, rows=estimated_rows, sponsor=sponsor.get("name", "Tysera"))):
            try:
                with managed_compute_slot():
                    df = filtered_ds.to_dataframe().reset_index()
                    removed = 0
                    if clean_nans:
                        len_before = len(df)
                        df = df.dropna(subset=selected_vars, how="all")
                        removed = len_before - len(df)
                    vec_notes = []
                    if compute_vectors:
                        df, vec_notes = add_derived_vector_columns(df)
                    st.session_state["processed_df"] = df
                    st.session_state["processed_removed"] = removed
                    st.session_state["processed_vec_notes"] = vec_notes
                    st.session_state["processed_ready"] = True
                    record_metric(datasets_delta=1, points_delta=len(df))
            except Exception as exc:
                st.error(t("err_conversion", lang, err=str(exc)))

    if st.session_state.get("processed_ready", False):
        df = st.session_state["processed_df"]
        removed = st.session_state.get("processed_removed", 0)
        if removed > 0:
            st.info(t("cleanup_info", lang, removed=removed))

        st.markdown(f"#### {t('table_header', lang, rows=len(df), cols=len(df.columns))}")
        st.dataframe(df.head(20), use_container_width=True)

        pct_df = compute_operational_percentiles(df)
        num_df = df.select_dtypes(include=[np.number])
        desc_df = num_df.describe() if not num_df.empty else df.describe()
        with st.expander(t("expander_stats", lang)):
            st_tab1, st_tab2 = st.tabs([t("stats_tab_desc", lang), t("stats_tab_pct", lang)])
            with st_tab1:
                st.dataframe(desc_df, use_container_width=True)
            with st_tab2:
                st.dataframe(pct_df, use_container_width=True)

        provenance = {
            "source_file": filename,
            "title": ds.attrs.get("title", filename),
            "institution": ds.attrs.get("institution", "Copernicus / NOAA / Local NetCDF"),
        }
        clean_base = filename.split(" ")[0].replace(".nc4", "").replace(".nc", "").replace(" ", "_") or "ocean_export"

        _render_pro_unlock_and_exports(
            df=df,
            summary_df=pct_df if not pct_df.empty else desc_df,
            provenance=provenance,
            base_name=f"{clean_base}_bluedata",
            lat_col=lat_dim,
            lon_col=lon_dim,
            csv_sep=csv_sep,
            decimal_sep=decimal_sep,
            source_tab="netcdf_studio",
        )

        render_tysera_cta(
            t("cta_forensic_title", lang),
            t("cta_forensic_body", lang),
            t("cta_forensic_btn", lang),
            lang=lang,
        )


# ---------------------------------------------------------
# 5. TAB 2: 4D Field Sample Match-up
# ---------------------------------------------------------
def render_matchup_tab():
    st.markdown(f'<div class="step-pill">{t("matchup_step_title", lang)}</div>', unsafe_allow_html=True)
    st.markdown(t("matchup_intro", lang))

    ds = st.session_state.get("active_nc_ds")
    filename = st.session_state.get("active_nc_filename", "")

    if ds is None:
        st.info(t("matchup_nc_needed", lang))
        if st.button(t("matchup_load_demo_nc_btn", lang), type="primary"):
            ds_demo, demo_name = _load_demo_dataset()
            st.session_state["active_nc_ds"] = ds_demo
            st.session_state["active_nc_filename"] = demo_name
            st.session_state["active_nc_sig"] = "demo_algarve"
            st.rerun()
        return

    st.success(f"✓ {t('matchup_nc_ready', lang, filename=filename)}")

    mc1, mc2 = st.columns([3, 1])
    with mc1:
        field_up = st.file_uploader(
            t("matchup_up_label", lang),
            help=t("matchup_up_help", lang),
            key="field_samples_uploader",
        )
    with mc2:
        st.markdown("<div style='height: 28px;'></div>", unsafe_allow_html=True)
        load_demo_pts = st.button(
            t("matchup_demo_btn", lang),
            use_container_width=True,
            help=t("matchup_demo_help", lang),
        )

    if field_up is not None:
        try:
            raw_bytes = field_up.getvalue()
            field_df = read_field_table(raw_bytes, field_up.name)
            st.session_state["field_samples_df"] = field_df
            st.session_state["field_samples_name"] = field_up.name
            st.session_state.pop("matched_df", None)
        except Exception as exc:
            st.error(f"Error reading field table: {exc}")
            return
    elif load_demo_pts:
        st.session_state["field_samples_df"] = generate_demo_field_samples()
        st.session_state["field_samples_name"] = "algarve_telemetry_aquaculture_samples"
        st.session_state.pop("matched_df", None)

    field_df = st.session_state.get("field_samples_df")
    if field_df is None or field_df.empty:
        return

    if len(field_df) >= MAX_FREE_MATCHUP_ROWS:
        st.warning(t("matchup_row_limit_warn", lang, max_rows=MAX_FREE_MATCHUP_ROWS))

    st.dataframe(field_df.head(10), use_container_width=True)

    guesses = guess_field_columns(field_df)
    cols_list = list(field_df.columns)
    none_opt = t("matchup_none_opt", lang)
    opt_cols = [none_opt] + cols_list

    st.markdown(f"##### {t('matchup_cols_title', lang)}")
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        lat_idx = cols_list.index(guesses["lat"]) if guesses["lat"] in cols_list else 0
        lat_col = st.selectbox(t("matchup_col_lat", lang), options=cols_list, index=lat_idx, key="mu_lat")
    with m2:
        lon_idx = cols_list.index(guesses["lon"]) if guesses["lon"] in cols_list else min(1, len(cols_list) - 1)
        lon_col = st.selectbox(t("matchup_col_lon", lang), options=cols_list, index=lon_idx, key="mu_lon")
    with m3:
        t_idx = opt_cols.index(guesses["time"]) if guesses["time"] in opt_cols else 0
        time_col_choice = st.selectbox(t("matchup_col_time", lang), options=opt_cols, index=t_idx, key="mu_time")
        time_col = None if time_col_choice == none_opt else time_col_choice
    with m4:
        z_idx = opt_cols.index(guesses["depth"]) if guesses["depth"] in opt_cols else 0
        depth_col_choice = st.selectbox(t("matchup_col_depth", lang), options=opt_cols, index=z_idx, key="mu_depth")
        depth_col = None if depth_col_choice == none_opt else depth_col_choice

    if st.button(t("matchup_run_btn", lang), type="primary", use_container_width=True):
        with st.spinner(t("sponsor_processing_msg", lang, rows=len(field_df), sponsor=sponsor.get("name", "Tysera"))):
            try:
                with managed_compute_slot():
                    matched_df, stats = run_4d_matchup(
                        field_df=field_df,
                        ds=ds,
                        lat_col=lat_col,
                        lon_col=lon_col,
                        time_col=time_col,
                        depth_col=depth_col,
                    )
                    st.session_state["matched_df"] = matched_df
                    st.session_state["matched_stats"] = stats
                    st.session_state["matched_lat_col"] = lat_col
                    st.session_state["matched_lon_col"] = lon_col
                    record_metric(datasets_delta=1, points_delta=len(matched_df))
            except Exception as exc:
                st.error(t("err_conversion", lang, err=str(exc)))

    if "matched_df" in st.session_state:
        matched_df = st.session_state["matched_df"]
        stats = st.session_state["matched_stats"]
        m_lat_col = st.session_state["matched_lat_col"]
        m_lon_col = st.session_state["matched_lon_col"]

        st.success(
            t(
                "matchup_done",
                lang,
                n=stats["total"],
                interp=stats["interpolated_4d"],
                wet=stats["nearest_wet_cell"],
                oob=stats["out_of_bounds"],
            )
        )
        st.dataframe(matched_df.head(25), use_container_width=True)

        # Station quality map
        st.markdown(f"##### {t('matchup_map_title', lang)}")
        valid_geo = matched_df.dropna(subset=[m_lat_col, m_lon_col])
        if not valid_geo.empty:
            fig_mu = px.scatter_map(
                valid_geo,
                lat=m_lat_col,
                lon=m_lon_col,
                color="match_quality",
                color_discrete_map={
                    "interpolated_4d": "#38e8ff",
                    "nearest_wet_cell": "#f5a623",
                    "out_of_bounds": "#ef4444",
                },
                hover_data=[c for c in valid_geo.columns[:8]],
                zoom=7,
                height=380,
                map_style="carto-darkmatter",
            )
            fig_mu.update_layout(margin=dict(l=0, r=0, t=10, b=0))
            st.plotly_chart(fig_mu, use_container_width=True)

        if stats.get("nearest_wet_cell", 0) > 0:
            render_tysera_cta(
                t("matchup_coastal_cta_title", lang, n_wet=stats["nearest_wet_cell"]),
                t("matchup_coastal_cta_body", lang),
                t("matchup_coastal_cta_btn", lang),
                lang=lang,
            )

        summary_mu = compute_operational_percentiles(matched_df)
        mu_prov = {
            "source_file": f"Match-up: {st.session_state.get('field_samples_name', 'field')} × {filename}",
            "title": "BlueData 4D Field Sample Match-up",
            "institution": ds.attrs.get("institution", "Copernicus / NOAA / Tysera"),
        }
        _render_pro_unlock_and_exports(
            df=matched_df,
            summary_df=summary_mu,
            provenance=mu_prov,
            base_name="field_matchup_4d_bluedata",
            lat_col=m_lat_col,
            lon_col=m_lon_col,
            csv_sep=",",
            decimal_sep=".",
            source_tab="matchup_4d",
        )


# ---------------------------------------------------------
# 6. TAB 3: Global Bathymetric Map & Coordinate Converter
# ---------------------------------------------------------
def render_coords_tab():
    st.markdown(f'<div class="step-pill">{t("coords_step_title", lang)}</div>', unsafe_allow_html=True)
    st.markdown(t("coords_intro", lang))

    if "coord_lat" not in st.session_state:
        st.session_state["coord_lat"] = 37.0150
    if "coord_lon" not in st.session_state:
        st.session_state["coord_lon"] = -7.9350

    col_pre, col_stat = st.columns([2, 1])
    with col_pre:
        preset_choice = st.selectbox(
            t("coords_preset_label", lang),
            options=list(gc.PRESET_LOCATIONS.keys()),
            index=0,
            help=t("coords_preset_help", lang),
        )
        if gc.PRESET_LOCATIONS.get(preset_choice) is not None:
            p_lat, p_lon = gc.PRESET_LOCATIONS[preset_choice]
            if abs(st.session_state["coord_lat"] - p_lat) > 1e-4 or abs(st.session_state["coord_lon"] - p_lon) > 1e-4:
                st.session_state["coord_lat"] = p_lat
                st.session_state["coord_lon"] = p_lon
                st.rerun()

    curr_lat = float(st.session_state["coord_lat"])
    curr_lon = float(st.session_state["coord_lon"])

    _, _, _, _, dms_lat_str = gc.dd_to_dms(curr_lat, True)
    _, _, _, _, dms_lon_str = gc.dd_to_dms(curr_lon, False)
    _, _, _, dmm_lat_str = gc.dd_to_dmm(curr_lat, True)
    _, _, _, dmm_lon_str = gc.dd_to_dmm(curr_lon, False)
    card_lat_str = gc.dd_to_cardinal(curr_lat, True)
    card_lon_str = gc.dd_to_cardinal(curr_lon, False)

    with col_stat:
        st.markdown(
            f"""
            <div style="background: rgba(56, 232, 255, 0.1); border: 1px solid rgba(56, 232, 255, 0.35); border-radius: 10px; padding: 10px 14px; text-align: center; margin-top: 4px;">
                <div style="font-size: 0.72rem; color: #94a3b8; text-transform: uppercase; font-weight: 700;">{t("coords_selected_label", lang)}</div>
                <div style="font-size: 0.98rem; color: #38e8ff; font-weight: 700; margin-top: 2px;">{card_lat_str}, {card_lon_str}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # 1. INTERACTIVE BATHYMETRIC MAP ABOVE CONVERSION CARDS
    st.markdown("---")
    st.markdown(t("coords_map_title", lang))
    st.caption(t("coords_map_caption", lang))

    m = folium.Map(location=[curr_lat, curr_lon], zoom_start=7, tiles=None, control_scale=True)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Ocean/World_Ocean_Base/MapServer/tile/{z}/{y}/{x}",
        attr="ESRI, GEBCO, NOAA",
        name="Ocean Bathymetry",
        control=False,
    ).add_to(m)
    folium.TileLayer(
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/Ocean/World_Ocean_Reference/MapServer/tile/{z}/{y}/{x}",
        attr="ESRI Ocean Reference",
        name="Depth Isolines & Labels",
        overlay=True,
        control=False,
    ).add_to(m)
    folium.Marker(
        [curr_lat, curr_lon],
        tooltip=f"{card_lat_str}, {card_lon_str}",
        popup=f"<b>Station:</b><br>{card_lat_str}, {card_lon_str}<br>DD: {curr_lat:.6f}, {curr_lon:.6f}",
        icon=folium.Icon(color="red", icon="crosshairs", prefix="fa"),
    ).add_to(m)

    map_data = st_folium(
        m,
        height=450,
        width="100%",
        returned_objects=["last_clicked"],
        key=f"bathy_map_picker_{curr_lat:.4f}_{curr_lon:.4f}",
    )

    if map_data and map_data.get("last_clicked"):
        clicked_lat = round(map_data["last_clicked"]["lat"], 6)
        clicked_lon = round(map_data["last_clicked"]["lng"], 6)
        if abs(clicked_lat - st.session_state["coord_lat"]) > 1e-4 or abs(clicked_lon - st.session_state["coord_lon"]) > 1e-4:
            st.session_state["coord_lat"] = clicked_lat
            st.session_state["coord_lon"] = clicked_lon
            st.rerun()

    # 2. MULTI-FORMAT CONVERSION CARDS BELOW MAP
    st.markdown("---")
    st.markdown(t("coords_table_title", lang))

    c_c1, c_c2 = st.columns(2)
    with c_c1:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">{t("card_cardinal_title", lang)}</div>
                <div class="kpi-value" style="font-size: 1.22rem; color: #38e8ff;">{card_lat_str}<br>{card_lon_str}</div>
                <div class="kpi-desc">{t("card_cardinal_desc", lang)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c_c2:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">{t("card_dd_title", lang)}</div>
                <div class="kpi-value" style="font-size: 1.22rem; color: #14b8a6;">Lat: {curr_lat:.6f}<br>Lon: {curr_lon:.6f}</div>
                <div class="kpi-desc">{t("card_dd_desc", lang)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    c_c3, c_c4 = st.columns(2)
    with c_c3:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">{t("card_dmm_title", lang)}</div>
                <div class="kpi-value" style="font-size: 1.2rem; color: #f5a623;">{dmm_lat_str}<br>{dmm_lon_str}</div>
                <div class="kpi-desc">{t("card_dmm_desc", lang)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c_c4:
        st.markdown(
            f"""
            <div class="kpi-card">
                <div class="kpi-label">{t("card_dms_title", lang)}</div>
                <div class="kpi-value" style="font-size: 1.2rem; color: #a78bfa;">{dms_lat_str}<br>{dms_lon_str}</div>
                <div class="kpi-desc">{t("card_dms_desc", lang)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # 3. MANUAL KEYBOARD ADJUSTMENT EXPANDER
    with st.expander(t("coords_manual_expander", lang)):
        st.caption(t("coords_manual_caption", lang))
        mode_opts = [
            t("coords_mode_dd", lang),
            t("coords_mode_card", lang),
            t("coords_mode_dmm", lang),
            t("coords_mode_dms", lang),
            t("coords_mode_paste", lang),
        ]
        mode_choice = st.radio(t("coords_manual_mode", lang), mode_opts, horizontal=True)

        new_lat = curr_lat
        new_lon = curr_lon

        if mode_choice == mode_opts[0]:
            m1, m2 = st.columns(2)
            with m1:
                new_lat = st.number_input("Latitude (DD):", value=float(curr_lat), step=0.001, format="%.6f", min_value=-90.0, max_value=90.0, key="man_dd_lat")
            with m2:
                new_lon = st.number_input("Longitude (DD):", value=float(curr_lon), step=0.001, format="%.6f", min_value=-180.0, max_value=180.0, key="man_dd_lon")

        elif mode_choice == mode_opts[1]:
            m1, m2, m3, m4 = st.columns([3, 1, 3, 1])
            with m1:
                lat_abs = st.number_input("Latitude:", value=float(abs(curr_lat)), step=0.001, format="%.6f", min_value=0.0, max_value=90.0, key="man_card_lat")
            with m2:
                lat_h = st.selectbox("N/S:", ["N", "S"], index=0 if curr_lat >= 0 else 1, key="man_lh")
            with m3:
                lon_abs = st.number_input("Longitude:", value=float(abs(curr_lon)), step=0.001, format="%.6f", min_value=0.0, max_value=180.0, key="man_card_lon")
            with m4:
                lon_h = st.selectbox("W/E:", ["W", "E"], index=0 if curr_lon <= 0 else 1, key="man_loh")
            new_lat = lat_abs if lat_h == "N" else -lat_abs
            new_lon = lon_abs if lon_h == "E" else -lon_abs

        elif mode_choice == mode_opts[2]:
            d_l, m_l, h_l, _ = gc.dd_to_dmm(curr_lat, True)
            d_lo, m_lo, h_lo, _ = gc.dd_to_dmm(curr_lon, False)
            m1, m2, m3 = st.columns([2, 3, 1])
            with m1:
                dmm_l_d = st.number_input("Lat °:", value=int(d_l), min_value=0, max_value=90, step=1, key="man_dmm_ld")
            with m2:
                dmm_l_m = st.number_input("Lat ':", value=float(m_l), min_value=0.0, max_value=59.9999, step=0.1, format="%.4f", key="man_dmm_lm")
            with m3:
                dmm_l_h = st.selectbox("N/S:", ["N", "S"], index=0 if h_l == "N" else 1, key="man_dmm_lh")
            m4, m5, m6 = st.columns([2, 3, 1])
            with m4:
                dmm_lo_d = st.number_input("Lon °:", value=int(d_lo), min_value=0, max_value=180, step=1, key="man_dmm_lod")
            with m5:
                dmm_lo_m = st.number_input("Lon ':", value=float(m_lo), min_value=0.0, max_value=59.9999, step=0.1, format="%.4f", key="man_dmm_lom")
            with m6:
                dmm_lo_h = st.selectbox("W/E:", ["W", "E"], index=0 if h_lo == "W" else 1, key="man_dmm_loh")
            new_lat = gc.dmm_to_dd(dmm_l_d, dmm_l_m, dmm_l_h)
            new_lon = gc.dmm_to_dd(dmm_lo_d, dmm_lo_m, dmm_lo_h)

        elif mode_choice == mode_opts[3]:
            d_l, m_l, s_l, h_l, _ = gc.dd_to_dms(curr_lat, True)
            d_lo, m_lo, s_lo, h_lo, _ = gc.dd_to_dms(curr_lon, False)
            m1, m2, m3, m4 = st.columns([2, 2, 2, 1])
            with m1:
                dms_l_d = st.number_input("Lat °:", value=int(d_l), min_value=0, max_value=90, step=1, key="man_dms_ld")
            with m2:
                dms_l_m = st.number_input("Lat ':", value=int(m_l), min_value=0, max_value=59, step=1, key="man_dms_lm")
            with m3:
                dms_l_s = st.number_input('Lat ":', value=float(s_l), min_value=0.0, max_value=59.99, step=0.1, format="%.2f", key="man_dms_ls")
            with m4:
                dms_l_h = st.selectbox("N/S:", ["N", "S"], index=0 if h_l == "N" else 1, key="man_dms_lh")
            m5, m6, m7, m8 = st.columns([2, 2, 2, 1])
            with m5:
                dms_lo_d = st.number_input("Lon °:", value=int(d_lo), min_value=0, max_value=180, step=1, key="man_dms_lod")
            with m6:
                dms_lo_m = st.number_input("Lon ':", value=int(m_lo), min_value=0, max_value=59, step=1, key="man_dms_lom")
            with m7:
                dms_lo_s = st.number_input('Lon ":', value=float(s_lo), min_value=0.0, max_value=59.99, step=0.1, format="%.2f", key="man_dms_los")
            with m8:
                dms_lo_h = st.selectbox("W/E:", ["W", "E"], index=0 if h_lo == "W" else 1, key="man_dms_loh")
            new_lat = gc.dms_to_dd(dms_l_d, dms_l_m, dms_l_s, dms_l_h)
            new_lon = gc.dms_to_dd(dms_lo_d, dms_lo_m, dms_lo_s, dms_lo_h)

        else:
            raw_val = st.text_input(t("coords_paste_label", lang), value=f"{curr_lat:.4f}, {curr_lon:.4f}", key="man_paste_str")
            parsed_val = gc.parse_coordinate_string(raw_val)
            if parsed_val:
                new_lat, new_lon = parsed_val
                st.success(t("coords_paste_ok", lang, lat=new_lat, lon=new_lon))

        if st.button(t("coords_update_btn", lang), use_container_width=True):
            st.session_state["coord_lat"] = round(new_lat, 6)
            st.session_state["coord_lon"] = round(new_lon, 6)
            st.rerun()

    render_tysera_cta(
        t("cta_aquaculture_title", lang),
        t("cta_aquaculture_body", lang),
        t("cta_aquaculture_btn", lang),
        lang=lang,
    )


# ---------------------------------------------------------
# 7. Main Tabs & Footer
# ---------------------------------------------------------
tab_converter, tab_matchup, tab_coords = st.tabs(
    [t("tab_converter", lang), t("tab_matchup", lang), t("tab_coords", lang)]
)

with tab_converter:
    render_netcdf_tab()

with tab_matchup:
    render_matchup_tab()

with tab_coords:
    render_coords_tab()

render_footer(lang, logo_base64, read_metrics())
