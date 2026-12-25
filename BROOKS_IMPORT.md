# Brooks transport dataset

The `etnh4brooks` alias loads six confirmed field/resistance pairs converted
from the two ET-NH4HgFromBrooks PXP files. Measurements belong in the existing
private data repository, under `ET-NH4HgFromBrooks/platform_data`, rather than
in this public code repository. Locally the same directory is under
`NHMFL_DATA_ROOT` (default `~/Downloads`).

To regenerate the tabular files, install `igor2` and `numpy` in an isolated
environment, then run:

```sh
python tools/convert_brooks.py /path/to/ET-NH4HgFromBrooks /path/to/ET-NH4HgFromBrooks/platform_data
```

The converter validates one-dimensional equal-length pairs and verifies every
exported value against the source. Each file records source wave names, source
SHA-256, saved processing status, nominal temperature and limitations.

Figure traces use resistance in ohms at nominal 0.4 K and 4 K; shot 2295
traces use arbitrary units at nominal 0.3 K. These are saved graph labels,
not an independent calibration or measured temperature channel. No timestamps
or thermometer samples are synthesized. The guide shows provenance, and
standard plots requiring missing channels are unavailable. Standard plot
titles include nominal temperature explicitly. Auto-analysis can compute new
oscillation spectra from these confirmed transport traces; it does not import
the legacy saved FFT waves or claim their provenance.

The s4 down-sweep has a different length and start index from its proposed
field array, so it is excluded. Auxiliary signals, saved FFT spectra with
inconsistent names, and unrelated fit arrays are also excluded. Original PXP
files are unchanged.

## Additional tabular datasets

The common text reader accepts a preamble followed by a tab-separated numeric
table with `Field_...` and at least one other column. Time and temperature
channels are optional; include only actual measurements. Use explicit units in
measurement names, such as `Resistance (ohms)`, and record nominal conditions
in metadata instead of inventing channels. Register an alias in
`DATASET_ALIASES`, with local path and private remote prefix. The frontend
reads that registry automatically. Unfamiliar binary formats require a
validated converter with explicit signal mappings before registration.
