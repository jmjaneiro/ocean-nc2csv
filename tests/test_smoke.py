"""End-to-end smoke test suite for BlueData • OceanNC Studio by Tysera."""

import io
import json
import os
import re
import sqlite3
import tempfile
import unittest

import openpyxl
import xarray as xr
from streamlit.testing.v1 import AppTest

from core.exporters import (
    GPKG_APPLICATION_ID,
    export_csv_bytes,
    export_geojson_bytes,
    export_gpkg_bytes,
    export_xlsx_bytes,
)
from core.matchup import generate_demo_field_samples, run_4d_matchup
from core.netcdf_engine import apply_lazy_filters, compute_operational_percentiles, find_dimension
from core.vectors import add_derived_vector_columns, compute_thermocline_profile, detect_vector_pairs
from i18n import SUPPORTED_LANGS, TRANSLATIONS, t


class SmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ds = xr.open_dataset("exemplo_oceanografia_algarve.nc")

    @classmethod
    def tearDownClass(cls):
        cls.ds.close()

    def test_i18n_keys_in_app_and_branding(self):
        used_keys = set()
        for path in ("app.py", "ui/branding.py"):
            with open(path, "r", encoding="utf-8") as f:
                src = f.read()
            used_keys.update(re.findall(r'\bt\(\s*["\']([a-zA-Z0-9_]+)["\']', src))

        self.assertGreater(len(used_keys), 50)
        for key in used_keys:
            self.assertIn(key, TRANSLATIONS, f"Missing key in TRANSLATIONS: {key}")
            for lang in SUPPORTED_LANGS:
                self.assertIn(lang, TRANSLATIONS[key], f"Missing {lang} for key {key}")
                self.assertTrue(TRANSLATIONS[key][lang].strip(), f"Empty {lang} for key {key}")

    def test_vectors_and_thermocline(self):
        pairs = detect_vector_pairs(list(self.ds.data_vars.keys()))
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0][:2], ("uo", "vo"))

        sub = apply_lazy_filters(self.ds, ["thetao", "uo", "vo"], depth_dim="depth", chosen_z_idx=0, time_dim="time", chosen_t_idx=0)
        df = sub.to_dataframe().reset_index().dropna(subset=["uo", "vo"])
        df_vec, added = add_derived_vector_columns(df)
        self.assertEqual(len(added), 1)
        self.assertIn("current_speed_ms", df_vec.columns)
        self.assertIn("current_speed_kn", df_vec.columns)
        self.assertIn("current_dir_deg", df_vec.columns)
        self.assertTrue((df_vec["current_dir_deg"].dropna() >= 0).all())
        self.assertTrue((df_vec["current_dir_deg"].dropna() < 360).all())

        thermo = compute_thermocline_profile(self.ds, "thetao", "depth", "time", time_idx=6)
        self.assertIsNotNone(thermo)
        self.assertGreater(thermo["thermocline_depth_m"], 0)
        self.assertGreater(thermo["delta_t_surface_bottom_c"], 0)

    def test_exporters(self):
        sub = apply_lazy_filters(self.ds, ["thetao", "so", "o2", "uo", "vo"], depth_dim="depth", chosen_z_idx=0, time_dim="time", chosen_t_idx=0)
        df = sub.to_dataframe().reset_index().dropna()
        df, _ = add_derived_vector_columns(df)
        pct_df = compute_operational_percentiles(df)

        csv_b = export_csv_bytes(df, sep=";", decimal=",")
        self.assertGreater(len(csv_b), 500)

        xlsx_b, trunc_x = export_xlsx_bytes(
            df,
            pct_df,
            {"source_file": "exemplo_oceanografia_algarve.nc", "title": "Algarve Demo", "institution": "Tysera"},
            {"name": "Founding Partner", "category": "CTD"},
            lang="pt",
        )
        self.assertFalse(trunc_x)
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_b))
        self.assertEqual(wb.sheetnames, ["Ocean_Data", "Summary_Stats", "Provenance_Citation"])
        self.assertEqual(wb["Ocean_Data"].max_row, len(df) + 1)

        gpkg_b, trunc_g = export_gpkg_bytes(df, "latitude", "longitude", layer_name="ocean_data")
        self.assertFalse(trunc_g)
        self.assertTrue(gpkg_b.startswith(b"SQLite format 3\x00"))
        with tempfile.NamedTemporaryFile(delete=False, suffix=".gpkg") as tf:
            tf.write(gpkg_b)
            gpkg_path = tf.name
        try:
            conn = sqlite3.connect(gpkg_path)
            app_id = conn.execute("PRAGMA application_id").fetchone()[0]
            self.assertEqual(app_id, GPKG_APPLICATION_ID)
            cnt = conn.execute("SELECT COUNT(*) FROM ocean_data").fetchone()[0]
            self.assertEqual(cnt, len(df))
            conn.close()
        finally:
            os.remove(gpkg_path)

        gj_b, _ = export_geojson_bytes(df, "latitude", "longitude")
        gj = json.loads(gj_b.decode("utf-8"))
        self.assertEqual(gj["type"], "FeatureCollection")
        self.assertEqual(len(gj["features"]), len(df))

    def test_4d_matchup(self):
        samples = generate_demo_field_samples()
        self.assertEqual(len(samples), 15)
        matched, stats = run_4d_matchup(samples, self.ds, "lat", "lon", "timestamp", "depth_m")
        self.assertEqual(stats["total"], 15)
        self.assertGreater(stats["interpolated_4d"], 0)
        self.assertGreater(stats["nearest_wet_cell"], 0)
        self.assertEqual(stats["out_of_bounds"], 0)
        self.assertIn("ocean_o2", matched.columns)
        self.assertIn("grid_offset_km", matched.columns)

    def test_streamlit_apptest_languages_and_demo(self):
        app_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "app.py")
        for lang in ("en", "pt", "es", "fr"):
            at = AppTest.from_file(app_path, default_timeout=20)
            at.query_params["lang"] = lang
            at.run()
            self.assertFalse(at.exception, f"AppTest exception for lang={lang}: {at.exception}")

        # Trigger Algarve demo load & conversion in English
        at = AppTest.from_file(app_path, default_timeout=30)
        at.query_params["lang"] = "en"
        at.run()
        demo_btn = [b for b in at.button if "Demo" in b.label][0]
        demo_btn.click().run()
        self.assertFalse(at.exception, f"Exception after demo load: {at.exception}")
        proc_btn = [b for b in at.button if "Process Table" in b.label][0]
        proc_btn.click().run()
        self.assertFalse(at.exception, f"Exception after processing demo: {at.exception}")

        # Unlock via Open Academic Mode & trigger 4D Match-up demo
        acad_btn = [b for b in at.button if "Academic Mode" in b.label][0]
        acad_btn.click().run()
        self.assertFalse(at.exception, f"Exception after academic unlock: {at.exception}")
        mu_demo_btn = [b for b in at.button if "Load Demo Field Logs" in b.label][0]
        mu_demo_btn.click().run()
        self.assertFalse(at.exception, f"Exception after loading field demo: {at.exception}")
        mu_run_btn = [b for b in at.button if "Run 4D Spatiotemporal Match-up" in b.label][0]
        mu_run_btn.click().run()
        self.assertFalse(at.exception, f"Exception after running 4D matchup: {at.exception}")


if __name__ == "__main__":
    unittest.main()
