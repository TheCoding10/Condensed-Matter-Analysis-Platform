# Project workbooks

`PFLT Projects` has a dedicated project view because its spreadsheets include
calibration references, coil measurements, circuit calculations, inventory and
a floorplan. These are not all field-sweep experiments. Existing transport
datasets continue to use their experiment, search and summary views.

## Import

```sh
python tools/convert_project_workbooks.py /path/to/PFLTProjects /path/to/PFLTProjects/platform_data
```

This standard-library converter reads seven XLSX sources without modifying
them. The resulting `bundle.json` preserves populated cell addresses, typed
saved values, text labels, source formulas (including shared-formula
attributes), source hashes, workbook categories and original chart ranges.
Charts use paired values from the referenced cells rather than copying a
possibly incomplete chart cache. Missing values remain gaps; zeros remain
zeros. Unsupported chart references are reported rather than guessed.

Store the bundle in the existing private dataset repository at
`PFLTProjects/platform_data/bundle.json`. The local path is under
`NHMFL_DATA_ROOT`, defaulting to `~/Downloads`. No measurement values belong
in this public code repository. The `pfltprojects` alias selects the project
view on both local and hosted deployments. A new project folder can use the
same bundle format and registry `kind: project`.

## Coverage and scientific limitations

- All seven workbook cell tables are included, including both PT-111 copies.
  They retain separate source paths and hashes rather than being merged.
- The five supported original charts preserve their intended coordinates:
  PT-111 temperature (K) versus resistance (ohms), and coil field output (T)
  versus voltage (V). This is a reproduction of the source definitions,
  not an independent validation of the underlying calibration.
- Formula results are saved workbook values, not freshly recalculated values.
  Formulas and notes remain inspectable. In the summer coil workbook, C5's
  source calculation uses 0.0056 while the raw F5 reading is 5.56; this
  discrepancy is reported and preserved without silently correcting it.
- The PT-111 full-range chart's original title says 0–900 K, but its referenced
  data extend to about 990.434 K. All points are shown and this mismatch is
  noted, rather than discarding data to fit the source title.
- Raw channel units not given in source headers remain unspecified. Slash
  separated temperature notes are preserved as text, not averaged or parsed
  into an invented sensor channel.
- Numeric design calculations and equipment counts remain tables; the app
  does not turn unrelated quantities into experimental signal curves.
- The source catalog lists other files but does not import PDF/document
  contents, images, videos, Igor code, workbook formatting, drawings or
  embedded objects into the cell tables. These are explicitly marked as
  reference files rather than claimed as imported measurement data.
- Cell tables are searchable, paginated and downloadable in full as CSV.
  Source originals and extraction output remain unchanged on disk.

The `/api/project` and `/api/project/plots/{workbook_id}/{chart_id}` routes use
the existing password check and dataset selection header. Workbook and chart
IDs are resolved through the bundle; user-supplied paths are never opened.
