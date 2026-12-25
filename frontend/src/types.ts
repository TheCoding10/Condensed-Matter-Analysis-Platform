// Types mirroring the FastAPI response/request shapes in ../api.py

export interface AuthCheckResponse {
  required: boolean
  ok: boolean
}

export interface LoadDatasetResponse {
  kind?: 'project' | 'scan' | 'waveform' | 'run' | 'igor'
  dataset?: string
  count: number
  skipped: number
  filenames: string[]
}

export interface ExperimentsResponse {
  filenames: string[]
}

export interface StandardPlotColumns {
  magnetic_field: string | null
  timestamp: string | null
  temperature: string | null
  angle: string | null
  counter: string | null
  primary_measurement: string | null
}

export interface AutoAnalyzeStructure {
  independent_variable: string | null
  category: string | null
  constant_parameters: string[]
  measurements: string[]
  secondary_sweeps?: string[]
}

export interface ExperimentGuide {
  metadata?: Record<string, string>
  standard_plot_columns: StandardPlotColumns
  auto_analyze_structure: AutoAnalyzeStructure
  preview_columns: string[]
  preview_rows: Record<string, unknown>[]
}

export interface PlotEntry {
  title: string
  url: string | null
}

export interface StandardPlotsResponse {
  plots: PlotEntry[]
}

export interface ConstantParameter {
  parameter: string
  average: number | null
  min: number | null
  max: number | null
  unit: string
}

export interface AutoAnalyzePlot {
  measurement: string
  independent_variable: string
  kind?: 'measurement' | 'oscillation_fft'
  url: string
}

export interface OscillationResult {
  signal: string
  detected: boolean
  dominant_frequency_tesla: number | null
  peak_sharpness: number | null
  peak_concentration: number
  field_window: [number, number]
  sweep_direction: string
}

export interface AutoAnalyzeResponse {
  x_label: string | null
  constant_parameters: ConstantParameter[]
  measurements: string[]
  secondary_sweeps?: string[]
  oscillations?: OscillationResult[]
  plots: AutoAnalyzePlot[]
}

export interface RangeStatistics {
  min: number | null
  max: number | null
  mean: number | null
}

export interface SearchResultSummary {
  filename: string
  score: number
  reason: string
  signal: string
  temperature_range: [number, number] | null
  field_range: [number, number] | null
  signal_to_noise_ratio: number | null
  peak_count: number | null
}

export interface PeakCountEntry {
  filename: string
  peak_count: number
}

export interface SummaryResponse {
  total_experiments: number
  skipped_files: number
  temperature: RangeStatistics
  magnetic_field: RangeStatistics
  detected_oscillation_count: number
  highest_snr: SearchResultSummary[]
  largest_peak_counts: PeakCountEntry[]
}

export interface SearchRequest {
  field_min?: number
  field_max?: number
  temperature_min?: number
  temperature_max?: number
  oscillations: boolean
  peaks_min?: number
  snr: boolean
  top: number
}

export interface SearchResponse {
  results: SearchResultSummary[]
}

export interface ExportResponse {
  content_type?: string
  path: string
  filename?: string
  content?: string
}

export interface DefaultPathResponse {
  path: string
}

export interface DatasetAlias {
  name: string
  label: string
  path: string
}

export interface DatasetAliasesResponse {
  aliases: DatasetAlias[]
}

export interface ApiErrorBody {
  detail: string
}

export interface ProjectCell {
  address: string
  value: string | number | boolean | null
  type: string
  formula?: string | null
  formula_attributes?: Record<string, string>
}

export interface ProjectSheet {
  name: string
  cells: ProjectCell[]
  numeric_count: number
  formula_count: number
}

export interface ProjectChart {
  id: string
  title: string
  x_label: string
  y_label: string
  notes: string
  series: { label: string; x_reference: string; y_reference: string }[]
}

export interface ProjectWorkbook {
  id: string
  source: string
  sha256: string
  category: string
  description: string
  sheets: ProjectSheet[]
  charts: ProjectChart[]
  warnings: string[]
}

export interface ProjectBundle {
  label: string
  notes: string
  workbooks: ProjectWorkbook[]
  source_catalog: { path: string; bytes: number; status: string }[]
}

export interface ScanEntry {
  id: string
  run: string
  filename: string
  data_path: string
  metadata_path: string
  rows: number
  columns: string[]
  suggested_x: string | null
  suggested_y: string | null
  varying_coordinates: string[]
  date: string
  status: string
  data_sha256: string
  metadata_sha256: string
}

export interface ScanManifest {
  label: string
  notes: string
  total_rows: number
  empty_scans: number
  scans: ScanEntry[]
}

export interface ScanDetail {
  scan: ScanEntry
  offset: number
  rows: Record<string, number>[]
  metadata: string
  statistics: { column: string; minimum: number | null; maximum: number | null; distinct_values: number }[]
}

export interface WaveformEntry {
  id: string
  path: string
  bytes: number
  sha256: string
  group: string
  family: string
  format: string
  rows: number
  columns: string[]
  numeric_columns: string[]
  suggested_x: string | null
  suggested_y: string | null
  axis_labels: Record<string, string>
  warnings: string[]
  preview_points: number
  trace?: Record<string, unknown>
  original_header?: string
  references?: { path: string; provided: boolean }[]
}

export interface WaveformManifest {
  label: string
  notes: string
  total_bytes: number
  total_rows: number
  files: WaveformEntry[]
}

export interface WaveformDetail {
  entry: WaveformEntry
  offset: number
  rows: (string | number | null)[][]
}

export interface WaveformPlot extends PlotEntry {
  source_points: number
  display_points: number
  start: number
  stop: number
}

export interface SourceChunk {
  data: string
  offset: number
  next_offset: number
  total_bytes: number
  sha256: string
}

export interface RunLogEntry {
  log_filename: string
  start: string | null
  duration: string | null
  sample: string | null
  field_min: number | null
  field_max: number | null
  steps_min: number | null
  steps_max: number | null
  temperature: number | null
}

export interface RunFile {
  number: string
  filename: string
  source_path: string
  day: number | null
  rows: number
  empty: boolean
  columns: string[]
  sha256: string
  log: RunLogEntry | null
  notes: number[]
  legend_angles: Record<string, number> | null
}

export interface RunBundle {
  label: string
  files: RunFile[]
  notes: { day: number | null; text: string; files: string[] }[]
  tables: { source: string; sheet: string; columns: string[]; rows: (string | number | null)[][]; sha256: string }[]
  references: { name: string; bytes: number; sha256: string; description: string }[]
  legend_sources: string[]
  problems: string[]
}

export interface RunOverlay extends PlotEntry {
  skipped: { file: string; reason: string }[]
  peaks: {
    file: string
    label: string
    dominant_frequency_tesla: number | null
    detected: boolean
    field_window: [number, number]
    resolution_tesla: number
    sweep_direction: string
  }[]
}

export interface IgorTcEntry {
  id: string
  source: string
  name: string
  date_folder: string | null
  sample_hint: string | null
  rows: number
  temperature_range: [number, number] | null
  direction: string
  header_note: string | null
  loaded_by: string[]
  sample_source?: string
  channels?: Record<string, { sample: string | null; conflict: string[] | null; evidence: string[] }>
}

export interface IgorFileEntry {
  id: string
  source: string
  bytes: number
  waves: number
  stored_waves: number
  graphs: number
  plottable_graphs: number
}

export interface IgorFigureEntry {
  id: string
  source: string
  name: string
  preview: boolean
}

export interface IgorManifest {
  label: string
  tc: IgorTcEntry[]
  igor: IgorFileEntry[]
  figures: IgorFigureEntry[]
  excluded: { source: string; reason: string }[]
  problems: string[]
  tc_notes: string
}

export interface IgorWave {
  index: number
  path: string
  name: string
  dtype: string
  shape: number[]
  data_units: string
  x_units: string
  note: string
  stored: boolean
  reason?: string
  range?: [number | null, number | null] | null
}

export interface IgorGraph {
  id: string
  title: string
  traces: { trace: string; y: string; x: string | null }[]
  labels: Record<string, string>
  notes: string[]
  unsupported: string[]
  plottable: boolean
}

export interface IgorFileInfo {
  id: string
  source: string
  waves: IgorWave[]
  graphs: IgorGraph[]
}

export interface IgorWaveValues {
  offset: number
  total: number
  rows: (number | string | null)[][]
  x: number[] | null
  shape: number[]
}
