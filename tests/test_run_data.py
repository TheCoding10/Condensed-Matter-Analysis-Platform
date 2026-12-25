"""Runs with a run log: per-sample transport channels, TDO gaps and overlays."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

import api
import run_data

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import import_run_log  # noqa: E402

HEADER = "Field_{n}\tLockinRG5_V_{n}\tLockinRG4_V_{n}\tSteps_{n}\tFQ1_{n}\tFQ1_avg_{n}\tTimestamp_{n}"


def write_run_file(folder: Path, number: str, field, rg5, steps, fq1):
    lines = [f"Clark_Test.{number}.txt Tue, Sep 15, 2026 3:29:55 AM ", "Magnet: None", "Comments: ",
             HEADER.format(n=number)]
    for i, (b, v, f) in enumerate(zip(field, rg5, fq1)):
        lines.append(f"{b}\t{v}\t{v / 2}\t{steps}\t{f}\t4.533471824E+21\t{i * 0.25}")
    path = folder / f"Clark_Test.{number}.txt"
    path.write_text("\r\n".join(lines) + "\r\n")
    return path


class RunDataTests(unittest.TestCase):
    def tearDown(self):
        plt.close("all")

    def test_channels_keep_source_names_units_and_gaps(self):
        frame = pd.DataFrame({
            "LockinRG5_V_057": [1e-4, 2e-4],
            "FQ1_057": [0.0, 1.5e6],
            "FQ1_avg_057": [4.533471824e21, 4.533471824e21],
        })
        np.testing.assert_allclose(run_data.series(frame, "LockinRG5_V"), [100.0, 200.0])
        fq = run_data.series(frame, "FQ1")
        self.assertTrue(np.isnan(fq[0]))  # zero = counter had no lock
        self.assertEqual(fq[1], 1.5e6)  # recorded value, no unit conversion
        self.assertTrue(np.isnan(run_data.series(frame, "FQ1_avg")).all())
        self.assertIsNone(run_data.series(frame, "LockinRG6_V"))
        self.assertEqual(run_data.channel_label("LockinRG5_V"), "LockinRG5_V (µV)")
        self.assertEqual(run_data.channel_label("FQ1"), "FQ1 (as recorded)")
        self.assertIsNone(run_data.channel_kind("FQ1_avg"))

    def test_legend_labels_use_only_recorded_angles(self):
        entry = {"log": {"steps_min": 6980, "steps_max": 6980, "temperature": 0.7},
                 "legend_angles": {"RG4": 40, "RG5": 50}}
        self.assertEqual(run_data.file_label(entry, "069", "LockinRG5_V", "angle"), "069 · 50°")
        self.assertEqual(run_data.file_label(entry, "069", "LockinRG4_V", "angle"), "069 · 40°")
        # The legends disagree and RG6 had no degree label: fall back to steps.
        self.assertEqual(run_data.file_label(entry, "069", "LockinRG6_V", "angle"), "069 · 6980 steps")
        self.assertEqual(run_data.file_label(entry, "069", "FQ1", "temperature"), "069 · 0.7 K (log)")
        unlabeled = {"log": {"steps_min": 230, "steps_max": 230}, "legend_angles": None}
        self.assertEqual(run_data.file_label(unlabeled, "014", "LockinRG5_V", "angle"), "014 · 230 steps")

    def test_offsets_stack_first_file_on_top_without_changing_shape(self):
        x = np.array([1.0, 2.0])
        figure = run_data.overlay_figure([("a", x, np.array([1.0, 2.0])), ("b", x, np.array([1.0, 2.0]))],
                                         x_name="Field", channel="LockinRG5_V", offset=10, title="t")
        first, second = figure.axes[0].lines
        np.testing.assert_allclose(first.get_ydata(), [11.0, 12.0])
        np.testing.assert_allclose(second.get_ydata(), [1.0, 2.0])
        self.assertIn("offset by 10", figure.axes[0].get_ylabel())
        self.assertEqual(figure.axes[0].get_xlabel(), "Magnetic field (T)")

    def test_experiments_tab_plots_transport_lockins_and_skips_dead_counters(self):
        from dataset_analyzer import DatasetAnalyzer
        from experiment_loader import Experiment
        from visualization import detect_columns
        field = np.linspace(0.5, 34.0, 500)
        frame = pd.DataFrame({
            "Field_057": field,
            "LockinRG5_V_057": 1e-4 * (1 + field / 30),
            "LockinRG4_V_057": 5e-5 * (1 + field / 20),
            "Chan2_V_057": np.full(field.size, 1e-5),
            "FQ1_057": np.zeros(field.size),  # counter never locked
            "Timestamp_057": np.arange(field.size) * 0.25,
        })
        analysis = DatasetAnalyzer(frame, name="t").analyze()
        self.assertEqual(analysis.independent_variable, "Field_057")
        self.assertEqual(set(analysis.measurements), {"LockinRG5_V_057", "LockinRG4_V_057"})
        experiment = Experiment("t.057.txt", None, frame, len(frame), len(frame.columns),
                                None, None, None, None, None, None, {})
        self.assertEqual(detect_columns(experiment).primary_measurement, "LockinRG5_V_057")
        frame["FQ1_057"] = 1.2e6 + field
        self.assertEqual(detect_columns(experiment).primary_measurement, "FQ1_057")

    def test_note_file_references(self):
        cases = {
            "Angle Measurements, Data Files: 008 to 019 (0º-54º).": [f"{n:03d}" for n in range(8, 20)],
            "AMRO, Data Files: 031, 033, 038, 041, 042": ["031", "033", "038", "041", "042"],
            "File 075 and 076: parallel field sweep.": ["075", "076"],
            "File 081-082: Test ramps up to 41 T at RG5 perpendicular": ["081", "082"],
            "File 089-106: contains fields sweeps for different temperature from 0.7K to 3.25 K.":
                [f"{n:03d}" for n in range(89, 107)],
            "Prepared for Temperature intervals field sweeps.": [],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(import_run_log.files_named(text), expected)

    def test_overlay_and_fft_endpoints_on_synthetic_run(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Day4").mkdir()
            field = np.linspace(0.5, 34.0, 4000)
            # 200 T oscillation in 1/B on a smooth background, in volts.
            rg5 = 1e-4 * (1 + field / 30) + 2e-6 * np.sin(2 * np.pi * 200 / field)
            fq1 = np.where(np.arange(field.size) % 50 == 0, 0.0, 1.2e6 + field)
            files = []
            for number, steps in (("057", 9450), ("058", 8956)):
                path = write_run_file(root / "Day4", number, field, rg5, steps, fq1)
                files.append({"number": number, "filename": path.name, "day": 4, "empty": False,
                              "columns": ["Field", "LockinRG5_V", "LockinRG4_V", "Steps", "FQ1", "FQ1_avg", "Timestamp"],
                              "log": {"steps_min": steps, "steps_max": steps, "temperature": None},
                              "legend_angles": {"RG5": 0 if number == "057" else 10}, "notes": []})
            (root / "platform_data").mkdir()
            (root / "platform_data" / "run_log.json").write_text(json.dumps({
                "schema_version": 1, "label": "test", "files": files, "notes": [], "tables": [],
                "references": [], "legend_sources": [], "problems": []}))
            alias = {**api.DATASET_ALIASES["maglab2026"], "path": str(root)}
            run_data.load_bundle.cache_clear()
            with patch.dict(api.DATASET_ALIASES, {"maglab2026": alias}), \
                    patch.object(api.remote_data, "enabled", return_value=False):
                api._datasets.pop("maglab2026", None)
                client = TestClient(api.app)
                loaded = client.post("/api/dataset/load", json={"path": "maglab2026"}).json()
                self.assertEqual((loaded["kind"], loaded["count"]), ("run", 2))
                headers = {"X-Dataset": "maglab2026"}
                response = client.get("/api/run/overlay", headers=headers, params={
                    "files": "057,058", "channel": "LockinRG5_V", "label_by": "angle"})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["skipped"], [])
                missing = client.get("/api/run/overlay", headers=headers, params={
                    "files": "057", "channel": "LockinRG6_V"})
                self.assertEqual(missing.status_code, 400)
                spectrum = client.get("/api/run/overlay", headers=headers, params={
                    "files": "057", "channel": "LockinRG5_V", "fft": "true", "min_field": 10}).json()
                peak = spectrum["peaks"][0]["dominant_frequency_tesla"]
                self.assertAlmostEqual(peak, 200, delta=5)
                self.assertEqual(client.get("/api/run/overlay", headers=headers, params={
                    "files": "057", "channel": "LockinRG5_V", "fft": "true", "x": "Steps"}).status_code, 400)
                api._datasets.pop("maglab2026", None)
            run_data.load_bundle.cache_clear()


if __name__ == "__main__":
    unittest.main()
