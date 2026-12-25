"""Recorded beamline scans with explicit, selectable source coordinates."""
from functools import lru_cache
from io import StringIO
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import remote_data

COORDINATES = {"H", "K", "L", "Theta", "Two_Theta", "Chi", "Phi", "Alpha", "Beta"}


def read_table(raw: bytes) -> pd.DataFrame:
    lines = raw.decode("utf-8-sig").splitlines()
    if not lines:
        raise ValueError("Empty scan file: no column header")
    columns = lines[0].split()
    if len(columns) != len(set(columns)):
        raise ValueError("Duplicate scan column names")
    rows = [line.split() for line in lines[1:] if line.strip()]
    if any(len(row) != len(columns) for row in rows):
        raise ValueError("Scan row width does not match its source header")
    if not rows:
        return pd.DataFrame(columns=columns, dtype=float)
    values = np.loadtxt(StringIO("\n".join(" ".join(row) for row in rows)), ndmin=2)
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite source reading; requires explicit handling")
    return pd.DataFrame(values, columns=columns)


def suggested_axes(frame):
    varying = [column for column in frame if frame[column].nunique() > 1]
    coordinates = [c for c in varying if c in COORDINATES or c.startswith(("Kohzu_", "Cryo_stage_", "UN_"))]
    first = frame.columns[0] if len(frame.columns) else None
    if first in coordinates and first not in {"H", "K", "L"}:
        x = first
    else:
        reciprocal = [c for c in ("H", "K", "L") if c in coordinates]
        x = max(reciprocal, key=lambda c: frame[c].max() - frame[c].min()) if reciprocal else next(iter(coordinates), None)
    if x is None:
        x = "Epoch" if "Epoch" in varying else next(iter(varying), first)
    candidates = ["corrdet", "Detector", "imroi1", "IMROI0", "ccd_sig", "ccd_tot", "imtot", "Ion_Ch_4", "Ion_Ch_3", "Ion_Ch_2", "Ion_Ch_1"]
    y = next((c for c in candidates if c in varying and c != x), None)
    if y is None:
        y = next((c for c in candidates if c in frame and c != x), None)
    return x, y, coordinates


def _fetch(local_path, remote_prefix, relative):
    if remote_data.enabled():
        return remote_data._fetch(f"{remote_prefix}/{relative}")
    return (Path(local_path).expanduser() / relative).read_bytes()


@lru_cache(maxsize=8)
def load_manifest(local_path, remote_prefix):
    manifest = json.loads(_fetch(local_path, remote_prefix, "platform_data/manifest.json"))
    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported scan manifest")
    return manifest


def entry_for(local_path, remote_prefix, scan_id):
    for entry in load_manifest(local_path, remote_prefix)["scans"]:
        if entry["id"] == scan_id:
            return entry
    raise KeyError("Scan not found")


@lru_cache(maxsize=16)
def load_scan(local_path, remote_prefix, scan_id):
    entry = entry_for(local_path, remote_prefix, scan_id)
    return (read_table(_fetch(local_path, remote_prefix, entry["data_path"])),
            _fetch(local_path, remote_prefix, entry["metadata_path"]).decode("utf-8-sig"))


def make_plot(frame, x, y, color=None, mode="line"):
    if not len(frame):
        raise ValueError("This scan has no recorded points")
    if any(column not in frame for column in [x, y, *([color] if color else [])]):
        raise ValueError("Choose axes from the recorded scan columns")
    if mode not in {"line", "scatter"}:
        raise ValueError("Unknown plot mode")
    figure, axis = plt.subplots(figsize=(8, 5), constrained_layout=True)
    if color:
        points = axis.scatter(frame[x], frame[y], c=frame[color], s=9, cmap="viridis")
        figure.colorbar(points, ax=axis, label=f"{color} (source values)")
    elif mode == "scatter":
        axis.scatter(frame[x], frame[y], s=9)
    else:
        axis.plot(frame[x], frame[y], linewidth=0.7, marker=".", markersize=2)
    axis.set(xlabel=f"{x} (source values)", ylabel=f"{y} (source values)", title=f"{y} vs {x}")
    axis.grid(alpha=0.25)
    return figure, axis
