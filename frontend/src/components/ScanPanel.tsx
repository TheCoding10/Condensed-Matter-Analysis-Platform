import { useEffect, useState } from 'react'
import { api, saveExport, toPlotUrl } from '../api'
import type { ScanDetail, ScanEntry, ScanManifest } from '../types'
import { Button, Card, EmptyState, ErrorBanner, SectionTitle, Spinner, Table } from './common'

export function ScanPanel() {
  const [manifest, setManifest] = useState<ScanManifest | null>(null)
  const [selected, setSelected] = useState('')
  const [query, setQuery] = useState('')
  const [run, setRun] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    api.scans().then((data) => {
      if (active) { setManifest(data); setSelected((data.scans.find((scan) => scan.rows > 0) ?? data.scans[0])?.id ?? '') }
    }).catch((err: Error) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [])
  if (error) return <ErrorBanner message={error} />
  if (!manifest) return <Spinner label="Loading scan catalog…" />
  const filtered = manifest.scans.filter((scan) => (!run || scan.run === run) && `${scan.run}/${scan.filename} ${scan.date} ${scan.columns.join(' ')} ${scan.status}`.toLowerCase().includes(query.toLowerCase()))
  const scan = manifest.scans.find((entry) => entry.id === selected)
  return (
    <div className="flex flex-col gap-5">
      <Card>
        <SectionTitle>{manifest.label}</SectionTitle>
        <p className="mt-2 text-sm">{manifest.scans.length} scans · {manifest.total_rows.toLocaleString()} recorded rows · {manifest.empty_scans} scans without points</p>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{manifest.notes}</p>
      </Card>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[240px_minmax(0,1fr)]">
        <Card className="flex max-h-72 flex-col gap-3 lg:max-h-[75vh]">
          <input aria-label="Find scans" placeholder="Find scan, date or channel…" value={query} onChange={(event) => setQuery(event.target.value)} className="rounded border bg-transparent p-2 text-sm" />
          <label className="flex items-center gap-2 text-sm">Run
            <select value={run} onChange={(event) => setRun(event.target.value)} className="rounded border bg-white p-2 text-slate-900 dark:bg-slate-900 dark:text-slate-100">
              <option value="">All</option>
              {[...new Set(manifest.scans.map((entry) => entry.run))].map((value) => <option key={value}>{value}</option>)}
            </select>
          </label>
          <p className="text-xs text-slate-500">{filtered.length} matching scans</p>
          <ul className="flex flex-col gap-1 overflow-y-auto">
            {filtered.map((entry) => <li key={entry.id}><button onClick={() => setSelected(entry.id)} className={`w-full rounded px-2 py-2 text-left text-xs ${entry.id === selected ? 'bg-indigo-600 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}>
              <span className="font-mono">{entry.run}/{entry.filename}</span> · {entry.rows.toLocaleString()} rows
              {entry.rows === 0 && <span className="block">No recorded points</span>}
            </button></li>)}
          </ul>
        </Card>
        {scan ? <ScanView key={scan.id} scan={scan} /> : <EmptyState message="Select a scan." />}
      </div>
    </div>
  )
}

function ScanView({ scan }: { scan: ScanEntry }) {
  const [detail, setDetail] = useState<ScanDetail | null>(null)
  const [offset, setOffset] = useState(0)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [notice, setNotice] = useState('')
  useEffect(() => {
    let active = true
    setLoading(true); setError('')
    api.scan(scan.id, offset).then((result) => { if (active) setDetail(result) })
      .catch((err: Error) => { if (active) setError(err.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [scan.id, offset])
  async function download(metadata: boolean) {
    try { setNotice(saveExport(await api.exportScan(scan.id, metadata))) }
    catch (err) { setNotice(err instanceof Error ? err.message : 'Download failed') }
  }
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <Card>
        <SectionTitle>Run {scan.run} · Scan {scan.filename}</SectionTitle>
        <p className="mt-2 text-sm">{scan.date} · {scan.rows.toLocaleString()} points · {scan.columns.length} recorded columns</p>
        <p className="mt-2 font-mono text-xs">Source: {scan.data_path}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <Button variant="secondary" onClick={() => { void download(false) }}>Download original table</Button>
          <Button variant="secondary" onClick={() => { void download(true) }}>Download metadata</Button>
        </div>
        {notice && <p className="mt-2 text-sm" role="status">{notice}</p>}
      </Card>
      {scan.rows > 0 ? <ScanPlot scan={scan} /> : <EmptyState message="This scan contains a header but no measurement points. Its recorded columns and metadata remain available; no plot is fabricated." />}
      <Card>
        <SectionTitle>Recorded data</SectionTitle>
        {error ? <ErrorBanner message={error} /> : loading ? <Spinner label="Loading rows…" /> : detail && <>
          <p className="my-2 text-xs text-slate-500">All source columns are included. Scroll horizontally to inspect the remaining channels. Values and zeros are preserved in acquisition order.</p>
          <Table columns={['Point', ...scan.columns]}>
            {detail.rows.map((row, index) => <tr key={offset + index}>
              <td className="p-2 text-xs text-slate-500">{offset + index + 1}</td>
              {scan.columns.map((column) => <td key={column} className="whitespace-nowrap p-2 font-mono text-xs">{row[column]}</td>)}
            </tr>)}
          </Table>
        </>}
        <div className="mt-3 flex items-center gap-3">
          <Button variant="secondary" disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - 100))}>Previous</Button>
          <span className="text-xs">{scan.rows ? `${offset + 1}–${Math.min(offset + 100, scan.rows)} of ${scan.rows}` : '0 recorded points'}</span>
          <Button variant="secondary" disabled={offset + 100 >= scan.rows || loading} onClick={() => setOffset(offset + 100)}>Next</Button>
        </div>
      </Card>
      {detail && <Card>
        <details>
          <summary className="cursor-pointer font-medium">Channel ranges and metadata</summary>
          <Table columns={['Column', 'Minimum', 'Maximum', 'Distinct values']}>
            {detail.statistics.map((stat) => <tr key={stat.column}><td className="p-2 text-xs">{stat.column}</td><td className="p-2 text-xs">{stat.minimum ?? '—'}</td><td className="p-2 text-xs">{stat.maximum ?? '—'}</td><td className="p-2 text-xs">{stat.distinct_values}</td></tr>)}
          </Table>
          <p className="mt-4 text-sm">Original metadata ({scan.metadata_path}). Setpoints and recorded sensor values are kept separate.</p>
          <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap break-all text-xs">{detail.metadata}</pre>
          <p className="mt-3 break-all font-mono text-xs">Table SHA-256: {scan.data_sha256}<br />Metadata SHA-256: {scan.metadata_sha256}</p>
        </details>
      </Card>}
    </div>
  )
}

function ScanPlot({ scan }: { scan: ScanEntry }) {
  const [x, setX] = useState(scan.suggested_x ?? scan.columns[0] ?? '')
  const [y, setY] = useState(scan.suggested_y ?? scan.columns[1] ?? '')
  const [color, setColor] = useState('')
  const [mode, setMode] = useState('line')
  const [revision, setRevision] = useState(0)
  const [url, setUrl] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [selection, setSelection] = useState({ x, y, color, mode })
  useEffect(() => {
    let active = true
    setLoading(true); setError(''); setUrl(null)
    api.scanPlot(scan.id, selection.x, selection.y, selection.color, selection.mode)
      .then((result) => { if (active) setUrl(toPlotUrl(result.url)) })
      .catch((err: Error) => { if (active) setError(err.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [scan.id, selection, revision])
  return (
    <Card>
      <SectionTitle>Plot recorded channels</SectionTitle>
      <p className="mt-2 text-sm">Suggested axes use variation in the source columns; they are not a recovered scan command. Choose any recorded channels. Labels retain source names where physical units are not documented.</p>
      {scan.varying_coordinates.length > 1 && <p className="mt-2 text-sm text-amber-800 dark:text-amber-300">Several coordinates vary. A line plot is a projection in acquisition order. For a spatial view, select two coordinate axes and color by a detector channel; points are shown without interpolation.</p>}
      <div className="my-3 flex flex-wrap items-end gap-3">
        {([['X axis', x, setX], ['Y axis', y, setY], ['Color by (optional)', color, setColor]] as const).map(([label, value, setter]) => <label key={label} className="flex flex-col gap-1 text-xs">{label}
          <select value={value} onChange={(event) => setter(event.target.value)} className="rounded border bg-white p-2 text-slate-900 dark:bg-slate-900 dark:text-slate-100">
            {label === 'Color by (optional)' && <option value="">None</option>}
            {scan.columns.map((column) => <option key={column}>{column}</option>)}
          </select>
        </label>)}
        <label className="flex flex-col gap-1 text-xs">Style
          <select value={mode} onChange={(event) => setMode(event.target.value)} disabled={!!color} className="rounded border bg-white p-2 text-slate-900 dark:bg-slate-900 dark:text-slate-100">
            <option value="line">Line in acquisition order</option><option value="scatter">Points</option>
          </select>
        </label>
        <Button onClick={() => { setSelection({ x, y, color, mode }); setRevision((value) => value + 1) }} disabled={loading}>Update plot</Button>
      </div>
      {error ? <ErrorBanner message={error} /> : loading ? <Spinner label="Rendering scan plot…" /> : url && <img src={url} alt={`Run ${scan.run} scan ${scan.filename}: ${selection.y} versus ${selection.x}`} onError={() => setError('The plot image could not be displayed. Use Update plot to retry.')} className="w-full rounded bg-white" />}
      <p className="mt-2 text-xs text-slate-500">All {scan.rows.toLocaleString()} points are used. No normalization, background subtraction, field conversion or frequency analysis is applied.</p>
    </Card>
  )
}
