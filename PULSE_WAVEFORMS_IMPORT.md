# Pulse Waveforms

The `pulsewaveforms` alias opens a dedicated waveform and log viewer.
It contains 176 provided files: 113 LeCroy TRC recordings, 26 Leuven
tables, 29 headerless LCR tables, four ambient logs and four pulse logs.
Four text sources are empty and remain listed/downloadable. The supplied
originals total 2,124,298,063 bytes and contain 1,010,000,226 scope samples
plus 1,450,107 text-table rows.

## Import and storage

```sh
python tools/import_pulse_waveforms.py /path/to/Pulse_Waveforms
```

The importer reads originals without modifying them, records SHA-256
fingerprints, validates binary descriptors and creates a private manifest
plus bounded-size extrema previews in `platform_data`. Dot directories
(including the independent reader's validation environment) are excluded.
The original files and derivatives belong in the existing private data
repository under `Pulse_Waveforms`, not in this public code repository.
Local storage is under `NHMFL_DATA_ROOT` (default `~/Downloads`).

## Scope decoding and scientific limits

All provided recordings use the LECROY_2_3 single-sweep format, 16-bit signed
samples, one segment, no sparsing and a fully valid sample interval. Other
templates, sequence/RIS/multi-array traces, partial validity and truncated
files are rejected rather than interpreted using this time formula.

Coordinates follow the [manufacturer's waveform template and scaling
instructions](https://cdn.teledynelecroy.com/files/manuals/maui-remote-control-and-automation-manual.pdf),
sections on interpreting waveforms and calculating horizontal positions:

```
amplitude[i] = raw_adc[i] * VERTICAL_GAIN - VERTICAL_OFFSET
time[i] = i * HORIZ_INTERVAL + HORIZ_OFFSET, i = 0 ... N-1
```

Axis units come from the recorded VERTUNIT/HORUNIT strings (V and S in these
sources; the scope's S is displayed as s for seconds). The probe attenuation is retained as metadata and is not applied
again. Channel wiring, current/field calibration, waveform-to-log timing
associations and timezone are not supplied; those meanings are not inferred.
Recorded processing codes and trigger clock fields remain visible.

An independent `lecroyparser` 1.4.2 check confirmed each of 113 trace sample
counts, gains, offsets, horizontal intervals and 1,000 voltage samples per
recording, within floating-point precision. That reader constructs an
endpoint-inclusive time grid ending at N*dt; it is not used as the time
authority. Our sample coordinates use the manufacturer's zero-based
(N-1)*dt endpoint instead. Endianness, scaling and exact sample times are
also checked against synthetic regression fixtures.

## Display reduction and full-resolution access

- Overview plots select actual extrema within sequential buckets, retain
  narrow peaks and preserve acquisition order. No uniform-stride subsampling,
  interpolation or smoothing is applied. The UI displays the number of
  plotted points versus source samples so reduced overviews are explicit.
- Users can choose numeric channels and sample/row index windows. Windows
  of at most 4,000 samples/rows plot every point. Larger windows use the
  same extrema selection, and original values remain accessible in the table.
- Full-resolution TRC table pages read only the requested byte range.
  Time and scaled amplitude are returned together with original raw ADC
  codes and absolute sample index. No billion-row DataFrame is allocated.
- Downloads fetch bounded original-byte chunks; each response is under the
  hosted payload limit. The browser reassembles the unchanged original file
  and verifies its SHA-256 when Web Crypto is available.
- Source files are never replaced by their plot previews. All binary
  originals remain intact in private storage.

## Text files and source problems

- Leuven tables explicitly name `Time_s`; the other channel names, including
  `Field`, `PU_tail`, `Pearson`, `Ragowski` and `Ch4`, have no supplied unit
  labels/calibration. The viewer does not silently label `Field` as tesla.
- Headerless LCR tables retain all rows with neutral Column_1/2/3 labels.
  Their first column is not assumed to be seconds, and L/R/C meanings or
  units are not guessed.
- The ambient header repeats a 13-column block nine times while its data
  rows contain at most 13 values. The view uses the validated single block
  and preserves the original header. Its final incomplete row is retained
  with missing trailing fields shown as blank, not zero.
- Pulse logs mix numeric values, source filenames, blank fields and error
  flags. Fields remain typed and selectable where numeric. Extra empty
  trailing separators are ignored for display; original bytes remain intact.
- Pulse logs refer to 11 source paths not included in this supplied folder.
  Those references are flagged. The platform does not reconstruct missing
  recordings or assume trace numbers establish a reliable alignment.

The existing app password and dataset header protect catalog, plot,
full-resolution page and bounded source-download endpoints. Request IDs
resolve through the manifest; arbitrary filesystem paths are not opened.
