"""Convert confirmed Brooks PXP transport pairs to platform text files.

Run with Python plus igor2 and numpy installed. PXP files remain unchanged.
This explicit mapping avoids inferring physical units from wave names.
"""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from igor2 import packed


MAPPINGS = (
    ("Figure.pxp", "x23", "y23", "Resistance (ohms)", "4", "figure_4K", "Saved resistance trace."),
    ("Figure.pxp", "x24", "y24", "Resistance (ohms)", "0.4", "figure_0p4K", "Saved resistance trace."),
    ("Figure.pxp", "b", "newy24", "Resistance (ohms)", "0.4", "figure_0p4K_processed", "Saved processed resistance trace."),
    ("Fig. 6 NH4 new-shot2295-ig2.pxp", "bdown", "sampledown", "Resistance (a.u.)", "0.3", "shot2295_down", "Saved down sweep, sign/offset processed in original experiment."),
    ("Fig. 6 NH4 new-shot2295-ig2.pxp", "bup", "sampleup", "Resistance (a.u.)", "0.3", "shot2295_up", "Saved up sweep, sign/offset processed in original experiment."),
    ("Fig. 6 NH4 new-shot2295-ig2.pxp", "bup", "s4up", "Resistance (a.u.)", "0.3", "shot2295_s4_up", "Saved s4 up sweep, sign/offset processed in original experiment."),
)


def convert(source_dir: Path, output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    sources = {}
    reports = []
    for source, x_name, y_name, signal, temperature, name, processing in MAPPINGS:
        source_path = source_dir / source
        if source not in sources:
            _, filesystem = packed.load(str(source_path))
            sources[source] = filesystem["root"]
        waves = sources[source]
        x = waves[x_name.encode()].wave["wave"]["wData"]
        y = waves[y_name.encode()].wave["wave"]["wData"]
        if x.ndim != 1 or y.ndim != 1 or len(x) != len(y):
            raise ValueError(f"Unaligned pair: {source}: {x_name}, {y_name}")
        if not np.isfinite(x).all() or not np.isfinite(y).all():
            raise ValueError(f"Nonfinite input: {name}")
        path = output_dir / f"{name}.txt"
        metadata = {
            "source_file": source,
            "source_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
            "source_x_wave": x_name, "source_y_wave": y_name,
            "nominal_temperature_k": temperature,
            "processing": processing,
            "cautions": "Temperature is a saved graph label, not a measured channel. No acquisition timestamp provided. Auxiliary and mismatched arrays are excluded.",
        }
        header = "Brooks ET-NH4Hg transport data\n" + "\n".join(f"{k}: {v}" for k, v in metadata.items())
        header += f"\nField_1\t{signal}"
        np.savetxt(path, np.column_stack((x, y)), delimiter="\t", header=header,
                   comments="", fmt="%.17g")
        roundtrip = np.loadtxt(path, skiprows=len(header.splitlines()), delimiter="\t")
        np.testing.assert_array_equal(roundtrip[:, 0], x)
        np.testing.assert_array_equal(roundtrip[:, 1], y)
        reports.append({"file": path.name, "points": len(x), **metadata})
    (output_dir / "provenance.json").write_text(json.dumps(reports, indent=2))
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    for report in convert(args.source_dir, args.output_dir):
        print(f"{report['file']}: {report['points']} verified points")
