# MagLab September 2026 run

The `maglab2026` alias loads the DC-field run in `Maglab_September2026`
(Days 2–5, files 001–111). The data files use the same format as the March
2020 and June 2022 runs, so the Summary, Search and Experiments tabs work
unchanged. This run also records transport lock-ins for several samples at
once and comes with a run log, so it gets an extra **Run log & overlays** tab
(`kind: "run"`).

## Import

```sh
python tools/import_run_log.py ~/Downloads/Maglab_September2026   # needs openpyxl
```

This reads, without modifying anything:

- `Datasheet.xlsx` (Summary sheet): sample, start, duration, field range,
  rotator steps and temperature per file, copied as entered. `-` and blanks
  stay "not recorded"; blank temperatures are not filled down.
- `MagLabFlorida_HighlistsAndChecklist.docx`: paragraphs verbatim. File
  numbers named in a note ("File 057 to 073", "081-082", "031, 033")
  link it to those files and become quick-selection groups.
- Each data file's header: day folder, column names, row count, SHA-256.
- `Bias Voltage Freq plot for RG6 (Transport + TDO).xlsx` as a two-column
  table (`bias`, `freq`; units not given in the sheet).

It writes `platform_data/run_log.json`. Hosted storage, in the private data
repository: the raw files flat under `Maglab_September2026/data/` (names are
unique, so the Day folders are not needed) and the bundle at
`Maglab_September2026/platform_data/run_log.json`.

## What is plotted, and how

- **Lock-in channels** (`LockinRG4_V`, `LockinRG5_V`, `LockinRG6_V`, and the
  unnamed `Lockin_V`, `LockinA_V`, `LockinB_V`, `Chan2_V`, `Chan2A_V`) are
  plotted in µV (the source unit is V, per the `_V` names). Sample names are
  only what the column names say. Days 2–3 and files 044–047 use unnamed
  lock-in columns. They are not mapped to RG1/RG2.
- **TDO counters** `FQ1`, `FQ2` are plotted as recorded. Zero (no lock) and
  overflow markers become gaps. `FQ1_avg`/`FQ2_avg` hold the constant
  4.53e21 marker throughout, so they are not offered. FQ1 values of
  ~0.2–15 MHz that fall to about zero and rise again (e.g. near 2.4 T in
  files 089 and 092) look like a mixed-down TDO frequency. The mixer
  reference is not recorded, so the trace is not "unfolded".
- **Overlays** follow the group's stacked figures: one curve per file, an
  optional offset between curves with the first file drawn on top, and a
  legend by file, angle, steps or logged temperature. The three
  analysis PDFs are available as presets. With offset 0 the RG5 overlay
  reproduces `SdH_Angles_RG5.pdf`'s curves (that figure is offset).
- **FFT** uses the platform's existing oscillation routine (one sweep
  direction in the field window → 1/B → uniform grid → order-5 background
  → Hann → FFT). For file 057 RG5, the strongest peak above 20 T is at
  ≈203 T, matching the ~200 T peaks in the PDF's inset. The x-axis defaults
  to 0–1000 T like that inset. The table gives each window's resolution
  (± half of 1/Δ(1/B)). Peaks that fail the platform's detection test are
  marked "not significant" instead of being presented as frequencies.

## Experiments tab changes (all datasets)

- Auto-analysis also plots named lock-in transport voltages (`Lockin*_V`)
  next to any frequency signal. Earlier runs have no such columns, so their
  results are unchanged.
- The standard signal plot skips a counter with no valid readings (all zero
  or overflow), e.g. `FQ1` in file 057, and uses the next signal instead.
  Re-checked on all 517 March 2020 and June 2022 files: no choice changed.
- Tables print very small values (lock-in volts) and overflow markers in
  scientific notation instead of rounding them to 0.

## Angles, temperatures and thermometers

- The rotator records **steps** only. Degrees appear only for files 057–075,
  copied from the legends of `RG4TransportAngleDependence.pdf` and
  `SdH_Angles_RG5.pdf`. The importer checks that `RG6TransAngleDep.pdf`'s step
  legends match the datasheet. No steps-to-degrees formula is applied. Day 2's
  0°–54° steps (230–2700) use a different mounting, so they get no degree labels.
- File 069 is labelled 50° for both samples. The RG4 PDF's legend says 40°,
  but its 6980 rotator steps (247 steps per 5° after 067 = 40° and 068 = 45°),
  the RG5 PDF and every legend in the group's `B-Ga_MagLabSept2026.pxp`
  give 50°. The 40° is treated as a typo and listed under problems.
- Datasheet temperatures are labelled "(log)". They do not match any one
  thermometer channel (e.g. at "3.25" Probe_Cernox reads ≈3.37 and
  Probe_RuOx ≈2.80; at "0.7" ≈0.89 and ≈0.57). Thermometers are left as
  recorded channels.

## Source problems reported in the app

- File 079 is absent from both the folder and the datasheet.
- `Clark_Sept2026.001` has no `.txt` extension and no datasheet row.
- `Clark_Sept2026.078.txt` is empty and its datasheet row is all dashes.
- Four column layouts occur (001–009, 010–043, 044–047, 048–111). A file
  lacking the chosen channel is listed as "not plotted" with the reason.

Reference files (`*.pdf`, `MagLab_IgorAanlysis.pxp`) are listed but not
parsed. The Igor experiment is not imported.
