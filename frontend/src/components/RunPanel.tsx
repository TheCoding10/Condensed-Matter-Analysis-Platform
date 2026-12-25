import { useEffect, useMemo, useState } from 'react'
import { api, toPlotUrl } from '../api'
import type { RunBundle, RunFile, RunOverlay } from '../types'
import { Button, Card, ErrorBanner, SectionTitle, Spinner, Table } from './common'

const selectClass = 'rounded border bg-white p-2 text-slate-900 dark:bg-slate-900 dark:text-slate-100'

// Plottable channels: lock-in/aux voltages, TDO counters and Hall_res.
function isChannel(name: string) {
  return name.endsWith('_V') || name === 'FQ1' || name === 'FQ2' || name === 'Hall_res'
}

function range(low: number | null | undefined, high: number | null | undefined, digits = 2) {
  if (low == null) return '—'
  if (high == null || low === high) return low.toFixed(digits).replace(/\.?0+$/, '')
  return `${low.toFixed(digits).replace(/\.?0+$/, '')} – ${high.toFixed(digits).replace(/\.?0+$/, '')}`
}

interface Preset { label: string; files: string[]; channel?: string; labelBy?: string }

export function RunPanel() {
  const [bundle, setBundle] = useState<RunBundle | null>(null)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<string[]>([])
  const [day, setDay] = useState('')
  const [preferred, setPreferred] = useState<{ channel?: string; labelBy?: string }>({})

  useEffect(() => {
    let active = true
    api.run().then((data) => { if (active) setBundle(data) })
      .catch((err: Error) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [])

  const presets = useMemo<Preset[]>(() => {
    if (!bundle) return []
    const present = new Set(bundle.files.filter((f) => !f.empty).map((f) => f.number))
    const legend = bundle.files.filter((f) => f.legend_angles).map((f) => f.number)
    const fromNotes = bundle.notes
      .filter((note) => note.files.filter((n) => present.has(n)).length >= 2)
      .map((note) => ({ label: `Day ${note.day ?? '?'}: ${note.text}`, files: note.files.filter((n) => present.has(n)) }))
    return [
      ...(legend.length ? [
        { label: 'RG4 angle series, as in RG4TransportAngleDependence.pdf', files: legend, channel: 'LockinRG4_V', labelBy: 'angle' },
        { label: 'RG5 angle series, as in SdH_Angles_RG5.pdf', files: legend, channel: 'LockinRG5_V', labelBy: 'angle' },
        { label: 'RG6 angle series, as in RG6TransAngleDep.pdf', files: legend, channel: 'LockinRG6_V', labelBy: 'steps' },
      ] : []),
      ...fromNotes,
    ]
  }, [bundle])

  if (error) return <ErrorBanner message={error} />
  if (!bundle) return <Spinner label="Loading run log…" />

  const days = [...new Set(bundle.files.map((f) => f.day))].filter((d): d is number => d != null)
  const shown = bundle.files.filter((f) => !day || String(f.day) === day)
  const toggle = (number: string) =>
    setSelected((current) => current.includes(number) ? current.filter((n) => n !== number) : [...current, number])

  return (
    <div className="flex min-w-0 flex-col gap-5">
      <Card>
        <SectionTitle>{bundle.label}</SectionTitle>
        <p className="mt-2 text-sm">
          {bundle.files.length} data files over days {days.join(', ')} · run log from Datasheet.xlsx · notes from the highlights checklist.
          Every file is also available in the Summary, Search and Experiments tabs.
        </p>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">
          Lock-in channels are plotted in µV under their source names. TDO counters (FQ1, FQ2) are plotted as recorded; zero (no lock)
          and overflow readings are left as gaps. Rotator positions are recorded in steps. Degrees appear only where the group's analysis
          plots labelled a file. Temperatures marked "log" come from the datasheet, not from a thermometer channel.
        </p>
        {bundle.problems.length > 0 && <details className="mt-3">
          <summary className="cursor-pointer text-sm font-medium text-amber-800 dark:text-amber-300">{bundle.problems.length} things to know about the source files</summary>
          <ul className="mt-2 list-disc pl-5 text-sm">{bundle.problems.map((p) => <li key={p}>{p}</li>)}</ul>
        </details>}
      </Card>

      <OverlayCard bundle={bundle} selected={selected} preferred={preferred} />

      <Card>
        <SectionTitle>Files</SectionTitle>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <label className="flex min-w-0 max-w-full flex-col gap-1 text-xs">Quick selection
            <select className={`${selectClass} w-full max-w-full truncate`} value="" onChange={(event) => {
              const preset = presets[Number(event.target.value)]
              if (preset) { setSelected(preset.files); setPreferred({ channel: preset.channel, labelBy: preset.labelBy }) }
            }}>
              <option value="">Choose a group of files…</option>
              {presets.map((preset, index) => <option key={preset.label} value={index}>{preset.label} ({preset.files.length})</option>)}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs">Day
            <select className={selectClass} value={day} onChange={(event) => setDay(event.target.value)}>
              <option value="">All days</option>
              {days.map((d) => <option key={d} value={d}>Day {d}</option>)}
            </select>
          </label>
          <Button variant="secondary" onClick={() => setSelected([])} disabled={!selected.length}>Clear selection ({selected.length})</Button>
        </div>
        <div className="mt-3 max-h-[60vh] overflow-auto">
          <Table columns={['', 'File', 'Day', 'Sample (log)', 'Start (log)', 'Duration', 'Field (T)', 'Steps', 'Temp. (log, K)', 'Rows', 'Notes']}>
            {shown.map((file) => <FileRow key={file.number} file={file} bundle={bundle} checked={selected.includes(file.number)} onToggle={() => toggle(file.number)} />)}
          </Table>
        </div>
      </Card>

      <NotesCard bundle={bundle} />
    </div>
  )
}

function FileRow({ file, bundle, checked, onToggle }: { file: RunFile; bundle: RunBundle; checked: boolean; onToggle: () => void }) {
  const log = file.log
  const angles = file.legend_angles ? Object.entries(file.legend_angles).map(([s, a]) => `${s} ${a}°`).join(', ') : ''
  return (
    <tr className={file.empty ? 'opacity-50' : ''}>
      <td className="p-2"><input type="checkbox" aria-label={`Select file ${file.number}`} checked={checked} disabled={file.empty} onChange={onToggle} /></td>
      <td className="whitespace-nowrap p-2 font-mono text-xs">{file.number}</td>
      <td className="p-2 text-xs">{file.day ?? '—'}</td>
      <td className="whitespace-nowrap p-2 text-xs">{log?.sample ?? '—'}</td>
      <td className="whitespace-nowrap p-2 text-xs">{log?.start ?? '—'}</td>
      <td className="whitespace-nowrap p-2 text-xs">{log?.duration ?? '—'}</td>
      <td className="whitespace-nowrap p-2 text-xs">{range(log?.field_min, log?.field_max)}</td>
      <td className="whitespace-nowrap p-2 text-xs">{range(log?.steps_min, log?.steps_max, 0)}{angles && <span className="block text-slate-500">legend: {angles}</span>}</td>
      <td className="p-2 text-xs">{log?.temperature ?? '—'}</td>
      <td className="p-2 text-xs">{file.empty ? 'empty' : file.rows.toLocaleString()}</td>
      <td className="min-w-[14rem] p-2 text-xs">{file.notes.map((i) => bundle.notes[i].text).join(' · ') || ''}</td>
    </tr>
  )
}

function OverlayCard({ bundle, selected, preferred }: { bundle: RunBundle; selected: string[]; preferred: { channel?: string; labelBy?: string } }) {
  const files = bundle.files.filter((f) => selected.includes(f.number))
  const channels = useMemo(() => {
    const counts = new Map<string, number>()
    files.forEach((f) => f.columns.filter(isChannel).forEach((c) => counts.set(c, (counts.get(c) ?? 0) + 1)))
    return [...counts.entries()]
  }, [files])
  const [channel, setChannel] = useState('')
  const [x, setX] = useState('Field')
  const [labelBy, setLabelBy] = useState('file')
  const [offset, setOffset] = useState('0')
  const [fft, setFft] = useState(false)
  const [minField, setMinField] = useState('')
  const [maxField, setMaxField] = useState('')
  const [maxFrequency, setMaxFrequency] = useState('1000')
  const [result, setResult] = useState<RunOverlay | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (preferred.channel) setChannel(preferred.channel)
    if (preferred.labelBy) setLabelBy(preferred.labelBy)
  }, [preferred])
  const activeChannel = channels.some(([c]) => c === channel) ? channel : channels[0]?.[0] ?? ''

  async function plot() {
    setLoading(true); setError(''); setResult(null)
    try {
      const params: Record<string, string> = {
        files: selected.join(','), channel: activeChannel, x, label_by: labelBy,
        offset: String(Number(offset) || 0), fft: String(fft),
      }
      if (fft && minField) params.min_field = minField
      if (fft && maxField) params.max_field = maxField
      if (fft && Number(maxFrequency) > 0) params.max_frequency = maxFrequency
      setResult(await api.runOverlay(params))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Plot failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <Card>
      <SectionTitle>Overlay plot</SectionTitle>
      <p className="mt-2 text-sm">
        Select files below (or pick a quick selection), choose a sample channel and plot them together.
        {selected.length > 0 ? ` ${selected.length} selected: ${selected.join(', ')}.` : ' No files selected yet.'}
      </p>
      <div className="my-3 flex flex-wrap items-end gap-3">
        <label className="flex min-w-0 max-w-full flex-col gap-1 text-xs">Channel
          <select className={selectClass} value={activeChannel} onChange={(event) => setChannel(event.target.value)} disabled={!channels.length}>
            {!channels.length && <option value="">Select files first</option>}
            {channels.map(([c, n]) => <option key={c} value={c}>{c}{n < files.length ? ` (in ${n} of ${files.length})` : ''}</option>)}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs">X axis
          <select className={selectClass} value={fft ? 'Field' : x} disabled={fft} onChange={(event) => setX(event.target.value)}>
            <option value="Field">Magnetic field</option><option value="Steps">Rotator steps</option><option value="Timestamp">Time</option>
          </select>
        </label>
        <label className="flex min-w-0 max-w-full flex-col gap-1 text-xs">Legend
          <select className={`${selectClass} max-w-full`} value={labelBy} onChange={(event) => setLabelBy(event.target.value)}>
            <option value="file">File number</option><option value="angle">Angle (analysis legends), else steps</option>
            <option value="steps">Rotator steps</option><option value="temperature">Temperature (log)</option>
          </select>
        </label>
        {!fft && <label className="flex flex-col gap-1 text-xs">Offset between curves
          <input className={`${selectClass} w-28`} type="number" value={offset} onChange={(event) => setOffset(event.target.value)} />
        </label>}
        <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={fft} onChange={(event) => setFft(event.target.checked)} />FFT (vs 1/B)</label>
        {fft && <>
          <label className="flex flex-col gap-1 text-xs">From field (T)
            <input className={`${selectClass} w-24`} type="number" placeholder="auto" value={minField} onChange={(event) => setMinField(event.target.value)} />
          </label>
          <label className="flex flex-col gap-1 text-xs">To field (T)
            <input className={`${selectClass} w-24`} type="number" placeholder="max" value={maxField} onChange={(event) => setMaxField(event.target.value)} />
          </label>
          <label className="flex flex-col gap-1 text-xs">Show up to (T)
            <input className={`${selectClass} w-24`} type="number" value={maxFrequency} onChange={(event) => setMaxFrequency(event.target.value)} />
          </label>
        </>}
        <Button onClick={() => { void plot() }} disabled={loading || !selected.length || !activeChannel}>Plot</Button>
      </div>
      {fft && <p className="mb-2 text-xs text-slate-500">
        Each sweep: one sweep direction inside the field window, converted to 1/B, interpolated evenly, order-5 polynomial background
        removed, Hann window, FFT (the same steps as the platform's other oscillation analysis). Default window: top third of the sweep.
        A wider field window gives finer frequency resolution (see the table); the strongest peak is reported, not physically assigned.
      </p>}
      {offset !== '0' && !fft && <p className="mb-2 text-xs text-slate-500">Offsets shift curves for readability only. The first selected file is drawn on top; read values from an offset of 0.</p>}
      {error && <ErrorBanner message={error} />}
      {loading && <Spinner label="Plotting… (files are fetched the first time they are used)" />}
      {result && <>
        <img src={toPlotUrl(result.url) ?? ''} alt={`Overlay of ${activeChannel} for files ${selected.join(', ')}`} className="w-full rounded bg-white" />
        {result.skipped.length > 0 && <div className="mt-2 text-sm text-amber-800 dark:text-amber-300">
          Not plotted: {result.skipped.map((s) => `${s.file} (${s.reason})`).join('; ')}
        </div>}
        {result.peaks.length > 0 && <Table columns={['File', 'Strongest peak (T)', 'Resolution (T)', 'Passes detection test', 'Field window (T)', 'Sweep']}>
          {result.peaks.map((p) => <tr key={p.file}>
            <td className="p-2 text-xs">{p.label}</td>
            <td className={`p-2 text-xs ${p.detected ? '' : 'text-slate-500'}`}>{p.dominant_frequency_tesla?.toFixed(1) ?? '—'}{p.dominant_frequency_tesla != null && !p.detected && ' (not significant)'}</td>
            <td className="p-2 text-xs">±{(p.resolution_tesla / 2).toFixed(0)}</td>
            <td className="p-2 text-xs">{p.detected ? 'yes' : 'no'}</td>
            <td className="p-2 text-xs">{p.field_window.map((v) => v.toFixed(2)).join(' – ')}</td>
            <td className="p-2 text-xs">{p.sweep_direction}</td>
          </tr>)}
        </Table>}
      </>}
    </Card>
  )
}

function NotesCard({ bundle }: { bundle: RunBundle }) {
  const [plots, setPlots] = useState<Record<number, string>>({})
  const [error, setError] = useState('')
  return (
    <Card>
      <SectionTitle>Run notes and reference files</SectionTitle>
      <ul className="mt-3 flex flex-col gap-1 text-sm">
        {bundle.notes.map((note, index) => <li key={index} className={note.day == null ? '' : 'pl-3'}>
          {note.day != null && <span className="mr-2 text-xs text-slate-500">Day {note.day}</span>}{note.text}
        </li>)}
      </ul>
      <h3 className="mt-5 font-medium">Reference files (kept in the run folder)</h3>
      <ul className="mt-2 list-disc pl-5 text-sm">
        {bundle.references.map((r) => <li key={r.name}><span className="font-mono text-xs">{r.name}</span>: {r.description}</li>)}
      </ul>
      {bundle.tables.map((table, index) => <div key={table.source} className="mt-5">
        <h3 className="font-medium">{table.source}</h3>
        <p className="text-xs text-slate-500">Column names as in the sheet ({table.columns.join(', ')}); units are not given there.</p>
        <Button variant="secondary" onClick={() => {
          api.runTablePlot(index).then((r) => setPlots((p) => ({ ...p, [index]: toPlotUrl(r.url) ?? '' })))
            .catch((err: Error) => setError(err.message))
        }}>Plot {table.columns[1]} vs {table.columns[0]}</Button>
        {plots[index] && <img src={plots[index]} alt={`${table.source} plot`} className="mt-2 w-full max-w-2xl rounded bg-white" />}
        <details className="mt-2"><summary className="cursor-pointer text-sm">Table ({table.rows.length} rows)</summary>
          <Table columns={table.columns}>{table.rows.map((row, i) => <tr key={i}>{row.map((v, j) => <td key={j} className="p-2 text-xs">{v ?? ''}</td>)}</tr>)}</Table>
        </details>
      </div>)}
      {error && <ErrorBanner message={error} />}
    </Card>
  )
}
