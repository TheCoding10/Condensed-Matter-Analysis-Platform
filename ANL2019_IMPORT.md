# ANL 2019 scan data

The `anl2019` alias opens a dedicated scan view for the supplied archive.
It contains 176 tables (104 in run 1, 72 in run 2), with 52,308 recorded
rows and paired metadata for every scan. Four files have headers but no
recorded rows; the metadata reports acquisition aborted after zero points.
They remain in the catalog and expose their headers/metadata without plots.

## Reproduce the import

```sh
python tools/import_scan_archive.py /path/to/ANL2019.zip /path/to/ANL2019
```

The importer validates member names, unique column names, row widths,
numeric readings and paired metadata. It extracts source files without
renaming or transforming their contents, checks every byte after writing,
and refuses to overwrite a differing source file. It creates
`platform_data/manifest.json` with paths, row counts, recorded columns,
date strings, suggested axes, source hashes and the archive hash.

Locally, the alias points to `NHMFL_DATA_ROOT/ANL2019` (by default
`~/Downloads/ANL2019`). Hosted data live under `ANL2019` in the existing
private data repository. This includes both runs, every metadata file,
the original `table.csv` summary, and the manifest. Measurement files
are excluded from the public code repository.

## Plot semantics

- H/K/L are retained as source scan coordinates. The loader never maps H to
  magnetic field, or detector channels to transport resistance/frequency.
- A suggested X uses the leading varying motor column when present, then
  the largest varying H/K/L span within that coordinate family, then other
  recorded coordinates or Epoch. These are suggestions from recorded
  variation, not recovered scan commands or independently confirmed units.
- A suggested Y prefers a varying recorded corrected-detector, detector,
  ROI, or ion-chamber channel. All channels remain selectable, including
  constant channels. The source `corrdet` values are preserved; the app does
  not know or reconstruct the original correction formula.
- Source names are used as axis labels; undocumented physical units are
  not assigned. Metadata, including units stated there, is available beside
  the table. Temperature setpoints are not used as measured temperatures.
- Zero detector readings are preserved. There is no frequency-counter
  no-lock cleaning, normalization, background subtraction or FFT analysis.
- Line plots follow acquisition order. Scatter plots and optional color
  channels support scans where multiple coordinates vary, without creating
  a regular grid or interpolating unmeasured points.
- Tables paginate through all rows and include every recorded column.
  Downloads return original data and metadata text. The scan catalog can
  be filtered by run, filename, date or recorded channel name.

The `/api/scans` catalog, per-scan detail/plot/export endpoints and private
remote loading use the existing app password and dataset-selection header.
Scan IDs are resolved through the manifest instead of opening request paths.
Paged rows and generated image responses fit the hosted response limits;
the entire archive is not sent to the browser on each request.
