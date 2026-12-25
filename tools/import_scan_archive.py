"""Validate and extract ANL scan tables and paired metadata without renaming."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scan_data import read_table, suggested_axes


def convert(archive_path, output_root):
    archive_path, output_root = Path(archive_path), Path(output_root)
    manifest = {"schema_version": 1, "label": "ANL 2019", "archive_sha256": hashlib.sha256(archive_path.read_bytes()).hexdigest(),
                "scans": [], "notes": "Recorded beamline scan coordinates, detector and monitor channels, and paired metadata. H/K/L are retained as source coordinate names and are not treated as magnetic field. Suggested axes use variation in the recorded columns; no scan command or physical units are invented. Raw zeros, acquisition order and all columns are preserved. Metadata setpoints are not substituted for measured temperature channels."}
    with ZipFile(archive_path) as archive:
        members = archive.namelist()
        for name in members:
            if not re.fullmatch(r"ANL2019/[12]/(?:data|meta)/\d{3}\.txt|ANL2019/table\.csv", name):
                raise ValueError(f"Unexpected archive member: {name}")
        for name in sorted(n for n in members if "/data/" in n):
            relative = name.removeprefix("ANL2019/")
            run, _, filename = relative.split("/")
            metadata_path = f"{run}/meta/{filename}"
            raw = archive.read(name)
            metadata_raw = archive.read(f"ANL2019/{metadata_path}")
            frame = read_table(raw)
            metadata = metadata_raw.decode("utf-8-sig")
            x, y, coordinates = suggested_axes(frame)
            date = next((line[3:] for line in metadata.splitlines() if line.startswith("#D ")), "")
            entry = {"id": f"run{run}_{filename[:-4]}", "run": run, "filename": filename,
                     "data_path": relative, "metadata_path": metadata_path, "rows": len(frame),
                     "columns": list(frame.columns), "suggested_x": x, "suggested_y": y,
                     "varying_coordinates": coordinates, "date": date,
                     "status": "No recorded points" if frame.empty else "Recorded scan",
                     "data_sha256": hashlib.sha256(raw).hexdigest(), "metadata_sha256": hashlib.sha256(metadata_raw).hexdigest()}
            manifest["scans"].append(entry)
        for name in members:
            target = output_root / name.removeprefix("ANL2019/")
            target.parent.mkdir(parents=True, exist_ok=True)
            raw = archive.read(name)
            if target.exists() and target.read_bytes() != raw:
                raise ValueError(f"Existing source differs; will not overwrite: {target}")
            target.write_bytes(raw)
            assert target.read_bytes() == raw
    manifest["total_rows"] = sum(entry["rows"] for entry in manifest["scans"])
    manifest["empty_scans"] = sum(entry["rows"] == 0 for entry in manifest["scans"])
    destination = output_root / "platform_data/manifest.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(manifest, indent=2, allow_nan=False))
    print(f"Validated {len(manifest['scans'])} scans; {manifest['total_rows']} rows; {manifest['empty_scans']} header-only scans retained")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive_path", type=Path)
    parser.add_argument("output_root", type=Path)
    args = parser.parse_args()
    convert(args.archive_path, args.output_root)
