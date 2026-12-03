"""Integration checks with the real listing workbook."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from zipfile import BadZipFile

import pandas as pd
from sklearn.dummy import DummyRegressor
from streamlit.testing.v1 import AppTest

from app import DEFAULT_BUDGET, LISTING_COLUMNS, area_text, budget_breakdown
from housing_model import BASELINE, CITY_BASELINE, NUMERIC_FEATURES, CityMedianRegressor, evaluate_models, prepare_model_data

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "Data_Rumah_Jabodetabek.xlsx"


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.before = hashlib.sha256(SOURCE.read_bytes()).digest()
        cls.market = pd.read_excel(SOURCE, sheet_name="Data").query("Harga_Rp > 0")

    @classmethod
    def tearDownClass(cls):
        assert hashlib.sha256(SOURCE.read_bytes()).digest() == cls.before

    def start(self, explore=True):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
        if explore:
            app.button(key="nav-1").click().run()
        self.assertFalse(app.exception)
        return app

    def figures(self, app):
        return [json.loads(chart.proto.spec) for chart in app.get("plotly_chart")]

    def components(self, app, name):
        return [json.loads(item.proto.json) for item in app.get("bidi_component")
                if item.proto.component_name == name]

    def counters(self, app):
        return self.components(app, "kpi_counter")

    def test_default_budget_and_cumulative_curve(self):
        app = self.start()
        affordable = self.market.query("Harga_Rp <= @DEFAULT_BUDGET")
        count = f"{len(affordable):,}".replace(",", ".")
        counter = self.counters(app)[0]
        self.assertEqual(counter["value"], count)
        self.assertEqual(counter["frames"][-1], count)
        curve = self.components(app, "budget_slider")[0]
        self.assertEqual(curve["budget"], DEFAULT_BUDGET)
        for x, y in curve["points"]:
            self.assertEqual(y, int(self.market.Harga_Rp.le(x).sum()))
        app.number_input(key="budget").set_value(500_000_000).run()
        self.assertEqual(self.counters(app)[0]["frames"], [])
        self.assertEqual(self.components(app, "budget_slider")[0]["budget"], 500_000_000)

    def test_ranking_uses_full_city_denominator_and_keeps_zero_matches(self):
        affordable = self.market.query("Harga_Rp <= 500000000")
        scores = budget_breakdown(self.market, affordable)
        self.assertEqual(len(scores), 5)
        self.assertTrue(scores.share.is_monotonic_decreasing)
        for row in scores.itertuples():
            self.assertEqual(row.total, int(self.market.Kota.eq(row.Kota).sum()))
            self.assertEqual(row.matches, int(affordable.Kota.eq(row.Kota).sum()))
            self.assertAlmostEqual(row.share, row.matches / row.total)
        self.assertTrue(budget_breakdown(self.market, affordable.iloc[:0]).matches.eq(0).all())

    def test_budget_comparison_and_ranking_use_the_active_scope(self):
        app = self.start()
        self.assertIsNone(self.components(app, "budget_slider")[0]["comparison"])
        app.toggle(key="show_comparison").set_value(True).run()
        app.button(key="preset-500000000").click().run()
        self.assertEqual(self.components(app, "budget_slider")[0]["extra"], 847)
        rank = self.components(app, "region_ranking")[0]
        self.assertEqual(rank["rows"][0]["city"], "Bogor")
        app.radio(key="ranking_sort").set_value("Persentase").run()
        rank = self.components(app, "region_ranking")[0]
        self.assertEqual(rank["rows"][0]["city"], "Bekasi")
        app.number_input(key="comparison_budget").set_value(1_000_000_000).run()
        self.assertEqual(app.number_input(key="budget").value, 500_000_000)
        self.assertEqual(self.components(app, "budget_slider")[0]["extra"], 1029)
        app.toggle(key="show_comparison").set_value(False).run()
        self.assertIsNone(self.components(app, "budget_slider")[0]["comparison"])
        self.assertFalse(any(widget.key == "comparison_budget" for widget in app.number_input))
        app.button(key="nav-0").click().run()
        app.button(key="nav-1").click().run()
        app.toggle(key="show_comparison").set_value(True).run()
        self.assertEqual(self.components(app, "budget_slider")[0]["comparison"], 1_000_000_000)
        self.assertEqual(app.number_input(key="budget").value, 500_000_000)

    def test_animations_replay_after_navigation_but_not_filter_changes(self):
        app = self.start()
        for name in ("budget_slider", "region_ranking"):
            self.assertTrue(self.components(app, name)[0]["animate"])
        for _ in range(2):
            app.radio(key="explore_view").set_value("Spesifikasi").run()
            self.assertTrue(self.components(app, "region_bars")[0]["animate"])
            self.assertTrue(self.counters(app)[0]["frames"])
            app.number_input(key="budget").set_value(750_000_000).run()
            self.assertFalse(self.components(app, "region_bars")[0]["animate"])
            self.assertFalse(self.counters(app)[0]["frames"])
            app.radio(key="explore_view").set_value("Anggaran").run()
            self.assertTrue(self.components(app, "budget_slider")[0]["animate"])
            self.assertTrue(self.counters(app)[0]["frames"])

    def test_budget_and_filters_survive_navigation_and_reset(self):
        app = self.start()
        app.button(key="preset-500000000").click().run()
        self.assertEqual(app.number_input(key="budget").value, 500_000_000)
        app.multiselect(key="regions").set_value(["Bekasi"]).run()
        app.number_input(key="budget").set_value(620_000_000).run()
        app.button(key="nav-0").click().run()
        app.button(key="nav-1").click().run()
        app.radio(key="explore_view").set_value("Spesifikasi").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.number_input(key="budget").value, 620_000_000)
        expected = self.market.query("Kota == 'Bekasi' and Harga_Rp <= 620000000")
        table = app.dataframe[0].value
        pd.testing.assert_frame_equal(table.reset_index(drop=True),
                                      expected[LISTING_COLUMNS].reset_index(drop=True), check_dtype=False)
        app.button(key="reset_filters").click().run()
        self.assertEqual(app.number_input(key="budget").value, DEFAULT_BUDGET)
        self.assertEqual(len(app.multiselect(key="regions").value), 5)

    def test_specs_charts_match_valid_listings_and_search_does_not_change_kpis(self):
        app = self.start()
        app.radio(key="explore_view").set_value("Spesifikasi").run()
        self.assertFalse(app.exception)
        affordable = self.market.query("Harga_Rp <= @DEFAULT_BUDGET")
        expected = affordable.query("Luas_Bangunan_m2 > 0").groupby("Kota").Luas_Bangunan_m2.median()
        rooms = self.figures(app)[0]["data"][0]
        sizes = self.components(app, "region_bars")[0]["rows"]
        self.assertEqual({row["city"]: row["value"] for row in sizes}, expected.map(area_text).to_dict())
        expected_grid = affordable.groupby(["Kamar_Tidur", "Kamar_Mandi"]).size()
        for y, row in enumerate(rooms["z"], 1):
            for x, count in enumerate(row, 1):
                self.assertEqual(count, expected_grid.get((x, y), 0))
        metrics = [m["value"] for m in self.counters(app)]
        app.text_input(key="listing_search").set_value("no such listing 12345").run()
        self.assertTrue(app.dataframe[0].value.empty)
        self.assertEqual([m["value"] for m in self.counters(app)], metrics)

    def test_region_focus_filters_details_without_removing_comparison_bars(self):
        app = self.start()
        app.session_state.region_focus = "Jakarta"
        app.radio(key="explore_view").set_value("Spesifikasi").run()
        chart = self.components(app, "region_bars")[0]
        self.assertEqual(chart["selected"], "Jakarta")
        self.assertEqual(len(chart["rows"]), 5)
        self.assertIn("+5 m²", next(row for row in chart["rows"] if row["city"] == "Jakarta")["summary"])
        jakarta = next(row for row in chart["rows"] if row["city"] == "Jakarta")
        self.assertEqual(jakarta["count"], "7")
        self.assertTrue(jakarta["smallSample"])
        self.assertIn("44,5 m²–72 m²", jakarta["tooltip"])
        self.assertEqual([m["value"] for m in self.counters(app)], ["55 m²", "7"])
        self.assertEqual(set(app.dataframe[0].value.Kota), {"Jakarta"})
        app.multiselect(key="regions").set_value(["Bekasi"]).run()
        self.assertIsNone(app.session_state.region_focus)

    def test_empty_and_unreadable_data(self):
        app = self.start()
        app.number_input(key="budget").set_value(0).run()
        self.assertEqual(self.counters(app)[0]["value"], "0")
        self.assertTrue(app.info)
        app.radio(key="explore_view").set_value("Spesifikasi").run()
        self.assertTrue(app.info)
        self.assertFalse(self.figures(app))
        app.multiselect(key="regions").set_value([]).run()
        self.assertIn("Pilih setidaknya satu wilayah", app.info[0].value)

    def test_overview_methods_and_findings(self):
        app = self.start(explore=False)
        self.assertEqual([m["value"] for m in self.counters(app)], ["2.304", "5", "Rp690 juta"])
        self.assertIn("50% harga tengah Rp540 juta–Rp1,28 miliar", [caption.value for caption in app.caption])
        app.button(key="nav-2").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any(header.value == "Penyiapan data" for header in app.header))
        self.assertEqual(app.expander[0].label, "Cara model diuji")
        self.assertTrue(any(button.label == "Hitung estimasi" for button in app.button))
        self.assertEqual([m["value"] for m in self.counters(app)], ["Rp485,2 juta", "Rp202,07 juta", "456"])
        errors_chart = next(chart for chart in app.get("plotly_chart") if chart.proto.id.endswith("-city-model-errors"))
        errors = json.loads(errors_chart.proto.spec)["data"][0]
        self.assertEqual(errors["y"][0], "Jakarta")
        self.assertEqual(errors["text"][0], "Rp2,46 miliar")
        app.selectbox(key="scenario_city").set_value("Jakarta").run()
        next(button for button in app.button if button.label == "Hitung estimasi").click().run()
        self.assertTrue(any("Rp2,46 miliar dari 28 listing uji" in caption.value for caption in app.caption))
        app.selectbox(key="scenario_city").set_value("Bogor").run()
        self.assertFalse(any(metric.label == "Estimasi harga penawaran" for metric in app.metric))
        app.button(key="nav-3").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(self.figures(app)[0]["data"][0]["x"], [847, 182])

    def test_scatter_highlights_city_without_filtering_other_listings(self):
        app = self.start(explore=False)
        app.button(key="nav-2").click().run()

        def scatter():
            element = next(chart for chart in app.get("plotly_chart")
                           if chart.proto.id.endswith("-actual-vs-estimate"))
            return json.loads(element.proto.spec)

        original = scatter()
        picker = app.selectbox(key="scatter-city")
        self.assertEqual(picker.value, "Semua kota")
        picker.set_value("Jakarta").run()
        self.assertFalse(app.exception)
        highlighted = scatter()
        context, focus = highlighted["data"]
        self.assertEqual(len(context["x"]) + len(focus["x"]), len(original["data"][0]["x"]))
        self.assertTrue(focus["text"])
        self.assertTrue(all(label.startswith("Jakarta") for label in focus["text"]))
        self.assertFalse(any(label.startswith("Jakarta") for label in context["text"]))
        self.assertEqual(focus["marker"]["symbol"], "diamond")
        for axis in ("xaxis", "yaxis"):
            self.assertEqual(highlighted["layout"][axis]["range"], original["layout"][axis]["range"])
        app.selectbox(key="scatter-city").set_value("Semua kota").run()
        self.assertEqual(scatter()["data"], original["data"])

    def test_model_holdout_and_simulator(self):
        clean, excluded = prepare_model_data(self.market)
        self.assertEqual(len(clean) + sum(excluded.values()), len(self.market))
        result = evaluate_models(clean)
        self.assertTrue(set(result.train.location_group).isdisjoint(result.predictions.location_group))
        self.assertEqual(set(result.train.Kota), set(result.predictions.Kota))
        self.assertEqual(result.selected, result.scores.loc[result.scores.cv_mae.idxmin(), "model"])
        self.assertIn(BASELINE, set(result.scores.model))
        self.assertIn(CITY_BASELINE, set(result.scores.model))
        self.assertTrue((result.scores.cv_min <= result.scores.cv_mae).all())
        self.assertTrue((result.scores.cv_mae <= result.scores.cv_max).all())
        local_median = result.train.groupby("Kota").Harga_Rp.median()
        expected_city_error = (result.predictions.actual - result.predictions.Kota.map(local_median)).abs().mean()
        self.assertAlmostEqual(result.scores.set_index("model").loc[CITY_BASELINE, "test_mae"], expected_city_error)
        self.assertAlmostEqual(result.predictions.error.mean(),
                               result.scores.set_index("model").loc[result.selected, "test_mae"])
        values = result.scenario_bounds("Bekasi").loc["median"].to_dict()
        self.assertGreater(result.estimate("Bekasi", values), 0)
        values[NUMERIC_FEATURES[0]] = 0
        with self.assertRaises(ValueError):
            result.estimate("Bekasi", values)

    def test_median_baseline_remains_eligible_when_challenger_is_worse(self):
        clean, _ = prepare_model_data(self.market)

        def no_improvement():
            return iter([
                (BASELINE, DummyRegressor(strategy="median")),
                ("Patokan ekstrem", DummyRegressor(strategy="constant", constant=1e15)),
            ])

        with patch("housing_model.candidates", side_effect=no_improvement):
            result = evaluate_models(clean)
        self.assertEqual(result.selected, BASELINE)
        example = result.scenario_bounds("Bekasi").loc["min"].to_dict()
        self.assertEqual(result.estimate("Bekasi", example), result.train.Harga_Rp.median())

    def test_city_median_uses_global_fallback_for_unseen_city(self):
        model = CityMedianRegressor().fit(pd.DataFrame({"Kota": ["A", "B", "B"]}), pd.Series([10, 30, 40]))
        self.assertEqual(model.predict(pd.DataFrame({"Kota": ["A", "B", "C"]})).tolist(), [10, 35, 30])

    def test_unreadable_workbook(self):
        import streamlit as st

        st.cache_data.clear()
        with patch("pandas.read_excel", side_effect=BadZipFile("invalid workbook")):
            app = AppTest.from_file(str(ROOT / "app.py")).run()
        self.assertFalse(app.exception)
        self.assertIn("Data listing tidak bisa dibaca", app.error[0].value)
