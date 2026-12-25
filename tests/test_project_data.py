"""Project workbook import retains scientific context and source coordinates."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import matplotlib.pyplot as plt
import numpy as np
from starlette.requests import Request

import api
import project_data
from tools.convert_project_workbooks import read_workbook, range_values


class ProjectDataTests(unittest.TestCase):
    def tearDown(self):
        plt.close("all")

    def test_cells_preserve_text_blanks_formulas_and_original_chart_axes(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "pt-111data.xlsx"
            with ZipFile(path, "w") as archive:
                archive.writestr("xl/workbook.xml", '''<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" r:id="rId1"/></sheets></workbook>''')
                archive.writestr("xl/_rels/workbook.xml.rels", '''<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>''')
                archive.writestr("xl/worksheets/sheet1.xml", '''<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
                <row r="1"><c r="A1" t="inlineStr"><is><t>Resistance (ohms)</t></is></c><c r="B1" t="inlineStr"><is><t>Temperature (K)</t></is></c></row>
                <row r="2"><c r="A2"><v>0</v></c><c r="B2"><v>14</v></c></row>
                <row r="3"><c r="A3"><v>2</v></c><c r="C3"><f>A3*2</f><v>4</v></c><c r="D3" t="inlineStr"><is><t>79/79</t></is></c></row>
                <row r="4"><c r="A4"><v>3</v></c><c r="B4"><v>16</v></c><c r="C4"><f t="shared" si="1"/></c></row>
                </sheetData></worksheet>''')
                archive.writestr("xl/charts/chart1.xml", '''<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><c:chart><c:title><a:t>Calibration</a:t></c:title><c:plotArea>
                <c:scatterChart><c:ser><c:xVal><c:numRef><c:f>Sheet1!$A$2:$A$4</c:f></c:numRef></c:xVal><c:yVal><c:numRef><c:f>Sheet1!$B$2:$B$4</c:f></c:numRef></c:yVal></c:ser></c:scatterChart>
                <c:valAx><c:axPos val="b"/><c:title><a:t>Resistance (Ohms)</a:t></c:title></c:valAx><c:valAx><c:axPos val="l"/><c:title><a:t>Temperature (K)</a:t></c:title></c:valAx>
                </c:plotArea></c:chart></c:chartSpace>''')
            workbook = read_workbook(path, Path(directory))
        lookup = {cell["address"]: cell for cell in workbook["sheets"][0]["cells"]}
        self.assertEqual(lookup["D3"]["value"], "79/79")
        self.assertEqual(lookup["C3"]["value"], 4)
        self.assertEqual(lookup["C3"]["formula"], "A3*2")
        self.assertIsNone(lookup["C4"]["value"])
        self.assertEqual(lookup["C4"]["formula_attributes"]["si"], "1")
        chart = workbook["charts"][0]
        _, axis = project_data.make_chart(chart)
        self.assertEqual(axis.get_xlabel(), "Resistance (Ohms)")
        self.assertEqual(axis.get_ylabel(), "Temperature (K)")
        np.testing.assert_array_equal(axis.lines[0].get_xdata(), [0, 2, 3])
        np.testing.assert_allclose(axis.lines[0].get_ydata(), [14, np.nan, 16], equal_nan=True)

    def test_nonlocal_or_multicolumn_chart_references_are_not_guessed(self):
        for reference in ("[external.xlsx]Sheet1!A1:B2", "Sheet1!A1:B2", "SUM(A1:A2)"):
            with self.subTest(reference=reference), self.assertRaises(ValueError):
                range_values(reference, [])

    def test_project_load_and_missing_plot_do_not_enter_field_analysis(self):
        bundle = {"workbooks": [{"id": "abc", "source": "data.xlsx", "charts": []}]}
        request = Request({"type": "http", "headers": [(b"x-dataset", b"pfltprojects")]})
        with patch.object(api, "_project_bundle", return_value=bundle):
            loaded = api.load_dataset(api.LoadDatasetRequest(path="pfltprojects"))
            self.assertEqual(loaded["kind"], "project")
            self.assertEqual(loaded["count"], 1)
            with self.assertRaises(api.HTTPException) as error:
                api.project_plot("missing", "chart1", request)
            self.assertEqual(error.exception.status_code, 404)
        with self.assertRaises(api.HTTPException) as error:
            api._load_dataset("pfltprojects")
        self.assertEqual(error.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
