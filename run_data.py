"""DC-field runs with a run log: transport + TDO channels and multi-file overlays.

The data files are ordinary NHMFL experiment files (experiment_loader reads
them). What this module adds is specific to runs like MagLab September 2026,
where one file records several samples at once:

* lock-in voltages named per sample (LockinRG4_V, ...), plotted in µV;
* TDO frequency counters (FQ1, FQ2), plotted as recorded;
* the run log (tools/import_run_log.py) for sample, rotator steps, logged
  temperature, notes and legend angles.

Nothing is inferred beyond the records: channels are shown under their
source names, rotator steps are not converted to degrees, and a file whose
column layout lacks the chosen channel is reported rather than substituted.
"""
from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from quantum_oscillations import analyze_quantum_oscillations
import remote_data

# Instrument "no reading" markers. FQ*_avg in this run hold 4.53e21; real
# readings here are below 1e9. Frequencies of exactly zero mean no lock.
OVERFLOW_MAGNITUDE = 1e20
VOLTAGE_SCALE = 1e6  # V -> µV
MAX_OVERLAY_FILES = 24
SUFFIX = re.compile(r"_\d{3}$")


@lru_cache(maxsize=4)
def load_bundle(local_path: str, remote_bundle: str) -> dict:
    if remote_data.enabled():
        raw = remote_data._fetch(remote_bundle)
    else:
        raw = (Path(local_path).expanduser() / "platform_data" / "run_log.json").read_bytes()
    bundle = json.loads(raw)
    if bundle.get("schema_version") != 1:
        raise ValueError("Unsupported run-log format")
    return bundle


def base_name(column: str) -> str:
    return SUFFIX.sub("", str(column))


def channel_kind(name: str) -> str | None:
    """'voltage' for lock-in/aux voltages, 'tdo' for frequency counters."""
    if name.endswith("_V"):
        return "voltage"
    if name in {"FQ1", "FQ2"}:
        return "tdo"
    if name == "Hall_res":
        return "other"
    return None


def channel_label(name: str) -> str:
    kind = channel_kind(name)
    if kind == "voltage":
        return f"{name} (µV)"
    if kind == "tdo":
        return f"{name} (as recorded)"
    return name


X_AXES = {
    "Field": "Magnetic field (T)",
    "Steps": "Rotator position (steps)",
    "Timestamp": "Time (s)",
}


def columns_by_base(frame: pd.DataFrame) -> dict[str, str]:
    return {base_name(column): column for column in frame.columns}


def series(frame: pd.DataFrame, name: str) -> np.ndarray | None:
    """Channel values with instrument no-reading markers blanked, display units applied."""
    column = columns_by_base(frame).get(name)
    if column is None:
        return None
    values = frame[column].to_numpy(dtype=float).copy()
    values[np.abs(values) >= OVERFLOW_MAGNITUDE] = np.nan
    kind = channel_kind(name)
    if kind == "tdo":
        values[values == 0] = np.nan
    elif kind == "voltage":
        values = values * VOLTAGE_SCALE
    return values


def file_label(entry: dict | None, number: str, channel: str, label_by: str) -> str:
    """Legend text: file number plus the logged quantity chosen."""
    if entry is None:
        return number
    log = entry.get("log") or {}
    if label_by == "angle":
        angles = entry.get("legend_angles") or {}
        sample = next((s for s in angles if s in channel), None)
        if sample is not None:
            return f"{number} · {angles[sample]}°"
        if angles and len(set(angles.values())) == 1:
            return f"{number} · {next(iter(angles.values()))}°"
    if label_by in {"angle", "steps"}:
        low, high = log.get("steps_min"), log.get("steps_max")
        if low is not None and low == high:
            return f"{number} · {low:g} steps"
        if low is not None:
            return f"{number} · {low:g}–{high:g} steps"
    if label_by == "temperature" and log.get("temperature") is not None:
        return f"{number} · {log['temperature']:g} K (log)"
    return number


def overlay_figure(traces, *, x_name, channel, offset, title):
    """traces: list of (label, x, y). Offsets stack curves like the group's figures."""
    figure, axis = plt.subplots(figsize=(8, 6), constrained_layout=True)
    colors = plt.cm.plasma(np.linspace(0.0, 0.85, max(len(traces), 1)))
    # The first file is drawn on top, as in the group's stacked figures.
    for index, (label, x, y) in enumerate(traces):
        shown = y + (len(traces) - 1 - index) * offset
        axis.plot(x, shown, linewidth=0.9, color=colors[index], label=label)
    ylabel = channel_label(channel)
    if offset:
        ylabel += f", curves offset by {offset:g}"
    axis.set(xlabel=X_AXES.get(x_name, x_name), ylabel=ylabel, title=title)
    axis.grid(alpha=0.25)
    axis.legend(frameon=False, fontsize=8, ncol=1 if len(traces) <= 12 else 2)
    return figure


def fft_figure(results, *, channel, title, log_scale=True, max_frequency=None):
    figure, axis = plt.subplots(figsize=(8, 5), constrained_layout=True)
    colors = plt.cm.plasma(np.linspace(0.0, 0.85, max(len(results), 1)))
    limit = 0.0
    for index, (label, result) in enumerate(results):
        span = float(result.inverse_field[-1] - result.inverse_field[0])
        shown_limit = 50.0 / span
        if result.dominant_frequency_tesla is not None:
            shown_limit = max(shown_limit, 4.0 * result.dominant_frequency_tesla)
        limit = max(limit, shown_limit)
        axis.plot(result.frequencies_tesla, result.power, linewidth=0.9, color=colors[index], label=label)
    if max_frequency:
        limit = max_frequency
    axis.set_xlim(0, limit or None)
    if log_scale:
        axis.set_yscale("log")
        # Scale to the frequencies shown, not the whole zero-padded spectrum.
        visible = np.concatenate([r.power[(r.frequencies_tesla > 0) & (r.frequencies_tesla <= limit)]
                                  for _label, r in results])
        visible = visible[visible > 0]
        if visible.size:
            axis.set_ylim(max(visible.min(), visible.max() * 1e-8) / 2, visible.max() * 3)
    axis.set(xlabel="Oscillation frequency (T)", ylabel=f"FFT power of {channel} residual (arb.)", title=title)
    axis.grid(alpha=0.25)
    axis.legend(frameon=False, fontsize=8)
    return figure


def oscillation(frame, channel, min_field, max_field):
    field = series(frame, "Field")
    values = series(frame, channel)
    if field is None or values is None:
        return None
    data = pd.DataFrame({"Field": field, channel: values})
    return analyze_quantum_oscillations(data, "Field", channel, min_field=min_field, max_field=max_field)
