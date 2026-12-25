"""Build the platform bundle for an Igor analysis folder, without editing it.

Three sections, each kept to what the sources record:

* Tc sweeps: ambient-logger text files (AhadAmbient*), including those
  inside nested zips. Originals are copied byte-for-byte; the manifest notes
  sample names only where a file name or an Igor LoadWave names them.
* Igor files: every .pxp is read with igor2. Each numeric wave is saved as
  its own .npy (exact dtype and values, plus Igor x-scaling and units);
  graph windows are parsed from the recreation macros (traces, x waves,
  offsets, colours, axis labels/ranges/log, prescale); history and
  procedure text are kept for provenance.
* Figures: PDF/PNG results; a PNG preview is rendered for PDFs (macOS sips).

Excluded and listed as such: conference/admin material (APS folder),
editor lock files, video and slide decks.

Needs igor2 and numpy (run it in an isolated environment):

    python tools/import_igor_bundle.py ~/Downloads/BetaGaIgorAnalysis/IgorAnalysis \\
        ~/Downloads/BetaGaIgorAnalysis/platform_data
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

import numpy as np

TC_HEADER = ["Points", "Time_unix", "Time_min", "Therm_R", "Temp_K", "Freq 1", "Freq 2", "Volt 1", "Volt 2"]
EXCLUDED_DIRS = {"APS"}
EXCLUDED_SUFFIXES = {".mov", ".pptx", ".docx"}
FIGURE_SUFFIXES = {".pdf", ".png"}


def finite(value):
    """JSON has no inf/NaN: store them as null."""
    if isinstance(value, float):
        return value if np.isfinite(value) else None
    if isinstance(value, dict):
        return {k: finite(v) for k, v in value.items()}
    if isinstance(value, list):
        return [finite(v) for v in value]
    return value


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def slug(text: str) -> str:
    """Readable, unique id: the last 60 characters of the path plus a hash of the whole path."""
    readable = re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-").lower()[-60:].strip("-")
    return f"{readable}-{hashlib.sha1(text.encode('utf-8')).hexdigest()[:8]}"


def member_name(info) -> str:
    """Zip names without the UTF-8 flag are decoded as cp437; recover UTF-8 names."""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def iter_sources(root: Path):
    """(relative path, bytes) for every file; plain files first, then nested zip members."""
    paths = [p for p in sorted(root.rglob("*")) if p.is_file() and not p.name.startswith(".")]
    for path in paths:
        if path.suffix.lower() != ".zip":
            yield path.relative_to(root).as_posix(), path.read_bytes()
    for path in paths:
        if path.suffix.lower() != ".zip":
            continue
        relative = path.relative_to(root).as_posix()
        with ZipFile(path) as archive:
            for info in archive.infolist():
                name = member_name(info)
                parts = PurePosixPath(name).parts
                if info.is_dir() or "__MACOSX" in parts or parts[-1].startswith("._") or ".." in parts:
                    continue
                yield f"{relative}!/{name}", archive.read(info)


# ---------------------------------------------------------------- Tc sweeps

def sweep_direction(temperature: np.ndarray, step: float = 0.5) -> str:
    """Describe the path, e.g. 'cooled, then warmed': moves under `step` K are ignored."""
    if len(temperature) < 2:
        return "single reading"
    legs, anchor = [], float(temperature[0])
    for value in temperature[1:]:
        if abs(value - anchor) >= step:
            leg = "warmed" if value > anchor else "cooled"
            if not legs or legs[-1] != leg:
                legs.append(leg)
            anchor = float(value)
        elif legs and ((legs[-1] == "warmed" and value > anchor) or (legs[-1] == "cooled" and value < anchor)):
            anchor = float(value)
    if not legs:
        return f"steady (within {step} K)"
    if len(legs) > 3:
        return f"{legs[0].capitalize()} first; {len(legs)} alternating cooling/warming legs"
    return ", then ".join(legs).capitalize()


def parse_tc(raw: bytes) -> dict:
    lines = raw.decode("ascii").splitlines()
    header = lines[0].split("\t")
    stray = header[0].startswith("`")
    header[0] = header[0].lstrip("`")
    block = header[: len(TC_HEADER)]
    if block != TC_HEADER:
        raise ValueError(f"unexpected Tc header {block}")
    rows = [line.split("\t") for line in lines[1:] if line.strip()]
    widths = {len([v for v in row if v != ""]) for row in rows}
    if widths - {len(TC_HEADER)}:
        raise ValueError(f"row widths {widths}")
    values = np.array([[float(v) for v in row[: len(TC_HEADER)]] for row in rows])
    temperature = values[:, 4]
    return {
        "columns": TC_HEADER,
        "header_repeats": header.count("Points"),
        "rows": len(rows),
        "temperature_range": [float(temperature.min()), float(temperature.max())] if len(rows) else None,
        "direction": sweep_direction(temperature),
        "start_unix": float(values[0, 1]) if len(rows) else None,
        "header_note": "The source header starts with a stray '`' before 'Points'." if stray else None,
    }


SAMPLE_PATTERNS = [
    (re.compile(r"6a/6b|6a6b|_6a_", re.I), "6a/6b"),
    (re.compile(r"6d6c|6c6d|6C&6D", re.I), "6C/6D"),
    (re.compile(r"#1&#3|_both", re.I), "#1/#3"),
    (re.compile(r"#1\b|upSwp_#1|downSwp#1"), "#1"),
]


def sample_hint(name: str) -> str | None:
    for pattern, sample in SAMPLE_PATTERNS:
        if pattern.search(name):
            return sample
    return None


# ---------------------------------------------------------------- Igor files

def text(value) -> str:
    if isinstance(value, bytes):
        return value.decode("latin-1").rstrip("\x00")
    if isinstance(value, np.ndarray):
        return "".join(text(v) for v in value.ravel())
    return str(value)


def wave_info(wave: dict) -> dict:
    header = wave["wave_header"]
    shape = [int(n) for n in header["nDim"] if n] if "nDim" in header else [int(header["npnts"])]
    units = text(wave.get("data_units") or "") or text(header.get("dataUnits", ""))
    dim_units = wave.get("dimension_units") or ""
    x_units = text(dim_units) if dim_units else text(header.get("dimUnits", [[""]])[0]) if "dimUnits" in header else text(header.get("xUnits", ""))
    return {
        "shape": shape or [0],
        "x0": float(np.ravel(header["sfB"])[0]),
        "dx": float(np.ravel(header["sfA"])[0]),
        "data_units": units,
        "x_units": x_units,
        "note": text(wave.get("note") or "")[:2000],
    }


def collect_waves(folder: dict, prefix: str, out: list):
    for key, value in folder.items():
        name = text(key)
        if isinstance(value, dict):
            collect_waves(value, f"{prefix}{name}:", out)
        elif hasattr(value, "wave"):
            out.append((f"{prefix}{name}", value.wave["wave"]))


TRACE_TOKEN = re.compile(r"('[^']+'|[A-Za-z_][\w]*)((?:#\d+)?)")


def parse_wave_list(spec: str) -> tuple[list[str], str | None]:
    """'A,B vs X' -> (['A','B'], 'X'); strips folder paths and quotes."""
    spec = spec.split(" as ")[0]
    ys, _, x = spec.partition(" vs ")
    def clean(token):
        token = token.strip()
        token = token.split("[")[0]
        token = token.rsplit(":", 1)[-1] if ":" in token and not token.startswith("'") else token
        return token.strip().strip("'")
    names = [clean(t) for t in re.split(r",(?![^\[]*\])", ys) if clean(t)]
    return names, (clean(x) if x.strip() else None)


def strip_codes(label: str) -> str:
    label = re.sub(r"\\\\Z\d+|\\\\F'[^']*'|\\\\f\d+|\\\\K\([^)]*\)|\\\\s\([^)]*\)|\\\\[BMbuU]|\\\\JC|\\\\JR|\\\\JL", "", label)
    label = label.replace("\\\\r", " · ").replace("\\r", " · ")
    return label.replace("\\\\", "").strip()


def parse_graphs(recreation: str) -> list[dict]:
    graphs = []
    lines = recreation.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    current = None
    for raw_line in lines:
        line = raw_line.strip()
        header = re.match(r"Window\s+(\w+)\(\)\s*:\s*Graph", line)
        if header:
            current = {"id": header[1], "title": header[1], "traces": [], "labels": {}, "ranges": {},
                       "log": [], "prescale": {}, "notes": [], "unsupported": []}
            folder = ""
            continue
        if current is None:
            continue
        if line.startswith("EndMacro"):
            graphs.append(current)
            current = None
            continue
        set_folder = re.match(r"SetDataFolder\s+root:([^\s;]*)", line)
        if set_folder:
            folder = set_folder[1].replace("'", "")
            continue
        if "/HOST=" in line:
            current["unsupported"].append("embedded sub-graph")
            continue
        command = re.match(r"(Display|AppendToGraph)\s*((?:/\w+(?:=\([^)]*\)|=[^\s/]+)?\s*)*)(.*)", line)
        if command:
            flags, rest = command[2], command[3]
            title = re.search(r'\bas\s+"([^"]*)"', rest)
            if title:
                current["title"] = title[1]
            names, x = parse_wave_list(rest)
            right = "/R" in flags
            for name in names:
                instance = sum(1 for t in current["traces"] if t["y"] == name)
                current["traces"].append({"trace": name if instance == 0 else f"{name}#{instance}", "y": name, "x": x, "folder": folder,
                                          "offset": [0.0, 0.0], "rgb": None, "mode": 0, "right": right})
            continue
        if line.startswith(("AppendImage", "AppendMatrixContour", "AppendXYZContour")):
            current["unsupported"].append(line.split()[0])
            continue
        if line.startswith("ModifyGraph"):
            for name, a, b in re.findall(r"offset\(([^)]+)\)=\{([-\d.eE+]+),([-\d.eE+]+)\}", line):
                for t in current["traces"]:
                    if t["trace"] == name.strip("'"):
                        t["offset"] = [float(a), float(b)]
            for name, r, g, bl in re.findall(r"rgb\(([^)]+)\)=\((\d+),(\d+),(\d+)", line):
                for t in current["traces"]:
                    if t["trace"] == name.strip("'"):
                        t["rgb"] = [int(r) / 65535, int(g) / 65535, int(bl) / 65535]
            for name, mode in re.findall(r"mode\(([^)]+)\)=(\d)", line):
                for t in current["traces"]:
                    if t["trace"] == name.strip("'"):
                        t["mode"] = int(mode)
            global_mode = re.search(r"(?<![(\w])mode=(\d)", line)
            if global_mode:
                for t in current["traces"]:
                    t["mode"] = int(global_mode[1])
            for axis in re.findall(r"log\((\w+)\)=1", line):
                current["log"].append(axis)
            for axis, exp in re.findall(r"prescaleExp\((\w+)\)=(-?\d+)", line):
                current["prescale"][axis] = int(exp)
            continue
        label = re.match(r'Label\s+(\w+)\s+"(.*)"', line)
        if label:
            current["labels"][label[1]] = strip_codes(label[2])
            continue
        axis_range = re.match(r"SetAxis(?:/\w+)*\s+(\w+)\s+([-\d.eE+]+)\s*,\s*([-\d.eE+]+)", line)
        if axis_range:
            current["ranges"][axis_range[1]] = [float(axis_range[2]), float(axis_range[3])]
            continue
        box = re.match(r'(TextBox|Legend)\S*\s+"(.*)"', line)
        if box:
            note = strip_codes(box[2])
            current["notes"].append(note)
            if box[1] == "TextBox" and current["title"] == current["id"] and note:
                current["title"] = note
    return graphs


def import_pxp(raw: bytes, relative: str, out_dir: Path) -> dict:
    from igor2 import packed

    with tempfile.NamedTemporaryFile(suffix=".pxp") as handle:
        handle.write(raw)
        handle.flush()
        records, filesystem = packed.load(handle.name)
    pxp_id = slug(relative.replace(".pxp", ""))
    target = out_dir / "igor" / pxp_id
    target.mkdir(parents=True, exist_ok=True)
    waves_raw: list = []
    collect_waves(filesystem["root"], "", waves_raw)
    waves = []
    for index, (path, wave) in enumerate(waves_raw):
        data = np.asarray(wave["wData"])
        info = {"index": index, "path": path, "name": path.rsplit(":", 1)[-1], "dtype": str(data.dtype), **wave_info(wave)}
        if data.dtype.kind in "fiuc" and data.size:
            buffer = io.BytesIO()
            np.save(buffer, data, allow_pickle=False)
            (target / f"w{index}.npy").write_bytes(buffer.getvalue())
            info["stored"] = True
            if data.dtype.kind != "c" and data.ndim == 1:
                usable = data[np.isfinite(data)] if data.dtype.kind == "f" else data
                info["range"] = [float(usable.min()), float(usable.max())] if usable.size else None
        else:
            info["stored"] = False
            info["reason"] = "text wave" if data.dtype.kind in "SU" else "empty wave"
        waves.append(info)
    def decode(raw: bytes) -> str:
        # Igor 7+ saves text as UTF-8; older files use Mac Roman.
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("mac_roman")

    texts = {type(r).__name__: decode(bytes(r.data)) for r in records
             if type(r).__name__ in ("HistoryRecord", "RecreationRecord", "ProcedureRecord")}
    graphs = parse_graphs(texts.get("RecreationRecord", ""))
    by_name: dict[str, list[int]] = {}
    for w in waves:
        by_name.setdefault(w["name"], []).append(w["index"])
    for graph in graphs:
        for trace in graph["traces"]:
            for key in ("y", "x"):
                name = trace[key]
                matches = by_name.get(name, []) if name else []
                if len(matches) > 1:
                    # Same name in several data folders: use the folder the recipe selected.
                    matches = [i for i in matches if waves[i]["path"] == f"{trace.get('folder', '')}{name}"] or matches
                trace[f"{key}_index"] = matches[0] if len(matches) == 1 else None
                if name and len(matches) != 1:
                    graph["unsupported"].append(f"{name}: {'not found' if not matches else 'name is ambiguous'}")
        graph["plottable"] = any(t["y_index"] is not None for t in graph["traces"])
    for kind, name in (("HistoryRecord", "history.txt"), ("ProcedureRecord", "procedures.txt"), ("RecreationRecord", "recreation.txt")):
        (target / name).write_text(texts.get(kind, ""), encoding="utf-8")
    info = {"id": pxp_id, "source": relative, "bytes": len(raw), "sha256": sha256(raw),
            "waves": waves, "graphs": graphs}
    (target / "info.json").write_text(json.dumps(finite(info), default=float, allow_nan=False))
    loads = re.findall(r'LoadWave[^"]*"([^"]+)"', texts.get("HistoryRecord", ""))
    return {"id": pxp_id, "source": relative, "bytes": len(raw), "sha256": sha256(raw),
            "waves": len(waves), "stored_waves": sum(w["stored"] for w in waves),
            "graphs": len(graphs), "plottable_graphs": sum(g["plottable"] for g in graphs),
            # Keep the day folder too: logger files reuse names across days.
            "loaded_files": sorted({":".join(re.split(r":", p)[-2:]) for p in loads})}


# ---------------------------------------------------------------- figures

def render_preview(raw: bytes, suffix: str, out: Path) -> bool:
    if suffix == ".png":
        out.write_bytes(raw)
        return True
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / f"figure{suffix}"
        source.write_bytes(raw)
        result = subprocess.run(["sips", "-s", "format", "png", "-Z", "1600", str(source), "--out", str(out)],
                                capture_output=True)
        return result.returncode == 0 and out.exists()


SAMPLE_TOKEN = re.compile(r"(?<![A-Za-z0-9])(6[a-dA-D]|#\s?[13])(?![A-Za-z0-9])|Freq(6[a-dA-D])_|Sampl\s?(#\s?[13])")
COIL_TOKEN = re.compile(r"(Red|Blue)\s?TDO", re.I)


def legend_labels(text: str) -> dict[str, list[str]]:
    """Igor legend entries: wave name -> labels typed next to its symbol."""
    labels: dict[str, list[str]] = {}
    for name, label in re.findall(r"\\s\('?([^')]+)'?\)\s*'?([^\\\r\n\"']+)", text):
        labels.setdefault(name, []).append(label.strip())
    return labels


def round_significant(values: np.ndarray, digits: int) -> np.ndarray:
    magnitude = np.floor(np.log10(np.abs(np.where(values == 0, 1, values))))
    scale = 10.0 ** (magnitude - digits + 1)
    return np.round(values / scale) * scale


def same_values(data: np.ndarray, values: np.ndarray) -> str | None:
    """'identical', 'rounded to N significant figures', or None."""
    if np.allclose(data, values, rtol=1e-12, atol=0, equal_nan=True):
        return "identical"
    for digits in range(3, 7):  # copies that went through a spreadsheet
        if np.allclose(data, round_significant(values, digits), rtol=1e-9, atol=0):
            return f"rounded to {digits} significant figures"
    return None


def identify_channels(tc: list[dict], igor: list[dict], out: Path) -> None:
    """Find Igor waves holding exactly a logger file's Freq 1 / Freq 2 values.

    The sample (and coil colour, where stated) then comes from that wave's
    name or the legend the group typed for it: matching values, not names.
    """
    by_length: dict[int, list[tuple[dict, dict, Path]]] = {}
    legends: dict[str, dict[str, list[str]]] = {}
    for pxp in igor:
        folder = out / "igor" / pxp["id"]
        info = json.loads((folder / "info.json").read_text())
        legends[pxp["id"]] = legend_labels((folder / "history.txt").read_text() + (folder / "recreation.txt").read_text())
        for wave in info["waves"]:
            if wave.get("stored") and len(wave["shape"]) == 1 and wave["dtype"].startswith("float"):
                by_length.setdefault(wave["shape"][0], []).append((pxp, wave, folder))
    for entry in tc:
        lines = (out / "tc" / f"{entry['id']}.txt").read_text().splitlines()[1:]
        table = np.array([[float(v) for v in line.split("\t")[:len(TC_HEADER)]] for line in lines if line.strip()])
        entry["channels"] = {}
        for column in ("Freq 1", "Freq 2"):
            values = table[:, TC_HEADER.index(column)] if len(table) else np.array([])
            if len(values) < 20 or np.ptp(values) == 0:
                continue
            matches = []
            for pxp, wave, folder in by_length.get(len(values), []):
                data = np.load(folder / f"w{wave['index']}.npy")
                how = same_values(data, values)
                if how:
                    matches.append((pxp, wave, how))
            samples, coils, evidence = set(), set(), []
            for pxp, wave, how in matches:
                texts = [wave["name"], *legends[pxp["id"]].get(wave["name"], [])]
                found = set()
                for text in texts:
                    for groups in SAMPLE_TOKEN.findall(text):
                        token = next(g for g in groups if g).replace(" ", "")
                        found.add(token)
                    coils.update(c.lower() for c in COIL_TOKEN.findall(text))
                samples |= found
                evidence.append(f"{PurePosixPath(pxp['source']).name}: wave {wave['name']}, values {how}"
                                + (f" (legend: {'; '.join(legends[pxp['id']][wave['name']])})" if wave["name"] in legends[pxp["id"]] else ""))
            if matches:
                entry["channels"][column] = {
                    "sample": sorted(samples)[0] if len(samples) == 1 else None,
                    "conflict": sorted(samples) if len(samples) > 1 else None,
                    "coil": f"{coils.pop()} TDO" if len(coils) == 1 else None,
                    "evidence": evidence[:6],
                }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    root, out = args.root.expanduser().resolve(), args.out.expanduser().resolve()
    if out.exists():
        shutil.rmtree(out)
    (out / "tc").mkdir(parents=True)
    (out / "figures").mkdir()

    tc, igor, figures, excluded, problems = [], [], [], [], []
    seen: dict[str, str] = {}
    for relative, raw in iter_sources(root):
        parts = PurePosixPath(relative.replace("!/", "/")).parts
        name = parts[-1]
        suffix = PurePosixPath(name).suffix.lower()
        digest = sha256(raw)
        if parts[1:2] and parts[1] in EXCLUDED_DIRS or parts[0] in EXCLUDED_DIRS:
            excluded.append({"source": relative, "reason": "Conference/administrative material, not data."})
            continue
        if name.startswith("~$") or suffix in EXCLUDED_SUFFIXES or suffix == ".ipf":
            reason = {".mov": "Video.", ".pptx": "Slide deck.", ".docx": "Document.", ".ipf": "Igor procedure file (code)."}.get(suffix, "Editor lock file.")
            excluded.append({"source": relative, "reason": reason})
            continue
        if digest in seen:
            problems.append(f"{relative} is identical to {seen[digest]}; listed once.")
            continue
        seen[digest] = relative
        if name.startswith("AhadAmbient"):
            entry = {"id": slug(relative), "source": relative, "name": name,
                     "date_folder": next((p for p in parts if re.fullmatch(r"\d{6}", p)), None),
                     "sample_hint": sample_hint(relative), "bytes": len(raw), "sha256": digest}
            try:
                entry.update(parse_tc(raw))
            except (ValueError, UnicodeDecodeError) as error:
                problems.append(f"{relative}: not a readable Tc table ({error}).")
                continue
            (out / "tc" / f"{entry['id']}.txt").write_bytes(raw)
            tc.append(entry)
        elif suffix == ".pxp":
            print("reading", relative, flush=True)
            igor.append(import_pxp(raw, relative, out))
        elif suffix in FIGURE_SUFFIXES:
            figure_id = slug(relative)
            ok = render_preview(raw, suffix, out / "figures" / f"{figure_id}.png")
            figures.append({"id": figure_id, "source": relative, "name": name, "bytes": len(raw),
                            "sha256": digest, "preview": ok})
            if not ok:
                problems.append(f"{relative}: preview could not be rendered.")
        else:
            excluded.append({"source": relative, "reason": "Unrecognized file type."})

    def comparable(name: str) -> str:
        # Mac paths use ':'; Igor histories show '/' where file names held ':'.
        return name.replace("/", "_").replace(":", "_")

    loaded_by: dict[str, list[str]] = {}
    for pxp in igor:
        for path in pxp["loaded_files"]:
            folder, _, name = path.rpartition(":")
            loaded_by.setdefault((folder, comparable(name)), []).append(pxp["source"])
    for entry in tc:
        entry["loaded_by"] = sorted(set(loaded_by.get((entry["date_folder"], comparable(entry["name"])), [])))
    identify_channels(tc, igor, out)
    problems.append(
        "BetaGa_TCmeasurements.pxp loads two logger files that are not in this zip: 241016 "
        "'AhadAmbient.6a/6b' (renamed Freq 1 -> Freq6b_RedTDO, Freq 2 -> Freq6a_BlueTDO) and 241017 "
        "'AhadAmbient.017_6d6c_upSwp' (Freq 1 -> Freq6d_RedTDO, Freq 2 -> Freq6c_BlueTDO). Their values "
        "match no file here, so their sample and coil names are not applied to any file."
    )
    for entry in tc:
        named = {c: v["sample"] for c, v in entry["channels"].items() if v.get("sample")}
        if entry["sample_hint"] is None and len(named) == 2:
            entry["sample_hint"] = f"{named['Freq 1']}/{named['Freq 2']}"
            entry["sample_source"] = "Igor waves holding the same values"
        elif entry["sample_hint"]:
            entry["sample_source"] = "file name"
        for column, value in entry["channels"].items():
            if value.get("conflict"):
                problems.append(f"{entry['source']}: Igor waves with identical {column} values name different samples ({', '.join(value['conflict'])}).")
    duplicate_names = {}
    for pxp in igor:
        duplicate_names.setdefault(PurePosixPath(pxp["source"]).name, []).append(pxp["source"])
    for name, sources in duplicate_names.items():
        if len(sources) > 1:
            problems.append(f"{len(sources)} different Igor files are named {name} ({'; '.join(sources)}); both are kept.")

    manifest = {"schema_version": 1, "label": "β-Ga Igor analysis", "tc": tc, "igor": igor,
                "figures": figures, "excluded": excluded, "problems": problems,
                "tc_notes": ("The logger files state no units. Freq 1 / Freq 2 are TDO frequency readings; the "
                             "group's Igor graphs divide them by 10^6 and label the axis MHz, and the plots here "
                             "do the same. Which sample each Freq channel measured is shown where the file name "
                             "says it or where an Igor wave holds the same values under a sample name. "
                             "Red/blue TDO coil names appear only for two files that are not in this zip "
                             "(see Problems), so no coil colour is assigned here. "
                             "Therm_R is the thermometer reading (the group's Igor waves name it Resistance6a6b etc.; no unit stated). "
                             "Volt 1 / Volt 2 have no stated meaning or unit.")}
    (out / "manifest.json").write_text(json.dumps(finite(manifest), indent=1, allow_nan=False))
    print(f"Tc files: {len(tc)}, Igor files: {len(igor)}, figures: {len(figures)}, excluded: {len(excluded)}")
    for problem in problems:
        print(" -", problem)


if __name__ == "__main__":
    main()
