"""Regression checks for rendered data coordinates and shared plotting paths."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.figure import Figure
import numpy as np
import pandas as pd

import api
from dataset_analyzer import DatasetAnalyzer, clean_dataframe
from quantum_oscillations import analyze_quantum_oscillations, plot_quantum_oscillations
import visualization as v


class PlottingTests(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame({
            "Field_1": np.linspace(1, 20, 400),
            "Timestamp_1": np.arange(400, dtype=float),
            "RuO_T_1": np.full(400, 0.5),
            "Angle_1": np.zeros(400),
            "Counter_1": 1000 + np.sin(np.arange(400) / 10),
        })
        self.experiment = SimpleNamespace(dataframe=self.frame, filename="example.txt")

    def tearDown(self):
        plt.close("all")

    def test_cli_signal_axes_for_both_data_schemas(self):
        for signal in ("Counter_1", "FQ1_1", "FQ2_1"):
            with self.subTest(signal=signal):
                frame = self.frame.rename(columns={"Counter_1": signal})
                experiment = SimpleNamespace(dataframe=frame, filename="example.txt")
                with patch.object(v.plt, "close"):
                    v.plot_magnetic_field_vs_counter(experiment, save=False)
                axis = plt.gcf().axes[0]
                np.testing.assert_array_equal(axis.lines[0].get_xdata(), frame["Field_1"])
                np.testing.assert_array_equal(axis.lines[0].get_ydata(), frame[signal])
                self.assertEqual(axis.get_xlabel(), "Field_1 (T)")
                self.assertEqual(axis.get_ylabel(), signal)
                plt.close("all")

    def test_dashboard_uses_the_same_axes_as_cli(self):
        captured = []
        original = v.make_line_plot

        def capture(experiment, **kwargs):
            figure, axis = original(experiment, **kwargs)
            captured.append((axis.lines[0].get_xdata(), axis.lines[0].get_ydata(), axis.get_title()))
            return figure, axis

        with TemporaryDirectory() as directory, \
             patch.object(api, "_find_experiment", return_value=self.experiment), \
             patch.object(api, "make_line_plot", side_effect=capture), \
             patch.object(api.cli, "PLOTS_DIR", Path(directory)), \
             patch.object(api, "save_figure"), \
             patch.object(api, "_plot_url", return_value="plot.png"):
            result = api.standard_plots("example.txt", None)
        expected = (("Field_1", "Counter_1"), ("RuO_T_1", "Field_1"), ("Timestamp_1", "Field_1"))
        self.assertEqual(len(captured), 3)
        for (x, y, title), (x_column, y_column) in zip(captured, expected):
            np.testing.assert_array_equal(x, self.frame[x_column])
            np.testing.assert_array_equal(y, self.frame[y_column])
        self.assertEqual(result["plots"][2]["title"], "Magnetic Field vs Time")

    def test_invalid_readings_are_gaps_without_mutating_raw_data(self):
        self.frame.loc[1, "Counter_1"] = 0
        self.frame.loc[2, "Counter_1"] = 9.91e37
        self.frame.loc[3, "Field_1"] = np.inf
        figure, axis = v.make_line_plot(self.experiment, x_column="Field_1", y_column="Counter_1", title="Frequency vs Field")
        self.assertTrue(np.isnan(axis.lines[0].get_ydata()[1:3]).all())
        self.assertTrue(np.isnan(axis.lines[0].get_xdata()[3]))
        self.assertEqual(self.frame.loc[1, "Counter_1"], 0)
        self.assertEqual(self.frame.loc[2, "Counter_1"], 9.91e37)
        self.assertEqual(clean_dataframe(self.frame).loc[0, "Angle_1"], 0)

    def test_thermometry_and_steps_are_not_sample_signals(self):
        frame = self.frame.drop(columns="Counter_1").assign(Cernox_R_1=10, SmpCrnx_R_1=20, Steps_1=30)
        experiment = SimpleNamespace(dataframe=frame, filename="example.txt")
        self.assertIsNone(v.detect_columns(experiment).primary_measurement)
        self.assertEqual(v._axis_label("Cernox_R_1"), "Cernox_R_1 (Ω)")
        self.assertEqual(v._axis_label("SmpCrnx_T_1"), "SmpCrnx_T_1 (K)")

    def test_auto_axes_follow_field_angle_temperature_and_time(self):
        for category, swept_column in (("Magnetic Field", "Field_1"), ("Angle", "Angle_1"), ("Temperature", "RuO_T_1"), ("Time", "Timestamp_1")):
            with self.subTest(category=category):
                frame = self.frame.copy()
                frame["Field_1"] = 1.0
                if category != "Time":
                    frame[swept_column] = np.linspace(1, 20, len(frame))
                analyzer = DatasetAnalyzer(frame)
                analysis = analyzer.analyze()
                self.assertEqual(analysis.independent_variable, swept_column)
                self.assertEqual(analysis.independent_variable_category, category)
                with TemporaryDirectory() as directory, patch.object(Figure, "savefig"), patch.object(plt, "close"):
                    analyzer.generate_plots(output_dir=directory, include_oscillations=False)
                axis = plt.gcf().axes[0]
                np.testing.assert_array_equal(axis.lines[0].get_xdata(), frame[swept_column])
                np.testing.assert_array_equal(axis.lines[0].get_ydata(), frame["Counter_1"])
                plt.close("all")

    def test_one_off_angle_jump_does_not_replace_time(self):
        self.frame["Field_1"] = 1.0
        self.frame.loc[len(self.frame) - 1, "Angle_1"] = 90
        self.assertEqual(DatasetAnalyzer(self.frame).analyze().independent_variable, "Timestamp_1")

    def test_quantum_fft_axes_and_frequency_scale(self):
        field = np.linspace(10, 30, 4000)
        frame = pd.DataFrame({"Field": field, "Frequency": 1000 + 0.1 * field + np.sin(2 * np.pi * 600 / field)})
        result = analyze_quantum_oscillations(frame, "Field", "Frequency")
        self.assertIsNotNone(result)
        resolution = 1 / np.ptp(result.inverse_field)
        self.assertLess(abs(result.dominant_frequency_tesla - 600), resolution)
        with TemporaryDirectory() as directory, patch.object(Figure, "savefig"), patch.object(plt, "close"):
            plot_quantum_oscillations(result, name="example", signal_label="Frequency", output_dir=directory)
        residual, spectrum = plt.gcf().axes
        np.testing.assert_array_equal(residual.lines[0].get_xdata(), result.inverse_field)
        np.testing.assert_array_equal(residual.lines[0].get_ydata(), result.residual)
        self.assertEqual(residual.get_xlabel(), "1/B (1/T)")
        self.assertEqual(spectrum.get_xlabel(), "Oscillation frequency (T)")
        self.assertEqual(spectrum.get_ylabel(), "Power")


if __name__ == "__main__":
    unittest.main()
