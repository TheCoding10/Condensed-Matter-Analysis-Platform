"""Read project XLSX values, formulas and original chart ranges without editing.

Uses only the standard library. Formula values are the workbook's saved cache;
formulas are preserved for inspection, never executed or silently recalculated.
"""
import argparse
import hashlib
import json
import math
import posixpath
import re
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET

NS = {
    "s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}
PURPOSES = {
    "pt-111data.xlsx": ("Calibration reference", "PT-111 resistance–temperature lookup. Source charts plot temperature against resistance."),
    "Small Pulsed Field Data - Summer.xlsx": ("Coil measurements", "Coil output versus applied voltage, with raw pulse readings and calibration calculations."),
    "Bench Test Magnet.xlsx": ("Calibration calculations", "Bench magnet inputs and electromagnetic calibration calculations; not a field-sweep dataset."),
    "TDDesignerA.xlsx": ("Circuit design calculations", "Circuit component design inputs and calculated values; not acquired measurement traces."),
    "09_06_2019 Mini-Circuits Inventory.xlsx": ("Equipment inventory", "Component quantities, operating frequency ranges and usage notes; not experimental signal data."),
    "Rough Pipeline Floorplan.xlsx": ("Layout reference", "Text labels and dimensions from a project layout. Drawings and formatting are not represented by the cell table."),
}


def rich_text(element):
    return "" if element is None else "".join(n.text or "" for n in element.iter() if n.tag.endswith("}t"))


def numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def read_cells(archive, target, shared):
    sheet = ET.fromstring(archive.read(target))
    cells = []
    for cell in sheet.findall("s:sheetData/s:row/s:c", NS):
        value_node, formula = cell.find("s:v", NS), cell.find("s:f", NS)
        raw = value_node.text if value_node is not None else None
        kind = cell.get("t", "n")
        if kind == "s":
            value = shared[int(raw)] if raw is not None else None
        elif kind == "inlineStr":
            value = rich_text(cell.find("s:is", NS))
        elif kind == "b":
            value = raw == "1" if raw is not None else None
        elif kind in ("str", "e", "d"):
            value = raw
        else:
            value = float(raw) if raw is not None else None
            if value is not None and not math.isfinite(value):
                raise ValueError(f"Nonfinite workbook value: {target} {cell.get('r')}")
        if value in (None, "") and formula is None:
            continue
        entry = {"address": cell.get("r"), "value": value, "type": kind}
        if formula is not None:
            entry["formula"] = formula.text
            entry["formula_attributes"] = dict(formula.attrib)
        cells.append(entry)
    return cells


def range_values(reference, sheets):
    # Only local single-column vectors are eligible for automatic charts.
    match = re.fullmatch(r"(?:'((?:[^']|'')+)'|([^!]+))!\$?([A-Z]+)\$?(\d+)(?::\$?([A-Z]+)\$?(\d+))?", reference or "")
    if not match:
        raise ValueError(f"Unsupported chart reference: {reference}")
    quoted, plain, column, first, end_column, last = match.groups()
    sheet_name = quoted.replace("''", "'") if quoted else plain
    if end_column and column != end_column:
        raise ValueError(f"Chart range must be one column: {reference}")
    sheet = next(s for s in sheets if s["name"] == sheet_name)
    lookup = {cell["address"]: cell["value"] for cell in sheet["cells"]}
    return [lookup.get(f"{column}{row}") for row in range(int(first), int(last or first) + 1)]


def chart_from_xml(archive, target, sheets):
    node = ET.fromstring(archive.read(target))
    title = rich_text(node.find("c:chart/c:title", NS)) or Path(target).stem
    axes = {}
    for axis in node.findall(".//c:valAx", NS):
        position = axis.find("c:axPos", NS)
        label = rich_text(axis.find("c:title", NS))
        if position is not None:
            axes[position.get("val")] = label
    chart = {"id": Path(target).stem, "title": title, "x_label": axes.get("b", "Source X"),
             "y_label": axes.get("l", "Source Y"), "series": [], "source_chart": target,
             "notes": "Uses the original workbook's chart ranges and saved cell values. Blank cells remain gaps."}
    for index, series in enumerate(node.findall(".//c:scatterChart/c:ser", NS)):
        x_ref = series.findtext("c:xVal/c:numRef/c:f", namespaces=NS)
        y_ref = series.findtext("c:yVal/c:numRef/c:f", namespaces=NS)
        xs, ys = range_values(x_ref, sheets), range_values(y_ref, sheets)
        if len(xs) != len(ys):
            raise ValueError(f"Mismatched chart vector lengths: {target}")
        label_ref = series.findtext("c:tx/c:strRef/c:f", namespaces=NS)
        label = str(range_values(label_ref, sheets)[0]) if label_ref else f"Series {index+1}"
        chart["series"].append({"label": label, "x_reference": x_ref, "y_reference": y_ref,
                                "x": [x if numeric(x) else None for x in xs],
                                "y": [y if numeric(y) else None for y in ys]})
    if not chart["series"]:
        raise ValueError(f"No supported numeric series in {target}")
    return chart


def read_workbook(path, source_root):
    relative = path.relative_to(source_root).as_posix()
    category, description = PURPOSES.get(path.name, ("Project workbook", "Source spreadsheet cells and saved charts."))
    result = {"id": hashlib.sha256(relative.encode()).hexdigest()[:16], "source": relative,
              "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "category": category,
              "description": description, "sheets": [], "charts": [], "warnings": []}
    with ZipFile(path) as archive:
        shared = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared = [rich_text(si) for si in ET.fromstring(archive.read("xl/sharedStrings.xml")).findall("s:si", NS)]
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in relationships}
        book = ET.fromstring(archive.read("xl/workbook.xml"))
        for sheet in book.findall("s:sheets/s:sheet", NS):
            target = targets[sheet.get("{" + NS["r"] + "}id")]
            target = target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
            if "/worksheets/" not in target:
                result["warnings"].append(f"{sheet.get('name')} is a chart sheet; its supported chart is included in Plots.")
                continue
            cells = read_cells(archive, target, shared)
            result["sheets"].append({"name": sheet.get("name"), "cells": cells,
                                      "numeric_count": sum(numeric(c["value"]) for c in cells),
                                      "formula_count": sum("formula" in c for c in cells)})
        for target in sorted(archive.namelist()):
            if re.fullmatch(r"xl/charts/chart\d+\.xml", target):
                try:
                    result["charts"].append(chart_from_xml(archive, target, result["sheets"]))
                except (ValueError, StopIteration) as error:
                    result["warnings"].append(str(error))
        if any(s["formula_count"] for s in result["sheets"]):
            result["warnings"].append("Calculated cells show saved Excel results, not a fresh recalculation. Original formulas and shared-formula references are retained.")
        if path.name == "Small Pulsed Field Data - Summer.xlsx":
            result["warnings"].append("Some raw coil-output units are not stated in the headers. Preserve those labels; do not assume tesla for raw channels. Temperature entries such as 79/79 are retained as text.")
            result["warnings"].append("C5's source formula uses 0.0056 although F5 records 5.56. Source values and formula are preserved without correction.")
        if path.name == "pt-111data.xlsx":
            result["warnings"].append("The original full-range chart title says 0–900 K, but its referenced cells extend to about 990.434 K. The full data range is displayed and the source title is retained.")
    return result


def convert(source_root, output_dir):
    source_root, output_dir = Path(source_root), Path(output_dir)
    sources = sorted(p for p in source_root.rglob("*") if p.is_file() and output_dir not in p.parents and not p.name.startswith("."))
    workbooks = [read_workbook(p, source_root) for p in sources if p.suffix.lower() == ".xlsx"]
    bundle = {"schema_version": 1, "label": "PFLT Projects", "workbooks": workbooks,
              "notes": "Spreadsheet values, formulas, text labels and supported original numeric charts. No fabricated field, time, temperature or resistance channels. Reference documents and media are catalogued, not converted into measurement traces. Formatting, drawings, photos, PDF contents and embedded objects are not reproduced by the cell tables.",
              "source_catalog": [{"path": p.relative_to(source_root).as_posix(), "bytes": p.stat().st_size,
                                  "status": "Imported workbook" if p.suffix.lower() == ".xlsx" else "Reference file — contents not imported"} for p in sources]}
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "bundle.json").write_text(json.dumps(bundle, ensure_ascii=False, allow_nan=False))
    print(f"Imported {len(workbooks)} workbooks, {sum(len(w['charts']) for w in workbooks)} source charts and {sum(len(s['cells']) for w in workbooks for s in w['sheets'])} populated cells")
    return bundle


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_root", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    convert(args.source_root, args.output_dir)
