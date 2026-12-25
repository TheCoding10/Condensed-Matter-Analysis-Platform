"""Bounded-memory pulse waveform access and source-faithful overviews."""
import csv
from functools import lru_cache
from io import StringIO
import json
from pathlib import Path
import struct

import matplotlib.pyplot as plt
import numpy as np

import remote_data


def trace_header(raw, file_size):
    start = raw.find(b"WAVEDESC")
    if start < 0 or len(raw) < start + 346:
        raise ValueError("Missing or incomplete WAVEDESC header")
    h = raw[start:]
    if h[16:32].split(b"\0")[0] != b"LECROY_2_3":
        raise ValueError("Unsupported waveform template")
    if h[34:36] == b"\1\0":
        order = "<"
    elif h[34:36] == b"\0\0":
        order = ">"
    else:
        raise ValueError("Invalid waveform byte order")
    get = lambda fmt, offset: struct.unpack_from(order + fmt, h, offset)[0]
    comm_type = get("h", 32)
    if comm_type not in (0, 1):
        raise ValueError("Unsupported sample encoding")
    count = get("i", 116)
    lengths = [get("i", offset) for offset in (36, 40, 44, 48, 52, 56)]
    itemsize = 1 if comm_type == 0 else 2
    data_offset = start + sum(lengths)
    if count < 1 or any(length < 0 for length in lengths) or lengths[0] < 346 or get("i", 60) != count * itemsize or data_offset + count * itemsize > file_size:
        raise ValueError("Waveform length mismatch or truncated file")
    if get("i", 144) != 1 or get("i", 132) != 0 or get("i", 136) != 1 or get("h", 316) != 0 or get("i", 48) or get("i", 52) or get("i", 64):
        raise ValueError("Sequence, sparse, RIS or multi-array waveform requires a separate decoder")
    if get("i", 124) != 0 or get("i", 128) != count - 1:
        raise ValueError("Partially valid waveform requires explicit handling")
    gain, offset, dt, t0 = get("f", 156), get("f", 160), get("f", 176), get("d", 180)
    if not np.isfinite([gain, offset, dt, t0]).all() or dt <= 0:
        raise ValueError("Invalid waveform scaling")
    return {"template": "LECROY_2_3", "dtype": order + ("i1" if itemsize == 1 else "i2"),
            "itemsize": itemsize, "data_offset": data_offset, "samples": count,
            "gain": gain, "vertical_offset": offset, "interval": dt, "time_offset": t0,
            "vertical_unit": h[196:244].split(b"\0")[0].decode("ascii", errors="replace"),
            "horizontal_unit": h[244:292].split(b"\0")[0].decode("ascii", errors="replace"),
            "instrument": h[76:92].split(b"\0")[0].decode("ascii", errors="replace"),
            "processing_code": get("h", 318), "probe_attenuation": get("f", 328),
            "trigger_clock": {"seconds": get("d", 296), "minute": h[304], "hour": h[305],
                              "day": h[306], "month": h[307], "year": get("h", 308)},
            "calibration": "value = raw ADC * VERTICAL_GAIN - VERTICAL_OFFSET; time = sample index * HORIZ_INTERVAL + HORIZ_OFFSET. No second probe multiplier applied."}


def extrema_indices(values, max_points=4000):
    """Select actual extrema indices in chronological order, never interpolate."""
    values = np.asarray(values)
    if values.ndim == 1:
        values = values[:, None]
    count, columns = values.shape
    if count <= max_points:
        return np.arange(count, dtype=np.int64)
    bins = max(1, (max_points - 2) // (2 * max(1, columns)))
    edges = np.linspace(0, count, bins + 1, dtype=np.int64)
    indices = {0, count - 1}
    for start, stop in zip(edges[:-1], edges[1:]):
        block = values[start:stop]
        for column in range(columns):
            finite = np.flatnonzero(np.isfinite(block[:, column]))
            if len(finite):
                data = block[finite, column]
                indices.add(int(start + finite[np.argmin(data)]))
                indices.add(int(start + finite[np.argmax(data)]))
    return np.array(sorted(indices), dtype=np.int64)


def parse_text(raw, family):
    text = raw.decode("utf-8-sig")
    lines = [row for row in csv.reader(StringIO(text), delimiter="\t") if row and any(v.strip() for v in row)]
    warnings = []
    if not lines:
        return [], [], ["Source file is empty."], ""
    if family == "LeuvenLCR":
        columns = [f"Column_{index+1}" for index in range(len(lines[0]))]
        rows = lines
        warnings.append("Headerless LCR table. Column meanings and units are not supplied; neutral names are used.")
        original_header = ""
    else:
        columns = [value.lstrip("#") if i == 0 else value for i, value in enumerate(lines[0])]
        original_header = "\t".join(lines[0])
        rows = lines[1:]
        for width in range(1, len(columns)):
            if len(columns) % width == 0 and columns == columns[:width] * (len(columns) // width) and all(len(row) <= width for row in rows):
                warnings.append(f"Source header repeats the same {width}-column block {len(columns)//width} times, while data rows have at most {width} fields. The view uses one block; the original file is unchanged.")
                columns = columns[:width]
                break
    if len(columns) != len(set(columns)):
        raise ValueError("Ambiguous duplicate column labels")
    converted = []
    missing = 0
    for row in rows:
        if len(row) > len(columns) and all(not value for value in row[len(columns):]):
            row = row[:len(columns)]
        if len(row) > len(columns):
            raise ValueError("Source row has extra nonblank fields")
        if len(row) < len(columns):
            missing += 1
            row += [""] * (len(columns) - len(row))
        values = []
        for value in row:
            if value == "":
                values.append(None)
                continue
            try:
                number = float(value)
                values.append(number if np.isfinite(number) else None)
            except ValueError:
                values.append(value)
        converted.append(values)
    if missing:
        warnings.append(f"{missing} incomplete source row(s) retained with missing fields shown as blank, not zero.")
    return columns, converted, warnings, original_header


def fetch(local_path, remote_prefix, relative, start=None, end=None):
    if remote_data.enabled():
        from huggingface_hub import HfFileSystem
        return HfFileSystem(token=remote_data._token()).cat_file(f"datasets/{remote_data.DATA_REPO}/{remote_prefix}/{relative}", start=start, end=end)
    with (Path(local_path).expanduser() / relative).open("rb") as source:
        source.seek(start or 0)
        return source.read() if end is None else source.read(end - (start or 0))


@lru_cache(maxsize=8)
def manifest(local_path, remote_prefix):
    data = json.loads(fetch(local_path, remote_prefix, "platform_data/manifest.json"))
    if data.get("schema_version") != 1:
        raise ValueError("Unsupported waveform manifest")
    return data


def entry_for(local_path, remote_prefix, entry_id):
    for entry in manifest(local_path, remote_prefix)["files"]:
        if entry["id"] == entry_id:
            return entry
    raise KeyError("Recording not found")


@lru_cache(maxsize=4)
def text_table(local_path, remote_prefix, entry_id):
    entry = entry_for(local_path, remote_prefix, entry_id)
    return parse_text(fetch(local_path, remote_prefix, entry["path"]), entry["family"])[1]


def table_page(local_path, remote_prefix, entry, offset, limit):
    stop = min(entry["rows"], offset + limit)
    if offset >= stop:
        return []
    if entry["format"] != "trc":
        return text_table(local_path, remote_prefix, entry["id"])[offset:stop]
    header = entry["trace"]
    start_byte = header["data_offset"] + offset * header["itemsize"]
    end_byte = header["data_offset"] + stop * header["itemsize"]
    raw = fetch(local_path, remote_prefix, entry["path"], start_byte, end_byte)
    adc = np.frombuffer(raw, dtype=header["dtype"])
    if len(adc) != stop - offset:
        raise ValueError("Incomplete waveform sample range")
    index = np.arange(offset, stop)
    time = index * header["interval"] + header["time_offset"]
    voltage = adc.astype(float) * header["gain"] - header["vertical_offset"]
    return np.column_stack((index, time, voltage, adc)).tolist()


def plot_data(local_path, remote_prefix, entry, x, y, start=0, stop=None):
    if x not in entry["numeric_columns"] or y not in entry["numeric_columns"]:
        raise ValueError("Choose recorded numeric columns")
    stop = entry["rows"] if stop is None else min(stop, entry["rows"])
    if start < 0 or stop <= start:
        raise ValueError("Choose a nonempty sample/row window")
    if start == 0 and stop == entry["rows"]:
        preview = json.loads(fetch(local_path, remote_prefix, entry["preview_path"]))
        rows = preview["rows"]
    elif entry["format"] == "trc":
        header = entry["trace"]
        begin = header["data_offset"] + start * header["itemsize"]
        end = header["data_offset"] + stop * header["itemsize"]
        raw = fetch(local_path, remote_prefix, entry["path"], begin, end)
        adc = np.frombuffer(raw, dtype=header["dtype"])
        if len(adc) != stop-start:
            raise ValueError("Incomplete waveform plot range")
        chosen = extrema_indices(adc) + start
        values = adc[chosen-start]
        rows = np.column_stack((chosen, chosen*header["interval"]+header["time_offset"], values.astype(float)*header["gain"]-header["vertical_offset"], values)).tolist()
    else:
        source = text_table(local_path, remote_prefix, entry["id"])[start:stop]
        numeric = np.array([[row[entry["columns"].index(c)] if isinstance(row[entry["columns"].index(c)], (float, int)) else np.nan for c in entry["numeric_columns"]] for row in source])
        chosen = extrema_indices(numeric)
        rows = [source[i] for i in chosen]
    x_index, y_index = entry["columns"].index(x), entry["columns"].index(y)
    xs = np.array([row[x_index] if isinstance(row[x_index], (float, int)) else np.nan for row in rows], dtype=float)
    ys = np.array([row[y_index] if isinstance(row[y_index], (float, int)) else np.nan for row in rows], dtype=float)
    figure, axis = plt.subplots(figsize=(8, 5), constrained_layout=True)
    axis.plot(xs, ys, linewidth=0.6)
    axis.set(xlabel=entry["axis_labels"].get(x, x), ylabel=entry["axis_labels"].get(y, y), title=entry["path"])
    axis.grid(alpha=0.25)
    return figure, {"source_points": stop-start, "display_points": len(rows), "start": start, "stop": stop}
