"""Igor analysis bundles: Tc logger sweeps, Igor waves/graphs and result figures.

Reads what tools/import_igor_bundle.py writes. Igor graphs are redrawn from
their recreation macros: traces, x waves, offsets, colours, prescale, axis
labels, ranges and log scales. Fonts, annotations and layout are simplified;
the figure says so. Values are never altered beyond what the recipe states.
"""
from __future__ import annotations

from functools import lru_cache
from io import BytesIO
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

import remote_data

TC_CHANNELS = {
    # name -> (axis label, multiplier). The files state no units; Freq is shown
    # the way the group's Igor graphs show it (value / 10^6, labelled MHz).
    "Freq 1": ("Freq 1, red TDO coil (recorded value / 10^6; Igor labels this MHz)", 1e-6),
    "Freq 2": ("Freq 2, blue TDO coil (recorded value / 10^6; Igor labels this MHz)", 1e-6),
    "Volt 1": ("Volt 1 (as recorded, no unit stated)", 1.0),
    "Volt 2": ("Volt 2 (as recorded, no unit stated)", 1.0),
    "Therm_R": ("Therm_R (as recorded, no unit stated)", 1.0),
    "Temp_K": ("Temperature (K)", 1.0),
    "Time_min": ("Time (min)", 1.0),
}
TC_COLUMNS = ["Points", "Time_unix", "Time_min", "Therm_R", "Temp_K", "Freq 1", "Freq 2", "Volt 1", "Volt 2"]
MAX_TC_FILES = 16
PAGE_ROWS = 100


def _read(local_root: str, remote_prefix: str, relative: str) -> bytes:
    if remote_data.enabled():
        return remote_data._fetch(f"{remote_prefix}/{relative}")
    return (Path(local_root).expanduser() / relative).read_bytes()


@lru_cache(maxsize=4)
def manifest(local_root: str, remote_prefix: str) -> dict:
    data = json.loads(_read(local_root, remote_prefix, "manifest.json"))
    if data.get("schema_version") != 1:
        raise ValueError("Unsupported Igor bundle format")
    return data


@lru_cache(maxsize=16)
def igor_info(local_root: str, remote_prefix: str, pxp_id: str) -> dict:
    return json.loads(_read(local_root, remote_prefix, f"igor/{pxp_id}/info.json"))


_WAVE_CACHE: dict[tuple, np.ndarray] = {}
CACHE_LIMIT_BYTES = 4_000_000  # keep small waves; the six 80 MB raw pulses are re-read


def wave_values(local_root: str, remote_prefix: str, pxp_id: str, index: int) -> np.ndarray:
    key = (local_root, remote_prefix, pxp_id, index)
    if key in _WAVE_CACHE:
        return _WAVE_CACHE[key]
    values = np.load(BytesIO(_read(local_root, remote_prefix, f"igor/{pxp_id}/w{index}.npy")), allow_pickle=False)
    if values.nbytes <= CACHE_LIMIT_BYTES:
        if len(_WAVE_CACHE) >= 512:
            _WAVE_CACHE.pop(next(iter(_WAVE_CACHE)))
        _WAVE_CACHE[key] = values
    return values


wave_values.cache_clear = _WAVE_CACHE.clear  # same interface as the lru caches


MAX_DRAWN_POINTS = 40_000


def envelope(x: np.ndarray, y: np.ndarray, limit: int = MAX_DRAWN_POINTS):
    """Thin a long trace for drawing, keeping each bucket's min and max so peaks survive."""
    if len(y) <= limit:
        return x, y
    buckets = limit // 2
    edges = np.linspace(0, len(y), buckets + 1).astype(int)
    keep = []
    for start, stop in zip(edges[:-1], edges[1:]):
        chunk = y[start:stop]
        if not len(chunk) or not np.isfinite(chunk).any():
            continue
        low, high = start + int(np.nanargmin(chunk)), start + int(np.nanargmax(chunk))
        keep.extend(sorted({low, high}))
    keep = np.asarray(keep)
    return x[keep], y[keep]


@lru_cache(maxsize=64)
def tc_table(local_root: str, remote_prefix: str, tc_id: str) -> np.ndarray:
    lines = _read(local_root, remote_prefix, f"tc/{tc_id}.txt").decode("ascii").splitlines()
    rows = [line.split("\t")[: len(TC_COLUMNS)] for line in lines[1:] if line.strip()]
    return np.array([[float(v) for v in row] for row in rows]).reshape(-1, len(TC_COLUMNS))


def x_axis(info: dict, values: np.ndarray) -> np.ndarray:
    return info["x0"] + info["dx"] * np.arange(len(values))


def tc_figure(traces, *, x_name, y_name, title):
    figure, axis = plt.subplots(figsize=(8, 5.5), constrained_layout=True)
    colors = plt.cm.viridis(np.linspace(0.0, 0.9, max(len(traces), 1)))
    for index, (label, table) in enumerate(traces):
        x_label, x_scale = TC_CHANNELS[x_name]
        y_label, y_scale = TC_CHANNELS[y_name]
        x = table[:, TC_COLUMNS.index(x_name)] * x_scale
        y = table[:, TC_COLUMNS.index(y_name)] * y_scale
        axis.plot(x, y, marker=".", markersize=2.5, linewidth=0.8, color=colors[index], label=label)
    axis.set(xlabel=TC_CHANNELS[x_name][0], ylabel=TC_CHANNELS[y_name][0], title=title)
    axis.grid(alpha=0.25)
    axis.legend(frameon=False, fontsize=7)
    return figure


def graph_figure(graph: dict, load, wave_infos: list[dict]):
    """Redraw one Igor graph. `load(index)` returns a wave's values."""
    figure, axis = plt.subplots(figsize=(8, 5.5), constrained_layout=True)
    right = None
    scale = {axis_name: 10.0 ** exp for axis_name, exp in graph.get("prescale", {}).items()}
    y_scale_left, y_scale_right, x_scale = scale.get("left", 1.0), scale.get("right", 1.0), scale.get("bottom", 1.0)
    skipped, drawn = [], 0
    for trace in graph["traces"]:
        if trace.get("y_index") is None:
            continue
        y = np.asarray(load(trace["y_index"]))
        if y.ndim != 1 or np.iscomplexobj(y):
            skipped.append(f"{trace['y']} ({'complex' if np.iscomplexobj(y) else f'{y.ndim}-D'} wave)")
            continue
        if trace.get("x") and trace.get("x_index") is not None:
            x = np.asarray(load(trace["x_index"]))
            if x.shape != y.shape:
                skipped.append(f"{trace['y']} (x wave length differs)")
                continue
        elif trace.get("x"):
            skipped.append(f"{trace['y']} (x wave {trace['x']} missing)")
            continue
        else:
            x = x_axis(wave_infos[trace["y_index"]], y)
        target = axis
        y_scale = y_scale_left
        if trace.get("right"):
            right = right or axis.twinx()
            target, y_scale = right, y_scale_right
        dx, dy = trace.get("offset", [0.0, 0.0])
        style = {0: "-", 2: "", 3: "", 4: "-"}.get(trace.get("mode", 0), "-")
        marker = {2: ",", 3: "o", 4: "o"}.get(trace.get("mode", 0))
        px, py = envelope((x + dx) * x_scale, (y.astype(float) + dy) * y_scale)
        target.plot(px, py, linestyle=style or "none",
                    marker=marker, markersize=2.5, linewidth=0.9,
                    color=tuple(trace["rgb"]) if trace.get("rgb") else None, label=trace["trace"])
        drawn += 1
    labels = graph.get("labels", {})
    axis.set_xlabel(labels.get("bottom", ""))
    axis.set_ylabel(labels.get("left", ""))
    if right is not None:
        right.set_ylabel(labels.get("right", ""))
    for name, ax in (("left", axis), ("bottom", axis), ("right", right)):
        if ax is None:
            continue
        rng = graph.get("ranges", {}).get(name)
        log = name in graph.get("log", [])
        if name == "bottom":
            if log:
                ax.set_xscale("log")
            if rng:
                ax.set_xlim(*(v * x_scale for v in rng))
        else:
            if log:
                ax.set_yscale("log")
            if rng:
                ax.set_ylim(*(v * (y_scale_right if name == "right" else y_scale_left) for v in rng))
    axis.set_title(graph.get("title", ""))
    axis.grid(alpha=0.2)
    if drawn <= 24:
        handles, names = axis.get_legend_handles_labels()
        if right is not None:
            more = right.get_legend_handles_labels()
            handles, names = handles + more[0], names + more[1]
        if handles:
            axis.legend(handles, names, frameon=False, fontsize=7)
    return figure, drawn, skipped


def wave_figure(name: str, info: dict, y: np.ndarray, x: np.ndarray | None, x_name: str | None):
    figure, axis = plt.subplots(figsize=(8, 5), constrained_layout=True)
    values = np.abs(y) if np.iscomplexobj(y) else y.astype(float)
    xs = x.astype(float) if x is not None else x_axis(info, values)
    px, py = envelope(xs, values)
    axis.plot(px, py, linewidth=0.8)
    if len(values) > MAX_DRAWN_POINTS:
        axis.text(0.01, 0.01, f"{len(values):,} points, drawn as their min/max outline", transform=axis.transAxes, fontsize=7, color="0.4")
    y_label = name + (f" ({info['data_units']})" if info.get("data_units") else "")
    if np.iscomplexobj(y):
        y_label = f"|{y_label}| (magnitude of complex wave)"
    x_label = x_name or ("x scaling" + (f" ({info['x_units']})" if info.get("x_units") else ""))
    axis.set(xlabel=x_label, ylabel=y_label, title=name)
    axis.grid(alpha=0.25)
    return figure
