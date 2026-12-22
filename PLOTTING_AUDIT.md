# Plotting audit

The standard frequency plot uses magnetic field on X and the measured
frequency/counter on Y. The dashboard and CLI now share the same plot
definitions; previously the dashboard separately specified the reversed axes.

| Plot | X | Y |
| --- | --- | --- |
| Standard signal | Magnetic field (T) | Counter / FQ1 / FQ2 |
| Standard field/temperature diagnostic | Selected thermometer (K) | Magnetic field (T) |
| Standard field/time diagnostic | Time (s) | Magnetic field (T) |
| Automatic measurement | Detected swept field, angle, steps, temperature; otherwise time | Measured frequency signal |
| Quantum oscillation residual | Inverse field (1/T) | Background-subtracted signal |
| Quantum oscillation spectrum | Oscillation frequency (T) | FFT power |

The time diagnostic previously had a reversed title; its coordinates were
already correct. The field/temperature diagnostic's coordinates were also
correct and were retained. These diagnostics describe the recorded controls;
they are not frequency-response plots or superconducting phase boundaries.

Other corrections:

- Standard plots now use the same non-mutating invalid-reading filter as
  automatic analysis: instrument overflow markers and zero-frequency dropouts
  become gaps instead of distorting the axes. Valid zero field/angle values
  are retained. Raw data files are not modified.
- Standard measurement detection excludes thermometers, thermometer
  resistance, and rotator steps from its fallback sample signals.
- Thermometer support includes `SmpCrnx_T` and `DR_temp`. Cernox resistance
  is labeled in ohms rather than kelvin.

## Validation

Coordinate checks were run against every successfully loaded experiment in
the two available local datasets. Actual matplotlib line coordinates were
compared against the expected cleaned source columns, without writing every
figure image. Representative PNGs were also generated locally.

| Dataset | Experiments | Standard plots | Automatic measurement plots | FFT figures |
| --- | ---: | ---: | ---: | ---: |
| NHMFL March 2020 | 371 | 1,113 | 371 | 179 |
| Tallahassee June 2022 | 145 | 435 | 232 | 113 |
| Total | 516 | 1,548 | 603 | 292 |

Invalid readings occurred in 73 loaded files. Four 2022 files had no varying
frequency signal after cleaning, so automatic analysis correctly produced no
measurement plot: `Clark_SCM4.018.txt`, `Clark_SCM4.019.txt`,
`Clark_SCM4.087.txt`, and `ETCuNCS.001.txt`.

Regression tests cover CLI and dashboard axes, field/angle/temperature/time
selection, rejection of a one-off angle jump as a sweep, invalid readings,
thermometer handling, and FFT axes. A synthetic 600 T oscillation checks the
FFT frequency scale to within one window resolution. Run:

```bash
python -m unittest discover -s tests -v
```

## Interpretation limits

Standard plots always show the same diagnostic pairs. If field was held
constant, frequency-versus-field may look tangled because X is only field
noise; use automatic analysis to plot against the changing control instead.
An automatic sweep is inferred from numerical thresholds, not verified
against laboratory run notes. Multiple changing controls and temperature
drift can require manual interpretation.

These checks verify plotting coordinates and labels, not instrument
calibration, raw-data accuracy, or the physical interpretation of transitions.
Frequency signals retain their recorded values; their instrument units are
not guessed. Existing PNGs must be regenerated, and a running backend must
load the updated code to show the corrections.
