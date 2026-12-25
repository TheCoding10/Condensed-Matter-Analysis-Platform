"""Build the run-log bundle for a MagLab DC-field run folder, without editing it.

Reads the run's own records and writes `platform_data/run_log.json`:

* Datasheet.xlsx (Summary sheet): one row per data file, copied as entered.
* The highlights/checklist .docx: paragraphs kept verbatim; file numbers
  named in a paragraph ("Files 057 to 073", "081-082", "031, 033") link it to
  those files.
* Each data file's header: day folder, recorded column names, row count.
* Small reference sheets (e.g. bias vs frequency) as plain tables.
* Angle labels typed into the group's analysis-plot legends (LEGEND_ANGLES
  below). These are the only angle values in the run's records; the
  rotator only logs steps, and no steps-to-degrees calibration is supplied.

Needs openpyxl (`pip install openpyxl`). Usage:

    python tools/import_run_log.py ~/Downloads/Maglab_September2026
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET

import openpyxl

FILE_PATTERN = re.compile(r"^(?P<stem>.+)\.(?P<number>\d{3})(\.txt)?$")
DATASHEET_COLUMNS = ["File Name", "Time", "Duration", "Sample", "Min. Field",
                     "Max. Field", "Min. Angle", "Max. Angle", "Temperature"]

# Legend entries of the group's analysis PDFs, as typed (file -> degrees).
# RG4TransportAngleDependence.pdf and SdH_Angles_RG5.pdf label the curves
# in degrees; RG6TransAngleDep.pdf labels the same files by rotator steps,
# which the importer checks against the datasheet's steps.
LEGEND_ANGLES = {
    "057": {"RG4": 0, "RG5": 0}, "058": {"RG4": 10, "RG5": 10},
    "063": {"RG4": 20, "RG5": 20}, "065": {"RG4": 30, "RG5": 30},
    "066": {"RG4": 35, "RG5": 35}, "067": {"RG4": 40, "RG5": 40},
    # 069: RG4TransportAngleDependence.pdf types "40°" (a typo); the RG5 PDF,
    # every legend in B-Ga_MagLabSept2026.pxp and its 6980 steps (247 steps
    # per 5° from 067's 40° and 068's 45°) all give 50°.
    "068": {"RG4": 45, "RG5": 45}, "069": {"RG4": 50, "RG5": 50},
    "070": {"RG4": 55, "RG5": 55}, "071": {"RG4": 60, "RG5": 60},
    "072": {"RG4": 70, "RG5": 70}, "075": {"RG4": 90, "RG5": 90},
}
LEGEND_STEPS_RG6 = {
    "057": 9450, "058": 8956, "063": 8462, "065": 7968, "066": 7721, "067": 7474,
    "068": 7227, "069": 6980, "070": 6733, "071": 6486, "072": 5992, "075": 5000,
}
LEGEND_SOURCES = ["RG4TransportAngleDependence.pdf", "SdH_Angles_RG5.pdf", "RG6TransAngleDep.pdf"]

REFERENCE_DESCRIPTIONS = {
    ".pdf": "Analysis figure exported by the group. Shown for reference; its curves are not imported.",
    ".pxp": "Igor Pro experiment with the group's analysis. Not parsed; kept as the reference analysis.",
    ".docx": "Run highlights and analysis checklist. Paragraphs are imported verbatim as run notes.",
    ".xlsx": "Spreadsheet. Imported as a table (see below).",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def cell(value):
    """Datasheet cells: '-' and blanks mean 'not recorded'; numbers stay numbers."""
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return None if value in {"", "-"} else value
    return value


def read_datasheet(path: Path) -> dict[str, dict]:
    workbook = openpyxl.load_workbook(path, data_only=True, read_only=True)
    sheet = workbook["Summary"]
    rows = sheet.iter_rows(values_only=True)
    header = [str(v).strip() if v is not None else "" for v in next(rows)]
    if header[: len(DATASHEET_COLUMNS)] != DATASHEET_COLUMNS:
        raise ValueError(f"Unexpected datasheet header: {header}")
    entries: dict[str, dict] = {}
    for row in rows:
        if not row or row[0] is None:
            continue
        values = [cell(v) for v in row[: len(DATASHEET_COLUMNS)]]
        values += [None] * (len(DATASHEET_COLUMNS) - len(values))
        match = FILE_PATTERN.match(str(values[0]))
        if not match:
            raise ValueError(f"Unrecognized datasheet file name: {values[0]}")
        number = match["number"]
        if number in entries:
            raise ValueError(f"Duplicate datasheet row for file {number}")
        entries[number] = {
            "log_filename": values[0],
            "start": values[1],
            "duration": values[2],
            "sample": values[3],
            "field_min": values[4], "field_max": values[5],
            "steps_min": values[6], "steps_max": values[7],
            "temperature": values[8],
        }
    return entries


def docx_paragraphs(path: Path) -> list[str]:
    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    paragraphs = []
    for paragraph in root.iter(f"{namespace}p"):
        text = "".join(node.text or "" for node in paragraph.iter(f"{namespace}t")).strip()
        if text:
            paragraphs.append(text)
    return paragraphs


def files_named(text: str) -> list[str]:
    """File numbers a note refers to: '057 to 073', '081-082', '075 and 076', '031, 033'."""
    match = re.search(r"\bFiles?\b[^:]*?:?\s*(?P<spec>[\d\s,\-–to and]+)", text, re.IGNORECASE)
    if not match:
        return []
    spec = match["spec"]
    numbers: list[str] = []
    for low, high in re.findall(r"(\d{3})\s*(?:-|–|to)\s*(\d{3})", spec):
        numbers += [f"{n:03d}" for n in range(int(low), int(high) + 1)]
    spec = re.sub(r"\d{3}\s*(?:-|–|to)\s*\d{3}", "", spec)
    numbers += re.findall(r"\b\d{3}\b", spec)
    return sorted(set(numbers))


def read_notes(path: Path) -> list[dict]:
    notes, day = [], None
    for text in docx_paragraphs(path):
        heading = re.fullmatch(r"Day\s+(\d+)", text)
        if heading:
            day = int(heading[1])
            continue
        if text.startswith("Preliminary Analysis Checklist"):
            day = None
        notes.append({"day": day, "text": text, "files": files_named(text)})
    return notes


def read_header(path: Path) -> dict:
    raw = path.read_bytes()
    if not raw.strip():
        return {"columns": [], "rows": 0, "empty": True}
    lines = raw.decode("utf-8").splitlines()
    for index, line in enumerate(lines):
        if line.startswith("Field_"):
            columns = [re.sub(r"_\d{3}$", "", name) for name in line.split("\t")]
            rows = sum(1 for row in lines[index + 1:] if row.strip())
            return {"title": lines[0].strip(), "columns": columns, "rows": rows, "empty": False}
    raise ValueError(f"No column header in {path}")


def read_table(path: Path) -> dict:
    workbook = openpyxl.load_workbook(path, data_only=True, read_only=True)
    sheet = workbook.worksheets[0]
    rows = [list(row) for row in sheet.iter_rows(values_only=True) if any(v is not None for v in row)]
    header = [str(v) for v in rows[0]]
    body = rows[1:]
    if any(len(row) != len(header) for row in body):
        raise ValueError(f"Ragged table in {path.name}")
    return {"source": path.name, "sheet": sheet.title, "columns": header, "rows": body,
            "sha256": sha256(path)}


def build(root: Path) -> dict:
    data_files = sorted(
        (p for p in root.rglob("*") if p.is_file() and FILE_PATTERN.match(p.name)
         and not p.name.startswith(".") and "platform_data" not in p.parts),
        key=lambda p: FILE_PATTERN.match(p.name)["number"],
    )
    datasheet_path = root / "Datasheet.xlsx"
    log = read_datasheet(datasheet_path)
    notes_path = next(root.glob("*.docx"), None)
    notes = read_notes(notes_path) if notes_path else []

    files, seen = [], set()
    for path in data_files:
        number = FILE_PATTERN.match(path.name)["number"]
        if number in seen:
            raise ValueError(f"Two data files share number {number}")
        seen.add(number)
        relative = path.relative_to(root)
        day = next((int(part[3:]) for part in relative.parts if re.fullmatch(r"Day\d+", part)), None)
        header = read_header(path)
        entry = {
            "number": number,
            "filename": path.name,
            "source_path": relative.as_posix(),
            "day": day,
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
            **header,
            "log": log.get(number),
            "notes": [i for i, note in enumerate(notes) if number in note["files"]],
            "legend_angles": LEGEND_ANGLES.get(number),
        }
        files.append(entry)

    problems = []
    numbers = [int(f["number"]) for f in files]
    for missing in sorted(set(range(min(numbers), max(numbers) + 1)) - set(numbers)):
        in_log = f"{missing:03d}" in log
        problems.append(f"File {missing:03d} is not in the folder" + (" but has a datasheet row." if in_log else " and has no datasheet row."))
    for f in files:
        if f["empty"]:
            problems.append(f"{f['filename']} is empty (0 bytes of data)" + (" and its datasheet row has no entries." if f["log"] and not any(v for k, v in f["log"].items() if k != "log_filename") else "."))
        if f["log"] is None:
            problems.append(f"{f['filename']} has no datasheet row.")
    for number in sorted(set(log) - {f["number"] for f in files}):
        if int(number) not in range(min(numbers), max(numbers) + 1):
            problems.append(f"Datasheet lists {log[number]['log_filename']}, which is not in the folder.")
    for number, steps in LEGEND_STEPS_RG6.items():
        entry = log.get(number) or {}
        if entry.get("steps_min") != steps or entry.get("steps_max") != steps:
            raise ValueError(f"RG6 legend steps {steps} disagree with datasheet for {number}: {entry}")
    problems.append(
        "File 069: RG4TransportAngleDependence.pdf labels it 40°, but its rotator position "
        "(6980 steps, 247 steps per 5° after 067 = 40° and 068 = 45°), the RG5 PDF and every "
        "legend in B-Ga_MagLabSept2026.pxp give 50°. The platform uses 50°."
    )
    for number, angles in LEGEND_ANGLES.items():
        if len(set(angles.values())) > 1:
            problems.append(
                f"File {number}: the analysis legends disagree on its angle ("
                + ", ".join(f"{s} plot says {a}°" for s, a in angles.items())
                + f"). Its rotator position is {LEGEND_STEPS_RG6[number]} steps."
            )
    layouts: dict[tuple, list[str]] = {}
    for f in files:
        if not f["empty"]:
            layouts.setdefault(tuple(f["columns"]), []).append(f["number"])
    if len(layouts) > 1:
        for columns, members in layouts.items():
            problems.append(f"Column layout used by {len(members)} file(s) ({members[0]}–{members[-1]}): {', '.join(columns)}")

    tables, references = [], []
    for path in sorted(root.iterdir()):
        if not path.is_file() or path.name.startswith(".") or FILE_PATTERN.match(path.name):
            continue
        suffix = path.suffix.lower()
        references.append({"name": path.name, "bytes": path.stat().st_size, "sha256": sha256(path),
                           "description": "Run log (Summary sheet), imported as the file table." if path == datasheet_path
                           else REFERENCE_DESCRIPTIONS.get(suffix, "Reference file; not imported.")})
        if suffix == ".xlsx" and path != datasheet_path:
            tables.append(read_table(path))

    return {
        "schema_version": 1,
        "label": root.name,
        "files": files,
        "notes": notes,
        "tables": tables,
        "references": references,
        "legend_sources": LEGEND_SOURCES,
        "problems": problems,
        "datasheet_sha256": sha256(datasheet_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    root = args.root.expanduser().resolve()
    bundle = build(root)
    out = root / "platform_data" / "run_log.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(bundle, indent=1, default=str))
    print(f"Wrote {out}: {len(bundle['files'])} files, {len(bundle['notes'])} notes, "
          f"{len(bundle['tables'])} tables, {len(bundle['problems'])} problems")
    for problem in bundle["problems"]:
        print(" -", problem)


if __name__ == "__main__":
    main()
