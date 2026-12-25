"""Beamline scans preserve source coordinates rather than using field logic."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import matplotlib.pyplot as plt
import numpy as np
from fastapi.testclient import TestClient

import api
from scan_data import read_table, suggested_axes, make_plot


class ScanDataTests(unittest.TestCase):
    def tearDown(self):
        plt.close("all")

    def test_scan_coordinates_and_zeros_are_not_field_or_counter_data(self):
        frame = read_table(b'H K L Epoch Detector corrdet\n0 1 0 10 0 0\n0 2 0 11 4 2\n0 3 0 12 0 0\n')
        x, y, coordinates = suggested_axes(frame)
        self.assertEqual(x, "K")
        self.assertEqual(y, "corrdet")
        figure, axis = make_plot(frame, x, y)
        np.testing.assert_array_equal(axis.lines[0].get_xdata(), [1, 2, 3])
        np.testing.assert_array_equal(axis.lines[0].get_ydata(), [0, 2, 0])
        self.assertEqual(axis.get_xlabel(), "K (source values)")
        self.assertNotIn("tesla", axis.get_xlabel().lower())
        self.assertEqual(coordinates, ["K"])

    def test_empty_and_malformed_scans_are_explicit(self):
        frame = read_table(b'H K Detector\n')
        self.assertEqual(frame.shape, (0, 3))
        with self.assertRaises(ValueError):
            make_plot(frame, "H", "Detector")
        for raw in (b'H K\n1 2 3\n', b'H H\n1 2\n', b'H K\n1 nan\n'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                read_table(raw)

    def test_color_plot_uses_recorded_values_without_grid_interpolation(self):
        frame = read_table(b'Theta Chi Detector\n1 2 0\n2 2 10\n1 3 20\n')
        figure, axis = make_plot(frame, "Theta", "Chi", "Detector")
        np.testing.assert_array_equal(axis.collections[0].get_offsets(), frame[["Theta", "Chi"]].values)
        np.testing.assert_array_equal(axis.collections[0].get_array(), [0, 10, 20])
        self.assertEqual(len(figure.axes), 2)

    def test_http_scan_pagination_plot_validation_and_authentication(self):
        frame = read_table(b'H K Detector\n0 1 0\n0 2 4\n0 3 0\n')
        entry = {"id": "run1_001", "run": "1", "filename": "001.txt"}
        headers = {"X-Dataset": "anl2019", "X-App-Password": "test-only"}
        with TemporaryDirectory() as directory, \
             patch.object(api, "APP_PASSWORD", "test-only"), \
             patch.object(api, "_scan_source", return_value=(entry, frame, "#D source date")), \
             patch.object(api, "INLINE_PLOTS", True), \
             patch.object(api.cli, "PLOTS_DIR", Path(directory)), TestClient(api.app) as client:
            self.assertEqual(client.get('/api/scans').status_code, 401)
            response = client.get('/api/scans/run1_001?offset=1&limit=1', headers=headers)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["rows"], [{"H": 0.0, "K": 2.0, "Detector": 4.0}])
            response = client.get('/api/scans/run1_001/plot?x=K&y=Detector', headers=headers)
            self.assertTrue(response.json()["url"].startswith('data:image/png;base64,'))
            self.assertEqual(client.get('/api/scans/run1_001/plot?x=Field&y=Detector', headers=headers).status_code, 400)
            self.assertEqual(client.get('/api/scans/run1_001?offset=-1', headers=headers).status_code, 422)


if __name__ == "__main__":
    unittest.main()
