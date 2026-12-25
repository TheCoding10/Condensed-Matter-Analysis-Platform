import { useEffect, useState } from 'react'
import { api, toPlotUrl } from '../api'
import type { WaveformDetail, WaveformEntry, WaveformManifest, WaveformPlot } from '../types'
import { Button, Card, EmptyState, ErrorBanner, SectionTitle, Spinner, Table } from './common'

export function WaveformPanel() {
  const [catalog, setCatalog] = useState<WaveformManifest | null>(null)
  const [selected, setSelected] = useState('')
  const [query, setQuery] = useState('')
  const [family, setFamily] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    api.waveforms().then((data) => {
      if (active) { setCatalog(data); setSelected((data.files.find((entry) => entry.format === 'trc' && entry.rows > 0) ?? data.files[0])?.id ?? '') }
    }).catch((err: Error) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [])
  if (error) return <ErrorBanner message={error} />
  if (!catalog) return <Spinner label="Loading waveform catalog…" />
  const files = catalog.files.filter((entry) => (!family || entry.family === family) && entry.path.toLowerCase().includes(query.toLowerCase()))
  const entry = catalog.files.find((item) => item.id === selected)
  return (
    <div className="flex flex-col gap-5">
      <Card>
        <SectionTitle>{catalog.label}</SectionTitle>
        <p className="mt-2 text-sm">{catalog.files.length} recordings/logs · {(catalog.total_bytes / 1e9).toFixed(2)} GB of original files · {catalog.total_rows.toLocaleString()} samples/table rows</p>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{catalog.notes}</p>
      </Card>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[260px_minmax(0,1fr)]">
        <Card className="flex max-h-72 flex-col gap-3 lg:max-h-[75vh]">
          <input aria-label="Find recordings" placeholder="Find folder or filename…" value={query} onChange={(event) => setQuery(event.target.value)} className="rounded border bg-transparent p-2 text-sm" />
          <label className="flex flex-col gap-1 text-xs">Recording type
            <select value={family} onChange={(event) => setFamily(event.target.value)} className="rounded border bg-white p-2 text-slate-900 dark:bg-slate-900 dark:text-slate-100">
              <option value="">All</option>{[...new Set(catalog.files.map((item) => item.family))].map((name) => <option key={name}>{name}</option>)}
            </select>
          </label>
          <p className="text-xs text-slate-500">{files.length} matching files</p>
          <ul className="flex flex-col gap-1 overflow-y-auto">
            {files.map((item) => <li key={item.id}><button onClick={() => setSelected(item.id)} className={`w-full break-all rounded p-2 text-left text-xs ${item.id === selected ? 'bg-indigo-600 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}>
              <span className="font-mono">{item.path}</span><span className="block">{item.rows ? `${item.rows.toLocaleString()} samples/rows` : 'Empty source file'}</span>
            </button></li>)}
          </ul>
        </Card>
        {entry && <Recording key={entry.id} entry={entry} />}
      </div>
    </div>
  )
}

function Recording({ entry }: { entry: WaveformEntry }) {
  const [offset, setOffset] = useState(0)
  const [jump, setJump] = useState('0')
  const [detail, setDetail] = useState<WaveformDetail | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [downloading, setDownloading] = useState(false)
  const [status, setStatus] = useState('')
  useEffect(() => {
    let active = true
    setLoading(true); setError('')
    api.waveform(entry.id, offset).then((data) => { if (active) setDetail(data) })
      .catch((err: Error) => { if (active) setError(err.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [entry.id, offset])
  async function download() {
    setDownloading(true); setStatus('Starting original-file download…')
    try {
      const parts: BlobPart[] = []
      let next = 0
      do {
        const chunk = await api.waveformChunk(entry.id, next)
        if (chunk.offset !== next || chunk.total_bytes !== entry.bytes || chunk.sha256 !== entry.sha256) throw new Error('Source download metadata mismatch')
        const binary = atob(chunk.data)
        const buffer = new ArrayBuffer(binary.length)
        const values = new Uint8Array(buffer)
        for (let i = 0; i < binary.length; i++) values[i] = binary.charCodeAt(i)
        parts.push(buffer)
        if (chunk.next_offset <= next && entry.bytes > 0) throw new Error('Source download stopped before completion')
        next = chunk.next_offset
        setStatus(`Downloading original file: ${entry.bytes ? Math.round(100 * next / entry.bytes) : 100}%`)
      } while (next < entry.bytes)
      const blob = new Blob(parts, { type: 'application/octet-stream' })
      if (globalThis.crypto?.subtle) {
        const hash = await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())
        const actual = [...new Uint8Array(hash)].map((byte) => byte.toString(16).padStart(2, '0')).join('')
        if (actual !== entry.sha256) throw new Error('Original-file checksum mismatch; download cancelled')
      }
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a'); link.href = url; link.download = entry.path.replaceAll('/', '_'); link.click(); URL.revokeObjectURL(url)
      setStatus('Original file downloaded.')
    } catch (err) { setStatus(err instanceof Error ? err.message : 'Download failed') }
    finally { setDownloading(false) }
  }
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <Card>
        <SectionTitle>{entry.path}</SectionTitle>
        <p className="mt-2 text-sm">{entry.family} · {entry.rows.toLocaleString()} samples/rows · {(entry.bytes / 1e6).toFixed(2)} MB</p>
        {entry.warnings.map((warning) => <p key={warning} className="mt-2 text-sm text-amber-800 dark:text-amber-300">{warning}</p>)}
        <div className="mt-3"><Button variant="secondary" onClick={() => { void download() }} disabled={downloading}>Download original file ({(entry.bytes / 1e6).toFixed(2)} MB)</Button></div>
        {status && <p className="mt-2 text-sm" role="status">{status}</p>}
      </Card>
      {entry.rows && entry.numeric_columns.length > 1 ? <RecordingPlot entry={entry} /> : <EmptyState message="No plottable samples in this source file. It remains listed and downloadable." />}
      <Card>
        <SectionTitle>Original samples and recorded values</SectionTitle>
        <p className="my-2 text-xs text-slate-500">This table uses original sample positions, not the reduced plotting overview. Indices are zero-based. Missing source fields are shown as blank.</p>
        <div className="mb-3 flex flex-wrap items-end gap-2">
          <label className="flex flex-col gap-1 text-xs">Start at sample/row index
            <input type="number" min="0" max={Math.max(0, entry.rows-1)} value={jump} onChange={(event) => setJump(event.target.value)} className="rounded border bg-transparent p-2" />
          </label>
          <Button variant="secondary" disabled={loading || !entry.rows} onClick={() => setOffset(Math.max(0, Math.min(Math.trunc(Number(jump) || 0), entry.rows-1)))}>Go to index</Button>
        </div>
        {error ? <ErrorBanner message={error} /> : loading ? <Spinner label="Reading original samples…" /> : detail && <Table columns={['Row index', ...entry.columns]}>
          {detail.rows.map((row, index) => <tr key={offset+index}><td className="p-2 text-xs text-slate-500">{offset+index}</td>{row.map((value, column) => <td key={column} className="max-w-sm whitespace-nowrap p-2 font-mono text-xs">{value === null ? '—' : value}</td>)}</tr>)}
        </Table>}
        <div className="mt-3 flex items-center gap-3">
          <Button variant="secondary" disabled={!offset || loading} onClick={() => setOffset(Math.max(0, offset-100))}>Previous</Button>
          <span className="text-xs">{entry.rows ? `${offset.toLocaleString()}–${Math.min(offset+99, entry.rows-1).toLocaleString()} of ${entry.rows.toLocaleString()}` : '0 rows'}</span>
          <Button variant="secondary" disabled={offset+100 >= entry.rows || loading} onClick={() => setOffset(offset+100)}>Next</Button>
        </div>
      </Card>
      <Card>
        <details><summary className="cursor-pointer font-medium">Source metadata and calibration</summary>
          <p className="mt-2 break-all font-mono text-xs">SHA-256: {entry.sha256}</p>
          {entry.trace && <pre className="mt-3 overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(entry.trace, null, 2)}</pre>}
          {entry.original_header && <p className="mt-3 whitespace-pre-wrap break-all font-mono text-xs">Original header: {entry.original_header}</p>}
          {entry.references && <ul className="mt-3 text-xs">{entry.references.map((reference) => <li key={reference.path} className="break-all">{reference.path} — {reference.provided ? 'Present in supplied folder' : 'Not provided'}</li>)}</ul>}
        </details>
      </Card>
    </div>
  )
}

function RecordingPlot({ entry }: { entry: WaveformEntry }) {
  const [x, setX] = useState(entry.suggested_x ?? entry.numeric_columns[0])
  const [y, setY] = useState(entry.suggested_y ?? entry.numeric_columns[1])
  const [start, setStart] = useState('0')
  const [stop, setStop] = useState(String(entry.rows))
  const [selection, setSelection] = useState({ x, y, start: 0, stop: entry.rows })
  const [revision, setRevision] = useState(0)
  const [plot, setPlot] = useState<WaveformPlot | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    setLoading(true); setError('')
    api.waveformPlot(entry.id, selection.x, selection.y, selection.start, selection.stop)
      .then((data) => { if (active) setPlot(data) })
      .catch((err: Error) => { if (active) setError(err.message) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [entry.id, selection, revision])
  return (
    <Card>
      <SectionTitle>Waveform / recorded-channel plot</SectionTitle>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button variant="secondary" disabled={loading} onClick={() => { setStart('0'); setStop(String(entry.rows)); setSelection({ x, y, start: 0, stop: entry.rows }); setRevision((value) => value+1) }}>Full overview</Button>
        <Button variant="secondary" disabled={loading} onClick={() => { const end = Math.min(1000, entry.rows); setStart('0'); setStop(String(end)); setSelection({ x, y, start: 0, stop: end }); setRevision((value) => value+1) }}>Inspect first 1,000 samples/rows</Button>
      </div>
      <div className="my-3 flex flex-wrap items-end gap-2">
        {([['X axis', x, setX], ['Y axis', y, setY]] as const).map(([label, value, setter]) => <label key={label} className="flex flex-col gap-1 text-xs">{label}
          <select value={value} onChange={(event) => setter(event.target.value)} className="rounded border bg-white p-2 text-slate-900 dark:bg-slate-900 dark:text-slate-100">{entry.numeric_columns.map((column) => <option key={column}>{column}</option>)}</select>
        </label>)}
        <label className="flex flex-col gap-1 text-xs">First index<input type="number" min="0" max={entry.rows-1} value={start} onChange={(event) => setStart(event.target.value)} className="w-32 rounded border bg-transparent p-2" /></label>
        <label className="flex flex-col gap-1 text-xs">Stop index (exclusive)<input type="number" min="1" max={entry.rows} value={stop} onChange={(event) => setStop(event.target.value)} className="w-36 rounded border bg-transparent p-2" /></label>
        <Button disabled={loading} onClick={() => { setSelection({ x, y, start: Math.trunc(Number(start)), stop: Math.trunc(Number(stop)) }); setRevision((value) => value+1) }}>Update plot</Button>
      </div>
      {error ? <ErrorBanner message={error} /> : loading ? <Spinner label="Rendering waveform…" /> : plot?.url && <>
        <img src={toPlotUrl(plot.url) ?? ''} alt={`${entry.path}: ${selection.y} versus ${selection.x}`} onError={() => setError('Plot image could not be displayed. Use Update plot to retry.')} className="w-full rounded bg-white" />
        <p className="mt-2 text-sm">{plot.display_points.toLocaleString()} displayed samples from {plot.source_points.toLocaleString()} original samples/rows in [{plot.start.toLocaleString()}, {plot.stop.toLocaleString()}).</p>
        <p className="mt-1 text-xs text-slate-500">Large windows use actual extrema selected per bucket to retain narrow peaks. This is a reduced overview, not every original sample; fine oscillation shape or frequency cannot be read from it. Select a smaller index window for detail; windows up to 4,000 rows display every point. No smoothing or signal calibration beyond the recorded scope gain/offset is applied.</p>
      </>}
    </Card>
  )
}
