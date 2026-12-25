"""Index source waveforms and generate extrema-preserving display derivatives."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from waveform_data import extrema_indices, parse_text, trace_header


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024*1024), b""):
            result.update(block)
    return result.hexdigest()


def enrich_references(manifest, root):
    """Report links in pulse logs without following paths outside the catalog."""
    supplied = {entry["path"] for entry in manifest["files"]}
    for entry in manifest["files"]:
        if entry["family"] != "pulses":
            continue
        rows = parse_text((Path(root) / entry["path"]).read_bytes(), entry["family"])[1]
        references = set()
        for column in ("Field_file", "Ambient_file", "Previous_LCR"):
            if column in entry["columns"]:
                index = entry["columns"].index(column)
                references.update(row[index] for row in rows if isinstance(row[index], str) and row[index])
        entry["references"] = [{"path": value, "provided": value in supplied} for value in sorted(references)]
        missing = sum(not reference["provided"] for reference in entry["references"])
        if missing:
            warning = f"This pulse log references {missing} source file(s) not present in the supplied folder. Missing recordings are not reconstructed or automatically paired."
            if warning not in entry["warnings"]:
                entry["warnings"].append(warning)
    return manifest


def convert(root):
    root = Path(root)
    destination = root / "platform_data"
    destination.mkdir(exist_ok=True)
    entries = []
    paths = sorted(p for p in root.rglob("*") if p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts) and destination not in p.parents)
    for path in paths:
        relative = path.relative_to(root).as_posix()
        entry = {"id": hashlib.sha256(relative.encode()).hexdigest()[:16], "path": relative,
                 "bytes": path.stat().st_size, "sha256": digest(path), "group": path.parent.name,
                 "family": "Oscilloscope" if path.suffix == ".trc" else path.name.split(".")[0],
                 "warnings": [], "axis_labels": {}}
        if path.suffix == ".trc":
            with path.open("rb") as source:
                header = trace_header(source.read(1024), entry["bytes"])
            adc = np.memmap(path, mode="r", dtype=header["dtype"], offset=header["data_offset"], shape=(header["samples"],))
            chosen = extrema_indices(adc)
            values = np.asarray(adc[chosen], dtype=float)
            time = chosen * header["interval"] + header["time_offset"]
            voltage = values * header["gain"] - header["vertical_offset"]
            rows = np.column_stack((chosen, time, voltage, values)).tolist()
            entry.update(format="trc", trace=header, rows=header["samples"], columns=["Sample", "Time", "Amplitude", "Raw_ADC"],
                         numeric_columns=["Sample", "Time", "Amplitude", "Raw_ADC"], suggested_x="Time", suggested_y="Amplitude")
            horizontal_unit = "s" if header["horizontal_unit"] == "S" else header["horizontal_unit"]
            entry["axis_labels"] = {"Time": f"Time ({horizontal_unit})", "Amplitude": f"Amplitude ({header['vertical_unit']})", "Raw_ADC": "Raw ADC code", "Sample": "Sample index"}
            entry["warnings"] = ["Scope units and calibration come from WAVEDESC. The physical meaning of each connected channel is not supplied; voltage is not converted to field or current.", "Trigger clock has no supplied timezone. Traces are not automatically synchronized or paired with other files."]
            entry["raw_adc_min"] = int(adc.min()); entry["raw_adc_max"] = int(adc.max())
            del adc
        else:
            columns, source_rows, warnings, original_header = parse_text(path.read_bytes(), entry["family"])
            numeric = [column for i, column in enumerate(columns) if any(isinstance(row[i], (int, float)) for row in source_rows) and all(row[i] is None or isinstance(row[i], (int, float)) for row in source_rows)]
            values = np.array([[row[columns.index(c)] if row[columns.index(c)] is not None else np.nan for c in numeric] for row in source_rows], dtype=float)
            chosen = extrema_indices(values) if len(source_rows) and numeric else np.arange(len(source_rows))
            rows = [source_rows[index] for index in chosen]
            x = next((c for c in ["Time_s", "Time_min", "Time_unix", "Time"] if c in numeric), next(iter(numeric), None))
            y = next((c for c in ["Field", "Freq1_Hz", "Peak_field", "Column_2"] if c in numeric and c != x), next((c for c in numeric if c != x), x))
            entry.update(format="text", rows=len(source_rows), columns=columns, numeric_columns=numeric,
                         suggested_x=x, suggested_y=y, warnings=warnings, original_header=original_header)
            for c in numeric:
                if c.endswith("_s"): entry["axis_labels"][c] = f"{c} (s)"
                elif c.endswith("_Hz"): entry["axis_labels"][c] = f"{c} (Hz)"
                elif c.endswith("_K"): entry["axis_labels"][c] = f"{c} (K)"
                elif c.endswith("_min"): entry["axis_labels"][c] = f"{c} (min)"
            if entry["family"] == "Leuven": entry["warnings"].append("Time_s is explicitly seconds. The Field, PU_tail, Pearson, Ragowski and Ch4 headers do not state physical units or calibration; their original values and labels are retained.")
        entry["preview_path"] = f"platform_data/previews/{entry['id']}.json"
        entry["preview_points"] = len(rows)
        preview = root / entry["preview_path"]
        preview.parent.mkdir(exist_ok=True, parents=True)
        preview.write_text(json.dumps({"rows": rows}, allow_nan=False))
        entries.append(entry)
    manifest = {"schema_version": 1, "label": "Pulse Waveforms", "files": entries,
                "total_bytes": sum(e["bytes"] for e in entries), "total_rows": sum(e["rows"] for e in entries),
                "notes": "Scope traces use their recorded timing and amplitude units. Text headers and unknown units remain explicit. Large plots use extrema-preserving display derivatives; original samples remain accessible by page and original file download. Source files are unchanged."}
    enrich_references(manifest, root)
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False))
    print(f"Indexed {len(entries)} files; {manifest['total_rows']} samples/table rows; {sum(e['rows']==0 for e in entries)} empty files", flush=True)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    convert(parser.parse_args().root)
