"""Transport imports must not invent time, thermometry, or frequency axes."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import matplotlib.pyplot as plt
import numpy as np

import api
from dataset_analyzer import DatasetAnalyzer
from experiment_loader import read_experiment_file
from visualization import make_line_plot, plot_experiment, standard_plot_specs


class TransportImportTests(unittest.TestCase):
    def experiment(self):
        text = ("Transport trace\nsource_file: example.pxp\n"
                "nominal_temperature_k: 0.3\n"
                "Field_1\tResistance (a.u.)\n0\t0\n1\t-1\n2\t3\n3\t4\n")
        text += "".join(f"{x}\t{2+x}\n" for x in np.linspace(0, 3, 400))
        return read_experiment_file("transport.txt", BytesIO(text.encode()))

    def tearDown(self):
        plt.close("all")

    def test_missing_channels_stay_missing_and_resistance_zero_is_preserved(self):
        experiment = self.experiment()
        self.assertIsNone(experiment.min_temperature)
        self.assertEqual(experiment.metadata["nominal_temperature_k"], "0.3")
        self.assertEqual(list(experiment.dataframe), ["Field_1", "Resistance (a.u.)"])
        specs = standard_plot_specs(experiment)
        self.assertEqual((specs[0].x_column, specs[0].y_column), ("Field_1", "Resistance (a.u.)"))
        self.assertIsNone(specs[1].y_column)
        self.assertIsNone(specs[2].y_column)
        figure, axis = make_line_plot(experiment, x_column=specs[0].x_column,
                                     y_column=specs[0].y_column, title=specs[0].title)
        np.testing.assert_array_equal(axis.lines[0].get_ydata()[:4], [0, -1, 3, 4])
        self.assertEqual(axis.get_xlabel(), "Field_1 (T)")
        self.assertEqual(axis.get_ylabel(), "Resistance (a.u.)")
        self.assertIn("nominal 0.3 K", axis.get_title())

    def test_cli_dashboard_and_auto_analysis_accept_field_only_transport(self):
        experiment = self.experiment()
        with TemporaryDirectory() as directory:
            self.assertEqual(len(plot_experiment(experiment, output_dir=directory)), 1)
            with patch.object(api, "_find_experiment", return_value=experiment), \
                 patch.object(api.cli, "PLOTS_DIR", Path(directory)), \
                 patch.object(api, "_plot_url", return_value="plot.png"):
                response = api.standard_plots("transport.txt", None)
            self.assertIsNotNone(response["plots"][0]["url"])
            self.assertIsNone(response["plots"][1]["url"])
            self.assertIsNone(response["plots"][2]["url"])
        analysis = DatasetAnalyzer(experiment.dataframe).analyze()
        self.assertEqual(analysis.independent_variable, "Field_1")
        self.assertIn("Resistance (a.u.)", analysis.measurements)


if __name__ == "__main__":
    unittest.main()
