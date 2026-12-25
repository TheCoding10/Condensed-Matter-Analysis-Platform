"""FastAPI backend exposing the NHMFL analysis CLI as a REST API.

A thin HTTP front end over the existing CLI modules. It does not reimplement
any analysis logic -- every endpoint calls the same functions main.py wires
up for the command line.
"""

from __future__ import annotations

import base64
import math
import os
import secrets
import threading
from pathlib import Path
from typing import Optional

# On Vercel the project directory is read-only and every request may run on a
# fresh instance: write scratch files to /tmp, send plots inline, and use a
# lighter DPI so responses stay under the 4.5 MB limit.
ON_VERCEL = bool(os.environ.get("VERCEL"))
if ON_VERCEL:
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib")
    os.environ.setdefault("PLOT_DPI", "150")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import main as cli
import remote_data
import igor_data
import project_data
import run_data
import scan_data
import waveform_data
from dataset_analyzer import DatasetAnalyzer
from experiment_loader import Experiment
from search_engine import (
    SearchResult,
    find_by_magnetic_field_range,
    find_by_temperature_range,
    find_containing_oscillations,
    find_with_more_than_n_peaks,
    rank_by_signal_to_noise_ratio,
    top_n,
)
from visualization import detect_columns, make_line_plot, save_figure, standard_plot_specs


OUTPUT_DIR = Path("/tmp/output") if ON_VERCEL else Path("output")
INLINE_PLOTS = ON_VERCEL
cli.RESULTS_DIR = OUTPUT_DIR / "results"
cli.PLOTS_DIR = OUTPUT_DIR / "plots"
cli.AUTO_PLOTS_DIR = OUTPUT_DIR / "auto_plots"
cli.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
cli.PLOTS_DIR.mkdir(parents=True, exist_ok=True)
cli.AUTO_PLOTS_DIR.mkdir(parents=True, exist_ok=True)

# Folder holding the dataset folders when running locally.
DATA_ROOT = os.environ.get("NHMFL_DATA_ROOT", "~/Downloads")

# Short names researchers can type or click instead of a full filesystem path.
# `remote_prefix` is the folder inside the Hugging Face dataset used by the
# hosted deployment (see remote_data.py).
DATASET_ALIASES: dict[str, dict[str, str]] = {
    "nhmfl2020": {
        "label": "NHMFL March 2020",
        "path": f"{DATA_ROOT}/NHMFLMarch2020Data",
        "remote_prefix": "NHMFLMarch2020Data/data",
    },
    "tallahassee2022": {
        "label": "Tallahassee June 2022",
        "path": f"{DATA_ROOT}/Tallahassee2022June",
        "remote_prefix": "Tallahassee2022June",
    },
    "etnh4brooks": {
        "label": "ET-NH4Hg — Brooks",
        "path": f"{DATA_ROOT}/ET-NH4HgFromBrooks/platform_data",
        "remote_prefix": "ET-NH4HgFromBrooks/platform_data",
    },
    "pfltprojects": {
        "label": "PFLT Projects",
        "path": f"{DATA_ROOT}/PFLTProjects/platform_data",
        "remote_prefix": "PFLTProjects/platform_data",
        "kind": "project",
    },
    "anl2019": {
        "label": "ANL 2019",
        "path": f"{DATA_ROOT}/ANL2019",
        "remote_prefix": "ANL2019",
        "kind": "scan",
    },
    "pulsewaveforms": {
        "label": "Pulse Waveforms",
        "path": f"{DATA_ROOT}/Pulse_Waveforms",
        "remote_prefix": "Pulse_Waveforms",
        "kind": "waveform",
    },
    "maglab2026": {
        "label": "MagLab September 2026",
        "path": f"{DATA_ROOT}/Maglab_September2026",
        # Hosted: the Day folders' files sit flat under data/ (names are unique).
        "remote_prefix": "Maglab_September2026/data",
        "run_log_remote": "Maglab_September2026/platform_data/run_log.json",
        "kind": "run",
    },
    "betaga": {
        "label": "β-Ga Igor Analysis",
        "path": f"{DATA_ROOT}/BetaGaIgorAnalysis/platform_data",
        "remote_prefix": "BetaGaIgorAnalysis/platform_data",
        "kind": "igor",
    },
}

# When set (the hosted deployment), every API call and plot image must carry
# this password, as an X-App-Password header or a ?key= query parameter.
APP_PASSWORD = os.environ.get("APP_PASSWORD") or None
AUTH_EXEMPT_PATHS = {"/api/auth/check"}

app = FastAPI(title="NHMFL Condensed Matter Analysis API")


def _password_ok(request: Request) -> bool:
    if APP_PASSWORD is None:
        return True
    supplied = request.headers.get("x-app-password") or request.query_params.get("key") or ""
    return secrets.compare_digest(supplied.encode(), APP_PASSWORD.encode())


@app.middleware("http")
async def require_password(request: Request, call_next):
    protected = request.url.path.startswith(("/api/", "/output/"))
    if (
        protected
        and request.method != "OPTIONS"
        and request.url.path not in AUTH_EXEMPT_PATHS
        and not _password_ok(request)
    ):
        return JSONResponse(status_code=401, content={"detail": "Password required."})
    return await call_next(request)


# Added after the password check so it wraps it: 401s still get CORS headers.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/output", StaticFiles(directory=str(OUTPUT_DIR)), name="output")

# Loaded datasets, keyed by the name or path the user loaded. The frontend
# repeats that key in an X-Dataset header on every request, because on Vercel
# consecutive requests may land on different instances; an instance that
# hasn't seen the dataset yet loads it on demand.
_datasets: dict[str, cli.DatasetLoadResult] = {}
_single_files: dict[tuple[str, str], Experiment] = {}
_load_lock = threading.Lock()
_state: dict[str, object] = {"current": None, "last_search_results": None}


class LoadDatasetRequest(BaseModel):
    path: Optional[str] = None


class SearchRequest(BaseModel):
    field_min: Optional[float] = None
    field_max: Optional[float] = None
    temperature_min: Optional[float] = None
    temperature_max: Optional[float] = None
    oscillations: bool = False
    peaks_min: Optional[int] = None
    snr: bool = False
    top: int = 10


def _dataset_key(request: Request) -> str:
    key = request.headers.get("x-dataset") or _state["current"]
    if not key:
        raise HTTPException(status_code=400, detail="No dataset loaded.")
    return str(key)


def _remote_prefix(key: str) -> str:
    alias = DATASET_ALIASES.get(key.strip().lower())
    if alias is None:
        names = ", ".join(DATASET_ALIASES)
        raise HTTPException(status_code=400, detail=f"Unknown dataset '{key}'. Choose one of: {names}.")
    return alias["remote_prefix"]


def _load_dataset(key: str) -> cli.DatasetLoadResult:
    if DATASET_ALIASES.get(key, {}).get("kind") in {"project", "scan", "waveform", "igor"}:
        raise HTTPException(status_code=400, detail="Use this dataset's dedicated data view.")
    with _load_lock:
        if key not in _datasets:
            try:
                if remote_data.enabled():
                    _datasets[key] = remote_data.load_dataset(_remote_prefix(key))
                else:
                    _datasets[key] = cli.load_dataset(_resolve_requested_path(key))
            except (FileNotFoundError, ValueError) as error:
                raise HTTPException(status_code=400, detail=str(error))
        return _datasets[key]


def _get_experiments(request: Request) -> list[Experiment]:
    return _load_dataset(_dataset_key(request)).experiments


def _find_experiment(request: Request, filename: str) -> Experiment:
    key = _dataset_key(request)
    if key not in _datasets and remote_data.enabled():
        # Analyzing one file shouldn't wait for the whole dataset to download.
        cache_key = (key, filename)
        if cache_key not in _single_files:
            try:
                _single_files[cache_key] = remote_data.load_file(_remote_prefix(key), filename)
            except FileNotFoundError:
                raise HTTPException(status_code=404, detail=f"Experiment not found: {filename}")
            except ValueError as error:
                raise HTTPException(status_code=400, detail=f"Could not read {filename}: {error}")
        return _single_files[cache_key]

    for experiment in _get_experiments(request):
        if Path(experiment.filename).name == filename:
            return experiment
    raise HTTPException(status_code=404, detail=f"Experiment not found: {filename}")


def _detect_columns(experiment: Experiment):
    try:
        return detect_columns(experiment)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


def _plot_url(path: Path) -> str:
    if INLINE_PLOTS:
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        path.unlink(missing_ok=True)
        return f"data:image/png;base64,{encoded}"
    return f"/output/{path.relative_to(OUTPUT_DIR).as_posix()}"


def _format_range(minimum: float | None, maximum: float | None) -> list[float] | None:
    if minimum is None or maximum is None:
        return None
    return [round(minimum, 6), round(maximum, 6)]


def _result_to_dict(result: SearchResult) -> dict:
    stats = result.signal_statistics
    return {
        "filename": Path(result.filename).name,
        "score": round(result.matching_score, 4),
        "reason": result.reason,
        "signal": stats.signal_column or "",
        "temperature_range": _format_range(stats.min_temperature, stats.max_temperature),
        "field_range": _format_range(stats.min_magnetic_field, stats.max_magnetic_field),
        "signal_to_noise_ratio": stats.signal_to_noise_ratio,
        "peak_count": stats.peak_count,
    }


def _records(frame: pd.DataFrame) -> list[dict]:
    sanitized = frame.astype(object).where(pd.notnull(frame), None)
    return sanitized.to_dict(orient="records")


@app.get("/api/auth/check")
def auth_check(request: Request):
    return {"required": APP_PASSWORD is not None, "ok": _password_ok(request)}


@app.get("/api/dataset/default-path")
def default_path():
    return {"path": str(cli.DEFAULT_DATASET_PATH)}


@app.get("/api/dataset/aliases")
def dataset_aliases():
    return {
        "aliases": [
            {"name": name, "label": info["label"], "path": info["path"]}
            for name, info in DATASET_ALIASES.items()
        ]
    }


def _resolve_requested_path(raw_path: str) -> Path:
    alias = DATASET_ALIASES.get(raw_path.strip().lower())
    resolved = alias["path"] if alias else raw_path
    return Path(resolved).expanduser()


@app.post("/api/dataset/load")
def load_dataset(request: LoadDatasetRequest):
    project_key = (request.path or "").strip().lower()
    if DATASET_ALIASES.get(project_key, {}).get("kind") == "waveform":
        waveform_data.manifest.cache_clear()
        waveform_data.text_table.cache_clear()
        alias = DATASET_ALIASES[project_key]
        catalog = waveform_data.manifest(alias["path"], alias["remote_prefix"])
        _state["current"] = project_key
        _state["last_search_results"] = None
        return {"dataset": project_key, "kind": "waveform", "count": len(catalog["files"]),
                "skipped": 0, "filenames": [entry["path"] for entry in catalog["files"]]}
    if DATASET_ALIASES.get(project_key, {}).get("kind") == "scan":
        scan_data.load_manifest.cache_clear()
        scan_data.load_scan.cache_clear()
        alias = DATASET_ALIASES[project_key]
        manifest = scan_data.load_manifest(alias["path"], alias["remote_prefix"])
        _state["current"] = project_key
        _state["last_search_results"] = None
        return {"dataset": project_key, "kind": "scan", "count": len(manifest["scans"]),
                "skipped": 0, "filenames": [entry["id"] for entry in manifest["scans"]]}
    if DATASET_ALIASES.get(project_key, {}).get("kind") == "igor":
        igor_data.manifest.cache_clear()
        bundle = _igor_manifest(project_key)
        _state["current"] = project_key
        _state["last_search_results"] = None
        return {"dataset": project_key, "kind": "igor", "count": len(bundle["igor"]),
                "skipped": 0, "filenames": [entry["source"] for entry in bundle["igor"]]}
    if DATASET_ALIASES.get(project_key, {}).get("kind") == "project":
        project_data.load_bundle.cache_clear()
        bundle = _project_bundle(project_key)
        _state["current"] = project_key
        _state["last_search_results"] = None
        return {"dataset": project_key, "kind": "project", "count": len(bundle["workbooks"]),
                "skipped": 0, "filenames": [w["source"] for w in bundle["workbooks"]]}
    if remote_data.enabled():
        # Listing is enough here; files download when they're first used.
        key = (request.path or "nhmfl2020").strip().lower()
        filenames = [Path(path).name for path in remote_data.list_files(_remote_prefix(key))]
        _state["current"] = key
        return {"dataset": key, "count": len(filenames), "skipped": 0, "filenames": filenames,
                **({"kind": "run"} if DATASET_ALIASES.get(key, {}).get("kind") == "run" else {})}

    key = request.path or str(cli.resolve_dataset_path(None))
    _datasets.pop(key, None)  # an explicit load always re-reads the files
    load_result = _load_dataset(key)
    _state["current"] = key
    _state["last_search_results"] = None
    return {
        "dataset": key,
        "count": len(load_result.experiments),
        "skipped": load_result.skipped_count,
        "filenames": [Path(e.filename).name for e in load_result.experiments],
        **({"kind": "run"} if DATASET_ALIASES.get(key.strip().lower(), {}).get("kind") == "run" else {}),
    }


def _project_bundle(key: str):
    alias = DATASET_ALIASES.get(key)
    if alias is None or alias.get("kind") != "project":
        raise HTTPException(status_code=400, detail="Load a project dataset first.")
    try:
        return project_data.load_bundle(alias["path"], alias["remote_prefix"])
    except (FileNotFoundError, ValueError) as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/api/project")
def project_workbooks(request: Request):
    return _project_bundle(_dataset_key(request))


@app.get("/api/project/plots/{workbook_id}/{chart_id}")
def project_plot(workbook_id: str, chart_id: str, request: Request):
    bundle = _project_bundle(_dataset_key(request))
    for workbook in bundle["workbooks"]:
        if workbook["id"] != workbook_id:
            continue
        for chart in workbook["charts"]:
            if chart["id"] == chart_id:
                figure, _axis = project_data.make_chart(chart)
                try:
                    path = cli.PLOTS_DIR / f"project_{workbook_id}_{chart_id}_{secrets.token_hex(4)}.png"
                    save_figure(figure, path)
                finally:
                    plt.close(figure)
                return {"title": chart["title"], "url": _plot_url(path)}
    raise HTTPException(status_code=404, detail="Project chart not found.")


@app.get("/api/experiments")
def list_experiments(request: Request):
    key = _dataset_key(request)
    if remote_data.enabled() and key not in _datasets:
        return {"filenames": [Path(p).name for p in remote_data.list_files(_remote_prefix(key))]}
    return {"filenames": [Path(e.filename).name for e in _get_experiments(request)]}


def _scan_alias(request: Request):
    alias = DATASET_ALIASES.get(_dataset_key(request))
    if alias is None or alias.get("kind") != "scan":
        raise HTTPException(status_code=400, detail="Load a scan dataset first.")
    return alias


def _scan_source(request: Request, scan_id: str):
    alias = _scan_alias(request)
    try:
        entry = scan_data.entry_for(alias["path"], alias["remote_prefix"], scan_id)
        frame, metadata = scan_data.load_scan(alias["path"], alias["remote_prefix"], scan_id)
        return entry, frame, metadata
    except KeyError:
        raise HTTPException(status_code=404, detail="Scan not found.")
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/api/scans")
def scan_manifest(request: Request):
    alias = _scan_alias(request)
    return scan_data.load_manifest(alias["path"], alias["remote_prefix"])


@app.get("/api/scans/{scan_id}")
def scan_detail(scan_id: str, request: Request, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200)):
    entry, frame, metadata = _scan_source(request, scan_id)
    return {"scan": entry, "offset": offset, "rows": _records(frame.iloc[offset:offset+limit]),
            "metadata": metadata, "statistics": [{"column": column, "minimum": float(frame[column].min()) if len(frame) else None,
            "maximum": float(frame[column].max()) if len(frame) else None,
            "distinct_values": int(frame[column].nunique())} for column in frame]}


@app.get("/api/scans/{scan_id}/plot")
def scan_plot(scan_id: str, request: Request, x: str, y: str, color: str | None = None, mode: str = "line"):
    entry, frame, _metadata = _scan_source(request, scan_id)
    try:
        figure, axis = scan_data.make_plot(frame, x, y, color, mode)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    axis.set_title(f"{entry['run']}/{entry['filename']}: {y} vs {x}")
    try:
        path = cli.PLOTS_DIR / f"scan_{scan_id}_{secrets.token_hex(4)}.png"
        save_figure(figure, path)
    finally:
        plt.close(figure)
    return {"title": f"{y} vs {x}", "url": _plot_url(path)}


@app.get("/api/scans/{scan_id}/export")
def export_scan(scan_id: str, request: Request, metadata: bool = False):
    alias = _scan_alias(request)
    try:
        entry = scan_data.entry_for(alias["path"], alias["remote_prefix"], scan_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Scan not found.")
    relative = entry["metadata_path"] if metadata else entry["data_path"]
    content = scan_data._fetch(alias["path"], alias["remote_prefix"], relative).decode("utf-8-sig")
    return {"filename": f"ANL2019_{scan_id}{'_metadata' if metadata else ''}.txt", "path": relative,
            "content": content, "content_type": "text/plain;charset=utf-8"}


def _waveform_alias(request: Request):
    alias = DATASET_ALIASES.get(_dataset_key(request))
    if alias is None or alias.get("kind") != "waveform":
        raise HTTPException(status_code=400, detail="Load a waveform dataset first.")
    return alias


def _waveform_entry(request: Request, entry_id: str):
    alias = _waveform_alias(request)
    try:
        return alias, waveform_data.entry_for(alias["path"], alias["remote_prefix"], entry_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Recording not found.")


@app.get("/api/waveforms")
def waveform_manifest(request: Request):
    alias = _waveform_alias(request)
    return waveform_data.manifest(alias["path"], alias["remote_prefix"])


@app.get("/api/waveforms/{entry_id}")
def waveform_detail(entry_id: str, request: Request, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=200)):
    alias, entry = _waveform_entry(request, entry_id)
    try:
        rows = waveform_data.table_page(alias["path"], alias["remote_prefix"], entry, offset, limit)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    return {"entry": entry, "offset": offset, "rows": rows}


@app.get("/api/waveforms/{entry_id}/plot")
def waveform_plot(entry_id: str, request: Request, x: str, y: str, start: int = Query(0, ge=0), stop: int | None = Query(None, ge=1)):
    alias, entry = _waveform_entry(request, entry_id)
    try:
        figure, info = waveform_data.plot_data(alias["path"], alias["remote_prefix"], entry, x, y, start, stop)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    try:
        path = cli.PLOTS_DIR / f"waveform_{entry_id}_{secrets.token_hex(4)}.png"
        save_figure(figure, path)
    finally:
        plt.close(figure)
    return {"title": entry["path"], "url": _plot_url(path), **info}


@app.get("/api/waveforms/{entry_id}/source-chunk")
def waveform_source_chunk(entry_id: str, request: Request, offset: int = Query(0, ge=0), length: int = Query(1048576, ge=1, le=1048576)):
    alias, entry = _waveform_entry(request, entry_id)
    if offset > entry["bytes"]:
        raise HTTPException(status_code=416, detail="Offset is beyond the source file.")
    end = min(offset + length, entry["bytes"])
    raw = waveform_data.fetch(alias["path"], alias["remote_prefix"], entry["path"], offset, end) if end > offset else b""
    if len(raw) != end-offset:
        raise HTTPException(status_code=502, detail="Incomplete source byte range.")
    return {"data": base64.b64encode(raw).decode("ascii"), "offset": offset, "next_offset": end,
            "total_bytes": entry["bytes"], "sha256": entry["sha256"]}


def _igor_alias(key: str) -> dict:
    alias = DATASET_ALIASES.get(key.strip().lower())
    if alias is None or alias.get("kind") != "igor":
        raise HTTPException(status_code=400, detail="Load an Igor analysis dataset first.")
    return alias


def _igor_manifest(key: str) -> dict:
    alias = _igor_alias(key)
    try:
        return igor_data.manifest(alias["path"], alias["remote_prefix"])
    except (FileNotFoundError, ValueError) as error:
        raise HTTPException(status_code=400, detail=f"Igor bundle unavailable: {error}")


def _igor_context(request: Request):
    key = _dataset_key(request)
    alias = _igor_alias(key)
    return alias["path"], alias["remote_prefix"], _igor_manifest(key)


def _igor_file(request: Request, pxp_id: str):
    root, prefix, bundle = _igor_context(request)
    if pxp_id not in {entry["id"] for entry in bundle["igor"]}:
        raise HTTPException(status_code=404, detail="Igor file not found.")
    return root, prefix, igor_data.igor_info(root, prefix, pxp_id)


def _save_plot(figure, stem: str) -> str:
    try:
        path = cli.PLOTS_DIR / f"{stem}_{secrets.token_hex(5)}.png"
        save_figure(figure, path)
    finally:
        plt.close(figure)
    return _plot_url(path)


@app.get("/api/igor")
def igor_manifest(request: Request):
    return _igor_context(request)[2]


@app.get("/api/igor/tc/plot")
def igor_tc_plot(request: Request, files: str, y: str = "Freq 1", x: str = "Temp_K"):
    root, prefix, bundle = _igor_context(request)
    if x not in igor_data.TC_CHANNELS or y not in igor_data.TC_CHANNELS:
        raise HTTPException(status_code=400, detail="Unknown Tc channel.")
    entries = {entry["id"]: entry for entry in bundle["tc"]}
    ids = [i for i in files.split(",") if i]
    if not ids or len(ids) > igor_data.MAX_TC_FILES:
        raise HTTPException(status_code=400, detail=f"Choose 1–{igor_data.MAX_TC_FILES} files.")
    traces = []
    for tc_id in ids:
        entry = entries.get(tc_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="Tc file not found.")
        sample = (entry.get("channels") or {}).get(y, {}).get("sample")
        label = f"{entry['date_folder'] or ''} {entry['name']}" + (
            f" · {y} = sample {sample}" if sample else f" ({entry['sample_hint']})" if entry.get("sample_hint") else "")
        traces.append((label.strip(), igor_data.tc_table(root, prefix, tc_id)))
    figure = igor_data.tc_figure(traces, x_name=x, y_name=y, title=f"{y} vs {x}")
    return {"url": _save_plot(figure, "igor_tc")}


@app.get("/api/igor/tc/{tc_id}")
def igor_tc_rows(tc_id: str, request: Request, offset: int = Query(0, ge=0)):
    root, prefix, bundle = _igor_context(request)
    if tc_id not in {entry["id"] for entry in bundle["tc"]}:
        raise HTTPException(status_code=404, detail="Tc file not found.")
    table = igor_data.tc_table(root, prefix, tc_id)
    return {"columns": igor_data.TC_COLUMNS, "offset": offset, "total": len(table),
            "rows": table[offset:offset + igor_data.PAGE_ROWS].tolist()}


@app.get("/api/igor/files/{pxp_id}")
def igor_file(pxp_id: str, request: Request):
    return _igor_file(request, pxp_id)[2]


@app.get("/api/igor/files/{pxp_id}/graphs/{graph_id}/plot")
def igor_graph_plot(pxp_id: str, graph_id: str, request: Request):
    root, prefix, info = _igor_file(request, pxp_id)
    graph = next((g for g in info["graphs"] if g["id"] == graph_id), None)
    if graph is None:
        raise HTTPException(status_code=404, detail="Graph not found.")
    figure, drawn, skipped = igor_data.graph_figure(
        graph, lambda index: igor_data.wave_values(root, prefix, pxp_id, index), info["waves"])
    if not drawn:
        plt.close(figure)
        raise HTTPException(status_code=400, detail="No trace in this graph can be drawn: " + "; ".join(skipped or graph["unsupported"]))
    return {"url": _save_plot(figure, "igor_graph"), "skipped": skipped}


def _stored_wave(info: dict, index: int) -> dict:
    if not 0 <= index < len(info["waves"]) or not info["waves"][index].get("stored"):
        raise HTTPException(status_code=404, detail="Numeric wave not found.")
    return info["waves"][index]


@app.get("/api/igor/files/{pxp_id}/waves/{index}/plot")
def igor_wave_plot(pxp_id: str, index: int, request: Request, x: Optional[int] = None):
    root, prefix, info = _igor_file(request, pxp_id)
    wave = _stored_wave(info, index)
    y = igor_data.wave_values(root, prefix, pxp_id, index)
    if y.ndim != 1:
        raise HTTPException(status_code=400, detail=f"{wave['name']} is a {y.ndim}-D wave (image or matrix); only its values table is shown.")
    x_values, x_name = None, None
    if x is not None:
        x_wave = _stored_wave(info, x)
        x_values = igor_data.wave_values(root, prefix, pxp_id, x)
        if x_values.shape != y.shape or np.iscomplexobj(x_values):
            raise HTTPException(status_code=400, detail="The x wave must be real and the same length.")
        x_name = x_wave["name"]
    figure = igor_data.wave_figure(wave["name"], wave, y, x_values, x_name)
    return {"url": _save_plot(figure, "igor_wave")}


@app.get("/api/igor/files/{pxp_id}/waves/{index}/values")
def igor_wave_values(pxp_id: str, index: int, request: Request, offset: int = Query(0, ge=0)):
    root, prefix, info = _igor_file(request, pxp_id)
    wave = _stored_wave(info, index)
    values = igor_data.wave_values(root, prefix, pxp_id, index)
    flat = values.reshape(len(values), -1) if values.ndim > 1 else values.reshape(-1, 1)
    page = flat[offset:offset + igor_data.PAGE_ROWS]
    if np.iscomplexobj(page):
        rows = [[f"{v.real:.10g}{v.imag:+.10g}i" for v in row] for row in page]
    else:
        rows = [[None if not np.isfinite(v) else float(v) for v in row.astype(float)] for row in page]
    xs = igor_data.x_axis(wave, values)[offset:offset + igor_data.PAGE_ROWS].tolist() if values.ndim == 1 else None
    return {"offset": offset, "total": len(values), "rows": rows, "x": xs, "shape": list(values.shape)}


@app.get("/api/igor/files/{pxp_id}/text/{kind}")
def igor_text(pxp_id: str, kind: str, request: Request):
    root, prefix, _info = _igor_file(request, pxp_id)
    names = {"history": "history.txt", "procedures": "procedures.txt", "recreation": "recreation.txt"}
    if kind not in names:
        raise HTTPException(status_code=404, detail="Unknown text section.")
    raw = igor_data._read(root, prefix, f"igor/{pxp_id}/{names[kind]}").decode("utf-8")
    return {"text": raw.replace("\r\n", "\n").replace("\r", "\n")}


@app.get("/api/igor/figures/{figure_id}")
def igor_figure(figure_id: str, request: Request):
    root, prefix, bundle = _igor_context(request)
    entry = next((f for f in bundle["figures"] if f["id"] == figure_id), None)
    if entry is None or not entry.get("preview"):
        raise HTTPException(status_code=404, detail="Figure preview not found.")
    raw = igor_data._read(root, prefix, f"figures/{figure_id}.png")
    return {"url": "data:image/png;base64," + base64.b64encode(raw).decode("ascii"), "name": entry["name"]}


def _run_bundle(request: Request) -> tuple[str, dict]:
    key = _dataset_key(request).strip().lower()
    alias = DATASET_ALIASES.get(key)
    if alias is None or alias.get("kind") != "run":
        raise HTTPException(status_code=400, detail="Load a dataset with a run log first.")
    try:
        return key, run_data.load_bundle(alias["path"], alias["run_log_remote"])
    except (FileNotFoundError, ValueError) as error:
        raise HTTPException(status_code=400, detail=f"Run log unavailable: {error}")


@app.get("/api/run")
def run_log(request: Request):
    return _run_bundle(request)[1]


@app.get("/api/run/overlay")
def run_overlay(
    request: Request,
    files: str,
    channel: str,
    x: str = "Field",
    offset: float = 0.0,
    label_by: str = "file",
    fft: bool = False,
    min_field: Optional[float] = Query(None, ge=0),
    max_field: Optional[float] = Query(None, gt=0),
    max_frequency: Optional[float] = Query(None, gt=0),
):
    _key, bundle = _run_bundle(request)
    if x not in run_data.X_AXES:
        raise HTTPException(status_code=400, detail=f"x must be one of {', '.join(run_data.X_AXES)}.")
    if run_data.channel_kind(channel) is None:
        raise HTTPException(status_code=400, detail=f"Unsupported channel '{channel}'.")
    if fft and x != "Field":
        raise HTTPException(status_code=400, detail="FFTs need magnetic field on the x-axis.")
    entries = {entry["number"]: entry for entry in bundle["files"]}
    numbers = [n.strip() for n in files.split(",") if n.strip()]
    if not numbers or len(numbers) > run_data.MAX_OVERLAY_FILES:
        raise HTTPException(status_code=400, detail=f"Choose 1–{run_data.MAX_OVERLAY_FILES} files.")
    traces, oscillations, skipped, peaks = [], [], [], []
    for number in numbers:
        entry = entries.get(number)
        if entry is None:
            raise HTTPException(status_code=404, detail=f"File {number} is not in the run log.")
        if entry.get("empty"):
            skipped.append({"file": number, "reason": "File is empty."})
            continue
        frame = _find_experiment(request, entry["filename"]).dataframe
        label = run_data.file_label(entry, number, channel, label_by)
        x_values, y_values = run_data.series(frame, x), run_data.series(frame, channel)
        if x_values is None or y_values is None:
            missing = channel if y_values is None else x
            skipped.append({"file": number, "reason": f"No {missing} column in this file's layout."})
            continue
        if not np.isfinite(y_values).any():
            skipped.append({"file": number, "reason": f"{channel} has no valid readings (all zero or overflow)."})
            continue
        if fft:
            result = run_data.oscillation(frame, channel, min_field, max_field)
            if result is None:
                skipped.append({"file": number, "reason": "Too few points in the field window for an FFT."})
                continue
            oscillations.append((label, result))
            peaks.append({
                "file": number, "label": label,
                "dominant_frequency_tesla": result.dominant_frequency_tesla,
                "detected": result.detected,
                "field_window": list(result.field_window),
                # Peaks closer than this (1 / span of 1/B) cannot be told apart.
                "resolution_tesla": 1.0 / (1.0 / result.field_window[0] - 1.0 / result.field_window[1]),
                "sweep_direction": result.sweep_direction,
            })
        else:
            traces.append((label, x_values, y_values))
    if not traces and not oscillations:
        raise HTTPException(status_code=400, detail="None of the chosen files can be plotted: "
                            + "; ".join(f"{s['file']}: {s['reason']}" for s in skipped))
    title = f"{channel}: " + (f"FFT of {len(oscillations)} field sweeps" if fft else f"{len(traces)} file(s)")
    figure = (run_data.fft_figure(oscillations, channel=channel, title=title, max_frequency=max_frequency) if fft
              else run_data.overlay_figure(traces, x_name=x, channel=channel, offset=offset, title=title))
    try:
        path = cli.PLOTS_DIR / f"run_overlay_{secrets.token_hex(6)}.png"
        save_figure(figure, path)
    finally:
        plt.close(figure)
    return {"url": _plot_url(path), "skipped": skipped, "peaks": peaks}


@app.get("/api/run/tables/{index}/plot")
def run_table_plot(index: int, request: Request):
    _key, bundle = _run_bundle(request)
    if not 0 <= index < len(bundle["tables"]):
        raise HTTPException(status_code=404, detail="Table not found.")
    table = bundle["tables"][index]
    if len(table["columns"]) != 2:
        raise HTTPException(status_code=400, detail="Only two-column tables are plotted.")
    x_name, y_name = table["columns"]
    x_values = np.array([np.nan if r[0] is None else r[0] for r in table["rows"]], dtype=float)
    y_values = np.array([np.nan if r[1] is None else r[1] for r in table["rows"]], dtype=float)
    figure, axis = plt.subplots(figsize=(7, 4.5), constrained_layout=True)
    axis.plot(x_values, y_values, marker="o", markersize=3, linewidth=0.8)
    axis.set(xlabel=f"{x_name} (unit not given)", ylabel=f"{y_name} (unit not given)", title=table["source"])
    axis.grid(alpha=0.25)
    try:
        path = cli.PLOTS_DIR / f"run_table_{index}_{secrets.token_hex(4)}.png"
        save_figure(figure, path)
    finally:
        plt.close(figure)
    return {"title": table["source"], "url": _plot_url(path)}


@app.get("/api/experiments/{filename}/guide")
def experiment_guide(filename: str, request: Request):
    experiment = _find_experiment(request, filename)
    columns = _detect_columns(experiment)
    analyzer = DatasetAnalyzer(experiment.dataframe, name=Path(experiment.filename).stem)
    analysis = analyzer.analyze()
    preview = experiment.dataframe.head(20)
    return {
        "metadata": experiment.metadata,
        "standard_plot_columns": {
            "magnetic_field": columns.magnetic_field,
            "timestamp": columns.timestamp,
            "temperature": columns.temperature,
            "angle": columns.angle,
            "counter": columns.counter,
            "primary_measurement": columns.primary_measurement,
        },
        "auto_analyze_structure": {
            "independent_variable": analysis.independent_variable,
            "category": analysis.independent_variable_category,
            "constant_parameters": [p.column for p in analysis.constant_parameters],
            "measurements": list(analysis.measurements),
            "secondary_sweeps": list(analysis.secondary_sweeps),
        },
        "preview_columns": [str(c) for c in preview.columns],
        "preview_rows": _records(preview),
    }


@app.get("/api/experiments/{filename}/standard-plots")
def standard_plots(filename: str, request: Request):
    experiment = _find_experiment(request, filename)
    _detect_columns(experiment)
    specs = standard_plot_specs(experiment)

    stem = Path(experiment.filename).stem
    plots = []
    for spec in specs:
        x_column, y_column, title = spec.x_column, spec.y_column, spec.title
        if x_column is None or y_column is None:
            plots.append({"title": title, "url": None})
            continue
        figure, _axis = make_line_plot(experiment, x_column=x_column, y_column=y_column, title=title)
        suffix = spec.filename_suffix
        path = cli.PLOTS_DIR / f"{stem}_{suffix}.png"
        save_figure(figure, path)
        plt.close(figure)
        plots.append({"title": title, "url": _plot_url(path)})

    return {"plots": plots}


@app.get("/api/experiments/{filename}/auto-analyze")
def auto_analyze(filename: str, request: Request):
    experiment = _find_experiment(request, filename)
    name = Path(experiment.filename).stem
    analyzer = DatasetAnalyzer(experiment.dataframe, name=name)
    analysis = analyzer.analyze()
    plots = analyzer.generate_plots(output_dir=cli.AUTO_PLOTS_DIR)
    oscillations = analyzer.analyze_oscillations()

    return {
        "x_label": analysis.independent_variable_category or analysis.independent_variable,
        "constant_parameters": [
            {
                "parameter": parameter.column,
                "average": parameter.average,
                "min": parameter.minimum,
                "max": parameter.maximum,
                "unit": parameter.unit or "",
            }
            for parameter in analysis.constant_parameters
        ],
        "measurements": list(analysis.measurements),
        "secondary_sweeps": list(analysis.secondary_sweeps),
        "oscillations": [
            {
                "signal": result.signal_column,
                "detected": result.detected,
                "dominant_frequency_tesla": result.dominant_frequency_tesla,
                # inf (a perfectly isolated peak) is not valid JSON.
                "peak_sharpness": result.peak_sharpness if math.isfinite(result.peak_sharpness) else None,
                "peak_concentration": result.peak_concentration,
                "field_window": list(result.field_window),
                "sweep_direction": result.sweep_direction,
            }
            for result in oscillations
        ],
        "plots": [
            {
                "measurement": plot.measurement,
                "independent_variable": plot.independent_variable,
                "kind": plot.kind,
                "url": _plot_url(plot.path),
            }
            for plot in plots
        ],
    }


@app.get("/api/summary")
def summary(request: Request):
    load_result = _load_dataset(_dataset_key(request))
    experiments = load_result.experiments
    report = cli.generate_summary_report(experiments, skipped_count=load_result.skipped_count)
    return {
        "total_experiments": report["total_experiments"],
        "skipped_files": report["skipped_files"],
        "temperature": report["temperature"],
        "magnetic_field": report["magnetic_field"],
        "detected_oscillation_count": report["detected_oscillation_count"],
        "highest_snr": [_result_to_dict(result) for result in report["highest_snr"]],
        "largest_peak_counts": [
            {"filename": Path(name).name, "peak_count": count}
            for name, count in report["largest_peak_counts"]
        ],
    }


def _export_response(path: Path) -> dict:
    # The file lives on the server; send its contents so the browser can
    # save it (on Vercel the server copy disappears with the instance).
    return {"path": str(path), "filename": path.name, "content": path.read_text(encoding="utf-8")}


@app.post("/api/summary/export")
def export_summary(request: Request):
    load_result = _load_dataset(_dataset_key(request))
    report = cli.generate_summary_report(load_result.experiments, skipped_count=load_result.skipped_count)
    return _export_response(cli.export_summary_report(report))


@app.post("/api/search")
def search(request: SearchRequest, http_request: Request):
    results = _run_search(request, _get_experiments(http_request))
    _state["last_search_results"] = results
    return {"results": [_result_to_dict(result) for result in results]}


def _run_search(request: SearchRequest, experiments: list[Experiment]) -> list[SearchResult]:
    result_sets = []

    if request.field_min is not None and request.field_max is not None:
        result_sets.append(
            find_by_magnetic_field_range(experiments, request.field_min, request.field_max)
        )
    if request.temperature_min is not None and request.temperature_max is not None:
        result_sets.append(
            find_by_temperature_range(
                experiments, request.temperature_min, request.temperature_max
            )
        )
    if request.oscillations:
        result_sets.append(find_containing_oscillations(experiments))
    if request.peaks_min is not None:
        result_sets.append(find_with_more_than_n_peaks(experiments, request.peaks_min))
    if request.snr:
        result_sets.append(rank_by_signal_to_noise_ratio(experiments))

    if not result_sets:
        return []
    return top_n(cli.merge_result_sets(result_sets), request.top)


@app.post("/api/search/export")
def export_search(http_request: Request, request: Optional[SearchRequest] = None):
    # The frontend re-sends the search, since the instance that ran it may
    # be gone; without a body, fall back to this instance's last search.
    if request is not None:
        results = _run_search(request, _get_experiments(http_request))
    else:
        results = _state.get("last_search_results")
    if not results:
        raise HTTPException(status_code=400, detail="No search results to export. Run a search first.")
    return _export_response(cli.export_search_results(results))
