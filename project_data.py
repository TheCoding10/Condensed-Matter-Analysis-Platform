"""Project workbooks keep their own coordinates and table structure."""
from functools import lru_cache
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

import remote_data


@lru_cache(maxsize=8)
def load_bundle(local_path: str, remote_prefix: str):
    if remote_data.enabled():
        raw = remote_data._fetch(f"{remote_prefix}/bundle.json")
    else:
        raw = (Path(local_path).expanduser() / "bundle.json").read_bytes()
    bundle = json.loads(raw)
    if bundle.get("schema_version") != 1:
        raise ValueError("Unsupported project data format")
    return bundle


def make_chart(chart):
    figure, axis = plt.subplots(figsize=(8, 5), constrained_layout=True)
    for series in chart["series"]:
        x = np.array([np.nan if v is None else v for v in series["x"]], dtype=float)
        y = np.array([np.nan if v is None else v for v in series["y"]], dtype=float)
        if len(x) != len(y):
            plt.close(figure)
            raise ValueError("Mismatched source chart arrays")
        axis.plot(x, y, marker=".", markersize=4, linewidth=0.7, label=series["label"])
    axis.set(xlabel=chart["x_label"], ylabel=chart["y_label"], title=chart["title"])
    axis.grid(alpha=0.25)
    axis.legend(frameon=False)
    return figure, axis
