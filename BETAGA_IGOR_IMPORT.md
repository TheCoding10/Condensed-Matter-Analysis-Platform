# β-Ga Igor analysis (IgorAnalysis zip, part 3)

Source: `IgorAnalysis-20261225T093931Z-1-003.zip`, the third part of a Google
Drive download. Only this part was provided, so parts 1 and 2 are not here.
It was extracted with Python's `zipfile`, because one folder name
(β-Ga_TcMeasurements) is not valid UTF-8 and `unzip` skipped 35 files.
That folder is stored as `BetaGa_TcMeasurements`. All 78 files were
recovered.

Build:

```
python -I tools/import_igor_bundle.py ~/Downloads/BetaGaIgorAnalysis/IgorAnalysis \
    ~/Downloads/BetaGaIgorAnalysis/platform_data      # needs igor2 + numpy
```

Hosted copy: private HF dataset `thecoder105/nhmfl-data`, under
`BetaGaIgorAnalysis/platform_data/`. Files are read by exact path, so nested
folders work here; nothing is listed. Dataset alias: `betaga`, kind `igor`.

## What the panel shows

**Tc sweeps.** There are 41 ambient-logger files (`AhadAmbient*`). They come
from the day folders 241015–241105 and from zips nested inside them. Each
logger header repeats `Points Time_unix Time_min Therm_R Temp_K Freq 1
Freq 2 Volt 1 Volt 2` three times across the line; data rows have 9 values.
The original files are stored byte for byte. Plot any channel against Temp_K
or time.

- The logger files state no units. Freq 1 and Freq 2 are TDO frequency
  readings (about 0.8 million to 126 million as recorded). The group's Igor
  graphs divide them by 10⁶ and label the axis MHz; the platform does the
  same and says so on the axis.
- Which sample each Freq channel measured is taken from the Igor files by
  matching values: an Igor wave holding the same numbers (identical, or
  rounded to 3–6 significant figures after going through a spreadsheet)
  under a sample name or legend. Result: 6C/6D files have Freq 1 = 6D and
  Freq 2 = 6C (five files, including the unnamed 241105 `AhadAmbient.001`);
  #1/#3 files have Freq 1 = #1 (eight files) and Freq 2 = #3 where a legend
  names that copy (two files).
- Red/blue TDO coil names appear only for 241016 `AhadAmbient.6a/6b` and
  241017 `AhadAmbient.017_6d6c_upSwp`, which Igor loaded but which are not
  in this zip (no file here holds their values). So no coil colour is given.
- Therm_R is the thermometer reading. The group's Igor waves name it
  Resistance6a6b etc., but no unit is stated, so it is shown as recorded.
- "Path" describes how temperature moved, e.g. "Cooled, then warmed"
  (moves under 0.5 K are ignored). Most UpDown and SlowCool files do both.
- Volt 1 and Volt 2 have no stated meaning or unit, so they are shown as
  recorded.
- Samples (6a/6b, 6C/6D, #1/#3) are shown where the file name says them or
  where matching Igor values name them.
- "Used in" lists Igor files whose history loads that exact day-folder file.

**Igor files.** There are 13 `.pxp` experiments, read with igor2.

- Every numeric wave is saved as `.npy` with its exact dtype and values,
  plus Igor's x scaling, units and wave note. Text waves are listed but not
  stored.
- Graph windows are redrawn from Igor's recreation macros: traces, x waves,
  `SetDataFolder` folders, offsets, colours, line/marker mode, right axis,
  prescale, labels, `SetAxis` ranges and log axes. Fonts, text boxes and
  layout are simplified, and text-box and legend wording is listed under
  the plot.
- 462 of 466 graphs draw. The four that don't (each reason is shown):
  - two reference `PU_osc50304`/`field_osc50304`, which are not in the file;
  - two pair an x wave whose length differs from the y wave's.
- Image layers (2) and embedded sub-graphs (11) are listed as not drawn.
- Traces over 40,000 points (the six 10-million-point raw pulses) are drawn
  as a min/max outline per bucket, which keeps every peak. The values table
  pages through every point.
- The Igor command history and procedure code are viewable.
- The two different files named `B-Ga_PerpSwp_Winter2025-2.pxp` (581 MB at
  top level, 576 MB in `B-Ga_and_K-Br_250128`) are both kept.

**Figures.** There are 34 PDF/PNG exports, including the PDFs inside
`B-Ga_Winter2025.zip`. Each has a PNG preview made with `sips`. All
included PDFs are a single page. Identical copies are listed once.

**Left off.** The APS folder (talk, abstract, speaker-portal and planion
pages), a `~$` lock file, a `.mov` video, `B_Ga_TcSlides.pptx` and
`B-Ga_ProcedureMacros.ipf` (code) are left off. They are listed in the panel.

## Problems found in the sources

- `241016/AhadAmbient.002_6a_DownSwp` has a stray backtick before `Points`
  in its header. It is read anyway and the stray character is noted.
- Duplicates (same bytes, listed once):
  - three #1/#3 Tc files that also appear inside `Tc measurements #1 #3.zip`;
  - one 6C&6D file that also appears inside `1104&1105.zip`;
  - two PDFs that also appear inside `B-Ga_Winter2025.zip`;
  - `Images/B-Ga_new_TmpSwp_2.pdf`.
- Zip member names stored without the UTF-8 flag are decoded back to UTF-8,
  e.g. `SdH oscillations of β″-Ga T = 0.5K.pxp`.

## Effect on MagLab September 2026

In `B-Ga_MagLabSept2026.pxp`, every RG5 legend labels file 069 as 50°. Its
6980 rotator steps also fit 50°, at 247 steps per 5° after 067 = 40° and
068 = 45°. The Sept 2026 run log now uses 50° for both samples. The RG4
PDF's "40°" is listed as a problem (see `MAGLAB_SEPT2026_IMPORT.md`).
