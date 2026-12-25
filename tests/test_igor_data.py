"""Igor analysis bundles: recreation-macro parsing, Tc logger files and the API."""
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import matplotlib.pyplot as plt
import numpy as np
from fastapi.testclient import TestClient

import api
import igor_data

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import import_igor_bundle  # noqa: E402

RECREATION = "\r".join([
    "Window Graph7() : Graph",
    "\tPauseUpdate; Silent 1",
    "\tString fldrSav0= GetDataFolder(1)",
    "\tSetDataFolder root:Sample6C:",
    "\tDisplay /W=(1232,136,1973,1015) Freq_1,Freq_2 vs Temp_K",
    "\tAppendToGraph/R Therm_R vs Temp_K",
    "\tSetDataFolder fldrSav0",
    "\tModifyGraph mode=4",
    "\tModifyGraph rgb(Freq_1)=(65535,0,0),rgb(Freq_2)=(0,0,65535)",
    "\tModifyGraph offset(Freq_2)={0,500000}",
    "\tModifyGraph log(right)=1",
    "\tModifyGraph prescaleExp(left)=-6",
    '\tLabel left "Frequency (\\\\u#2MHz)"',
    '\tLabel bottom "Temperature (K)"',
    "\tSetAxis bottom 4,10",
    '\tTextBox/C/N=text0/F=0 "Sample 6C cooling"',
    "EndMacro",
    "Window Table0() : Table",
    "\tEdit Freq_1",
    "EndMacro",
])

TC_HEADER = "\t".join(import_igor_bundle.TC_HEADER + [""] * 4)


def tc_text(temps, stray=False):
    header = ("`" if stray else "") + "\t".join([TC_HEADER] * 3)
    rows = [f"{i}\t{1.7e9 + i}\t{i / 60}\t{1000 + t}\t{t}\t{4.1e6 - 1e5 * t}\t{3.9e6}\t0.1\t0.2"
            for i, t in enumerate(temps)]
    return ("\n".join([header, *rows]) + "\n").encode("ascii")


class ParsingTests(unittest.TestCase):
    def test_graph_recipe(self):
        graphs = import_igor_bundle.parse_graphs(RECREATION)
        self.assertEqual(len(graphs), 1)  # the table window is not a graph
        graph = graphs[0]
        self.assertEqual(graph["title"], "Sample 6C cooling")
        self.assertEqual([t["y"] for t in graph["traces"]], ["Freq_1", "Freq_2", "Therm_R"])
        self.assertTrue(all(t["x"] == "Temp_K" and t["folder"] == "Sample6C:" for t in graph["traces"]))
        self.assertEqual(graph["traces"][1]["offset"], [0.0, 500000.0])
        self.assertEqual(graph["traces"][0]["rgb"], [1.0, 0.0, 0.0])
        self.assertTrue(graph["traces"][2]["right"])
        self.assertEqual({t["mode"] for t in graph["traces"]}, {4})
        self.assertEqual(graph["prescale"], {"left": -6})
        self.assertEqual(graph["log"], ["right"])
        self.assertEqual(graph["ranges"], {"bottom": [4.0, 10.0]})
        self.assertEqual(graph["labels"]["bottom"], "Temperature (K)")
        self.assertEqual(graph["unsupported"], [])

    def test_tc_file(self):
        info = import_igor_bundle.parse_tc(tc_text([10, 9, 8, 7, 6], stray=True))
        self.assertEqual(info["rows"], 5)
        self.assertEqual(info["header_repeats"], 3)
        self.assertEqual(info["direction"], "Cooled")
        updown = np.concatenate([np.linspace(11, 4.8, 30), np.linspace(4.8, 11, 30)])
        self.assertEqual(import_igor_bundle.sweep_direction(updown), "Cooled, then warmed")
        self.assertEqual(import_igor_bundle.sweep_direction(np.array([5.0, 5.2, 5.1])), "steady (within 0.5 K)")
        self.assertEqual(info["temperature_range"], [6.0, 10.0])
        self.assertIn("stray", info["header_note"])
        with self.assertRaises(ValueError):
            import_igor_bundle.parse_tc(b"Time\tTemp\n1\t2\n")

    def test_sample_hints_only_from_names(self):
        self.assertEqual(import_igor_bundle.sample_hint("241104/AhadAmbient_TcSwp_at3K_min_6C&6D.002"), "6C/6D")
        self.assertEqual(import_igor_bundle.sample_hint("241016/AhadAmbient.002_6a_DownSwp"), "6a/6b")
        self.assertIsNone(import_igor_bundle.sample_hint("241018/AhadAmbient.003"))

    def test_value_matching(self):
        values = np.array([4270469.95587, 4270194.22252, 3022034.88462])
        same = import_igor_bundle.same_values
        self.assertEqual(same(values.copy(), values), "identical")
        self.assertEqual(same(np.array([4270000.0, 4270000.0, 3020000.0]), values), "rounded to 3 significant figures")
        self.assertIsNone(same(np.array([4270000.0, 4270000.0, 3030000.0]), values))  # one value off
        self.assertIsNone(same(values[::-1].copy(), values))

    def test_legend_labels(self):
        text = '\tLegend/C/N=text0/J "\\s(\'Freq1_0.1\') Sampl #1_0.1min/K\r\\s(Freq_2) other"'
        self.assertEqual(import_igor_bundle.legend_labels(text), {"Freq1_0.1": ["Sampl #1_0.1min/K"], "Freq_2": ["other"]})

    def test_json_has_no_infinities(self):
        self.assertEqual(import_igor_bundle.finite({"r": [float("inf"), 1.0]}), {"r": [None, 1.0]})


def write_bundle(root: Path):
    (root / "tc").mkdir(parents=True)
    (root / "igor" / "demo").mkdir(parents=True)
    (root / "figures").mkdir()
    (root / "tc" / "t1.txt").write_bytes(tc_text(np.linspace(10, 4, 50)))
    temps = np.linspace(4, 10, 40)
    waves = {0: temps, 1: 4.1e6 - 1e5 * temps, 2: np.full(40, 3.9e6), 3: 1000 + temps}
    for index, values in waves.items():
        buffer = BytesIO()
        np.save(buffer, values)
        (root / "igor" / "demo" / f"w{index}.npy").write_bytes(buffer.getvalue())
    names = ["Temp_K", "Freq_1", "Freq_2", "Therm_R"]
    graph = import_igor_bundle.parse_graphs(RECREATION)[0]
    index = {name: i for i, name in enumerate(names)}
    for trace in graph["traces"]:
        trace["y_index"], trace["x_index"] = index[trace["y"]], index[trace["x"]]
    graph["plottable"] = True
    info = {"id": "demo", "source": "demo.pxp", "graphs": [graph], "waves": [
        {"index": i, "path": f"Sample6C:{n}", "name": n, "dtype": "float64", "shape": [40], "x0": 0.0, "dx": 1.0,
         "data_units": "", "x_units": "", "note": "", "stored": True} for i, n in enumerate(names)]}
    (root / "igor" / "demo" / "info.json").write_text(json.dumps(info))
    for name in ("history.txt", "procedures.txt", "recreation.txt"):
        (root / "igor" / "demo" / name).write_text("LoadWave/J \"Mac:241104:AhadAmbient.001\"\r")
    manifest = {"schema_version": 1, "label": "Demo", "tc_notes": "", "problems": [], "excluded": [], "figures": [],
                "tc": [{"id": "t1", "source": "241104/AhadAmbient.001", "name": "AhadAmbient.001", "date_folder": "241104",
                        "sample_hint": None, "rows": 50, "temperature_range": [4, 10], "direction": "Cooled",
                        "header_note": None, "loaded_by": []}],
                "igor": [{"id": "demo", "source": "demo.pxp", "bytes": 1, "waves": 4, "stored_waves": 4, "graphs": 1, "plottable_graphs": 1}]}
    (root / "manifest.json").write_text(json.dumps(manifest))


class ApiTests(unittest.TestCase):
    def test_routes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "bundle"
            write_bundle(root)
            alias = {"label": "Demo", "path": str(root), "remote_prefix": "x", "kind": "igor"}
            for cached in (igor_data.manifest, igor_data.igor_info, igor_data.wave_values, igor_data.tc_table):
                cached.cache_clear()
            with patch.dict(api.DATASET_ALIASES, {"demoigor": alias}), patch.object(api, "INLINE_PLOTS", True):
                client = TestClient(api.app)
                headers = {"X-Dataset": "demoigor"}
                loaded = client.post("/api/dataset/load", json={"path": "demoigor"}).json()
                self.assertEqual((loaded["kind"], loaded["count"]), ("igor", 1))
                self.assertEqual(client.get("/api/igor/tc/plot", headers=headers, params={"files": "t1"}).status_code, 200)
                self.assertEqual(client.get("/api/igor/tc/plot", headers=headers, params={"files": "t1", "y": "bad"}).status_code, 400)
                self.assertEqual(client.get("/api/igor/tc/t1", headers=headers).json()["total"], 50)
                graph = client.get("/api/igor/files/demo/graphs/Graph7/plot", headers=headers)
                self.assertEqual(graph.status_code, 200, graph.text)
                self.assertEqual(client.get("/api/igor/files/demo/waves/1/plot", headers=headers, params={"x": 0}).status_code, 200)
                values = client.get("/api/igor/files/demo/waves/1/values", headers=headers).json()
                self.assertAlmostEqual(values["rows"][0][0], 4.1e6 - 4e5)
                self.assertEqual(client.get("/api/igor/files/demo/text/history", headers=headers).json()["text"],
                                 'LoadWave/J "Mac:241104:AhadAmbient.001"\n')
                self.assertEqual(client.get("/api/igor/files/missing", headers=headers).status_code, 404)
                self.assertEqual(client.get("/api/igor/files/demo/waves/99/plot", headers=headers).status_code, 404)

    def test_graph_applies_recipe(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_bundle(root)
            info = json.loads((root / "igor" / "demo" / "info.json").read_text())
            figure, drawn, skipped = igor_data.graph_figure(
                info["graphs"][0], lambda i: np.load(root / "igor" / "demo" / f"w{i}.npy"), info["waves"])
            try:
                self.assertEqual((drawn, skipped), (3, []))
                left, right = figure.axes
                lines = left.get_lines()
                # prescale 10^-6: Freq_1 at T = 4 K is 3.7 MHz; Freq_2 is lifted by its 0.5 MHz offset.
                self.assertAlmostEqual(lines[0].get_ydata()[0], 3.7)
                self.assertAlmostEqual(lines[1].get_ydata()[0], 4.4)
                self.assertEqual(left.get_xlim(), (4.0, 10.0))
                self.assertEqual(right.get_yscale(), "log")
                self.assertEqual(lines[0].get_color(), (1.0, 0.0, 0.0))
            finally:
                plt.close(figure)


if __name__ == "__main__":
    unittest.main()
