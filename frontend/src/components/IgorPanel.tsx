import { useEffect, useMemo, useState } from 'react'
import { api, toPlotUrl } from '../api'
import type { IgorFileEntry, IgorFileInfo, IgorManifest, IgorWaveValues } from '../types'
import { formatNumber } from '../lib/format'
import { Button, Card, EmptyState, ErrorBanner, SectionTitle, Spinner, Table } from './common'

type Section = 'tc' | 'igor' | 'figures' | 'notes'
const SECTIONS: { id: Section; label: string }[] = [
  { id: 'tc', label: 'Tc sweeps' },
  { id: 'igor', label: 'Igor files' },
  { id: 'figures', label: 'Figures' },
  { id: 'notes', label: 'Problems & excluded' },
]
const TC_Y = ['Freq 1', 'Freq 2', 'Therm_R', 'Volt 1', 'Volt 2', 'Temp_K']
const TC_X = ['Temp_K', 'Time_min']
const MAX_TC = 16
const inputClass = 'rounded border bg-white p-2 text-sm text-slate-900 dark:bg-slate-900 dark:text-slate-100'

function short(path: string) {
  return path.replace(/^B-Ga and K-Br igor files 02_25\//, '').replace('!/', ' › ')
}

function PlotImage({ url, alt }: { url: string; alt: string }) {
  return <img src={toPlotUrl(url) ?? ''} alt={alt} className="w-full max-w-full rounded border border-slate-200 bg-white dark:border-slate-800" />
}

export function IgorPanel() {
  const [bundle, setBundle] = useState<IgorManifest | null>(null)
  const [section, setSection] = useState<Section>('tc')
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    api.igor().then((data) => { if (active) setBundle(data) }).catch((err: Error) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [])
  if (error) return <ErrorBanner message={error} />
  if (!bundle) return <Spinner label="Loading Igor analysis…" />
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <Card>
        <SectionTitle>{bundle.label}</SectionTitle>
        <p className="mt-2 text-sm">
          {bundle.tc.length} Tc logger files · {bundle.igor.length} Igor experiment files ·{' '}
          {bundle.igor.reduce((n, f) => n + f.graphs, 0)} graphs · {bundle.figures.length} exported figures
        </p>
        <div className="mt-3 flex gap-2 overflow-x-auto">
          {SECTIONS.map(({ id, label }) => (
            <button key={id} onClick={() => setSection(id)}
              className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-sm font-medium ${section === id ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-200'}`}>
              {label}
            </button>
          ))}
        </div>
      </Card>
      {section === 'tc' && <TcSection bundle={bundle} />}
      {section === 'igor' && <IgorFiles files={bundle.igor} />}
      {section === 'figures' && <Figures bundle={bundle} />}
      {section === 'notes' && <Notes bundle={bundle} />}
    </div>
  )
}

function TcSection({ bundle }: { bundle: IgorManifest }) {
  const [day, setDay] = useState('')
  const [chosen, setChosen] = useState<string[]>([])
  const [y, setY] = useState('Freq 1')
  const [x, setX] = useState('Temp_K')
  const [plot, setPlot] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const days = [...new Set(bundle.tc.map((t) => t.date_folder ?? 'no date folder'))].sort()
  const files = bundle.tc.filter((t) => !day || (t.date_folder ?? 'no date folder') === day)
  function toggle(id: string) {
    setChosen((list) => list.includes(id) ? list.filter((i) => i !== id) : list.length >= MAX_TC ? list : [...list, id])
  }
  async function draw() {
    setBusy(true); setError('')
    try { setPlot((await api.igorTcPlot({ files: chosen.join(','), y, x })).url) }
    catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <Card className="flex flex-col gap-3">
        <SectionTitle>Plot Tc sweeps</SectionTitle>
        <p className="text-sm text-slate-600 dark:text-slate-300">{bundle.tc_notes}</p>
        <div className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1 text-xs">Y channel
            <select value={y} onChange={(e) => setY(e.target.value)} className={inputClass}>{TC_Y.map((c) => <option key={c}>{c}</option>)}</select>
          </label>
          <label className="flex flex-col gap-1 text-xs">X axis
            <select value={x} onChange={(e) => setX(e.target.value)} className={inputClass}>{TC_X.map((c) => <option key={c}>{c}</option>)}</select>
          </label>
          <Button onClick={draw} disabled={!chosen.length || busy}>{busy ? 'Drawing…' : `Plot ${chosen.length || ''} file${chosen.length === 1 ? '' : 's'}`}</Button>
          {chosen.length > 0 && <Button variant="secondary" onClick={() => setChosen([])}>Clear</Button>}
        </div>
        {error && <ErrorBanner message={error} />}
        {plot ? <PlotImage url={plot} alt="Tc sweep plot" /> : <EmptyState message="Tick files in the table below (up to 16), then press Plot." />}
      </Card>
      <Card className="flex min-w-0 flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <SectionTitle>Logger files</SectionTitle>
          <select aria-label="Day folder" value={day} onChange={(e) => setDay(e.target.value)} className={inputClass}>
            <option value="">All days</option>{days.map((d) => <option key={d}>{d}</option>)}
          </select>
        </div>
        <p className="text-xs text-slate-500">"Sample" comes from the file name, or from Igor waves holding the same values under a sample name. "Freq 1 / Freq 2" shows which sample each channel measured, only where an Igor wave with the same values names it (hover for the evidence). "Used in" lists Igor files whose history loads this exact file.</p>
        <Table columns={['', 'Day', 'File', 'Sample', 'Freq 1 / Freq 2', 'Rows', 'Temperature (K)', 'Path', 'Used in']}>
          {files.map((t) => (
            <tr key={t.id} className={chosen.includes(t.id) ? 'bg-indigo-50 dark:bg-indigo-950/40' : ''}>
              <td className="px-3 py-2"><input type="checkbox" aria-label={`Select ${t.name}`} checked={chosen.includes(t.id)} onChange={() => toggle(t.id)} /></td>
              <td className="px-3 py-2 tabular-nums">{t.date_folder ?? '—'}</td>
              <td className="px-3 py-2 font-mono text-xs break-all" title={t.source}>{t.name}{t.source.includes('!/') && <span className="block text-slate-500">inside {t.source.split('!/')[0].split('/').pop()}</span>}{t.header_note && <span className="block text-amber-700 dark:text-amber-400">{t.header_note}</span>}</td>
              <td className="px-3 py-2">{t.sample_hint ?? '—'}{t.sample_hint && t.sample_source && <span className="block text-xs text-slate-500">from {t.sample_source}</span>}</td>
              <td className="px-3 py-2 whitespace-nowrap" title={Object.entries(t.channels ?? {}).map(([c, v]) => `${c}: ${v.evidence.join(' | ')}`).join('\n')}>
                {(['Freq 1', 'Freq 2'] as const).map((c) => t.channels?.[c]?.sample ?? (t.channels?.[c]?.conflict ? 'conflict' : '—')).join(' / ')}
              </td>
              <td className="px-3 py-2 tabular-nums">{t.rows.toLocaleString()}</td>
              <td className="px-3 py-2 whitespace-nowrap tabular-nums">{t.temperature_range ? `${formatNumber(t.temperature_range[0])} – ${formatNumber(t.temperature_range[1])}` : '—'}</td>
              <td className="px-3 py-2">{t.direction}</td>
              <td className="px-3 py-2 text-xs">{t.loaded_by.map((s) => s.split('/').pop()).join(', ') || '—'}</td>
            </tr>
          ))}
        </Table>
      </Card>
    </div>
  )
}

function IgorFiles({ files }: { files: IgorFileEntry[] }) {
  const [selected, setSelected] = useState(files.find((f) => f.source.endsWith('B-Ga_MagLabSept2026.pxp'))?.id ?? files[0]?.id ?? '')
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[280px_minmax(0,1fr)]">
      <Card className="flex max-h-72 flex-col gap-2 lg:max-h-[75vh]">
        <p className="text-xs text-slate-500">Igor experiment files (.pxp)</p>
        <ul className="flex flex-col gap-1 overflow-y-auto">
          {files.map((f) => (
            <li key={f.id}><button onClick={() => setSelected(f.id)} className={`w-full break-all rounded p-2 text-left text-xs ${f.id === selected ? 'bg-indigo-600 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}>
              <span className="font-mono">{short(f.source)}</span>
              <span className="block">{f.graphs} graphs · {f.waves.toLocaleString()} waves · {(f.bytes / 1e6).toFixed(0)} MB</span>
            </button></li>
          ))}
        </ul>
      </Card>
      {selected && <IgorFile key={selected} id={selected} />}
    </div>
  )
}

type FileView = 'graphs' | 'waves' | 'history' | 'procedures'

function IgorFile({ id }: { id: string }) {
  const [info, setInfo] = useState<IgorFileInfo | null>(null)
  const [view, setView] = useState<FileView>('graphs')
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    api.igorFile(id).then((data) => { if (active) setInfo(data) }).catch((err: Error) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [id])
  if (error) return <ErrorBanner message={error} />
  if (!info) return <Spinner label="Reading Igor file…" />
  return (
    <Card className="flex min-w-0 flex-col gap-3">
      <SectionTitle>{info.source.split('/').pop()}</SectionTitle>
      <p className="break-all font-mono text-xs text-slate-500">{info.source}</p>
      <div className="flex gap-2 overflow-x-auto">
        {(['graphs', 'waves', 'history', 'procedures'] as FileView[]).map((v) => (
          <button key={v} onClick={() => setView(v)} className={`whitespace-nowrap rounded px-3 py-1 text-sm capitalize ${view === v ? 'bg-slate-800 text-white dark:bg-slate-200 dark:text-slate-900' : 'bg-slate-100 dark:bg-slate-800'}`}>{v}</button>
        ))}
      </div>
      {view === 'graphs' && <Graphs info={info} />}
      {view === 'waves' && <Waves info={info} />}
      {(view === 'history' || view === 'procedures') && <TextView key={view} id={info.id} kind={view} />}
    </Card>
  )
}

function Graphs({ info }: { info: IgorFileInfo }) {
  const [query, setQuery] = useState('')
  const [graph, setGraph] = useState(info.graphs.find((g) => g.plottable)?.id ?? '')
  const [plot, setPlot] = useState<{ url: string; skipped: string[] } | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const current = info.graphs.find((g) => g.id === graph)
  useEffect(() => {
    if (!graph) return
    let active = true
    setBusy(true); setError(''); setPlot(null)
    api.igorGraphPlot(info.id, graph).then((data) => { if (active) setPlot(data) })
      .catch((err: Error) => { if (active) setError(err.message) }).finally(() => { if (active) setBusy(false) })
    return () => { active = false }
  }, [info.id, graph])
  const q = query.toLowerCase()
  const list = info.graphs.filter((g) => !q || g.title.toLowerCase().includes(q) || g.id.toLowerCase().includes(q) || g.traces.some((t) => t.y.toLowerCase().includes(q)))
  if (!info.graphs.length) return <EmptyState message="This Igor file has no graph windows." />
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <p className="text-xs text-slate-500">Redrawn from each graph's saved Igor recipe (traces, x waves, offsets, colours, axis labels, ranges, log scales, prescale). Fonts, text boxes and layout are simplified.</p>
      <div className="flex flex-wrap gap-2">
        <input aria-label="Find graphs" placeholder="Find graph or wave name…" value={query} onChange={(e) => setQuery(e.target.value)} className={`${inputClass} min-w-0 flex-1`} />
        <select aria-label="Graph" value={graph} onChange={(e) => setGraph(e.target.value)} className={`${inputClass} min-w-0 max-w-full flex-1`}>
          {list.map((g) => <option key={g.id} value={g.id}>{g.id}{g.title !== g.id ? ` — ${g.title}` : ''} ({g.traces.length} traces){g.plottable ? '' : ' · cannot draw'}</option>)}
        </select>
      </div>
      {busy && <Spinner label="Drawing graph…" />}
      {error && <ErrorBanner message={error} />}
      {plot && <PlotImage url={plot.url} alt={current?.title ?? 'Igor graph'} />}
      {current && (current.unsupported.length > 0 || (plot?.skipped.length ?? 0) > 0) && (
        <p className="text-xs text-amber-700 dark:text-amber-400">Not drawn: {[...new Set([...current.unsupported, ...(plot?.skipped ?? [])])].join('; ')}</p>
      )}
      {current && current.notes.length > 0 && (
        <details className="text-xs"><summary className="cursor-pointer text-slate-500">Text boxes and legends in the Igor graph</summary>
          <ul className="mt-1 list-disc pl-5">{current.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
        </details>
      )}
    </div>
  )
}

function Waves({ info }: { info: IgorFileInfo }) {
  const [query, setQuery] = useState('')
  const [index, setIndex] = useState<number | null>(null)
  const [xIndex, setXIndex] = useState<number | ''>('')
  const [plot, setPlot] = useState('')
  const [values, setValues] = useState<IgorWaveValues | null>(null)
  const [offset, setOffset] = useState(0)
  const [error, setError] = useState('')
  const q = query.toLowerCase()
  const list = useMemo(() => info.waves.filter((w) => !q || w.path.toLowerCase().includes(q)).slice(0, 300), [info.waves, q])
  const wave = index === null ? null : info.waves[index]
  const xChoices = wave && wave.shape.length === 1 ? info.waves.filter((w) => w.stored && w.index !== wave.index && w.shape.length === 1 && w.shape[0] === wave.shape[0] && !w.dtype.startsWith('complex')) : []
  useEffect(() => {
    if (index === null || !wave?.stored) return
    let active = true
    setError(''); setPlot('')
    if (wave.shape.length === 1) {
      api.igorWavePlot(info.id, index, xIndex === '' ? undefined : xIndex).then((d) => { if (active) setPlot(d.url) }).catch((err: Error) => { if (active) setError(err.message) })
    }
    api.igorWaveValues(info.id, index, offset).then((d) => { if (active) setValues(d) }).catch((err: Error) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [info.id, index, xIndex, offset, wave])
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <input aria-label="Find waves" placeholder={`Find among ${info.waves.length.toLocaleString()} waves…`} value={query} onChange={(e) => setQuery(e.target.value)} className={inputClass} />
      <ul className="flex max-h-56 flex-col gap-0.5 overflow-y-auto rounded border border-slate-200 p-1 dark:border-slate-800">
        {list.map((w) => (
          <li key={w.index}><button onClick={() => { setIndex(w.index); setXIndex(''); setOffset(0); setValues(null) }} className={`w-full break-all rounded px-2 py-1 text-left text-xs ${w.index === index ? 'bg-indigo-600 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}>
            <span className="font-mono">{w.path}</span> <span className="opacity-70">· {w.shape.join('×')} {w.dtype}{w.data_units ? ` · ${w.data_units}` : ''}{w.stored ? '' : ` · ${w.reason}`}</span>
          </button></li>
        ))}
        {list.length === 300 && <li className="px-2 py-1 text-xs text-slate-500">Showing the first 300 — type to narrow.</li>}
      </ul>
      {wave && (
        <div className="flex min-w-0 flex-col gap-3">
          <p className="text-sm"><span className="font-mono">{wave.path}</span> — {wave.shape.join('×')} points, {wave.dtype}{wave.data_units && `, units ${wave.data_units}`}{wave.x_units && `, x units ${wave.x_units}`}</p>
          {wave.note && <p className="whitespace-pre-wrap rounded bg-slate-50 p-2 text-xs dark:bg-slate-800">{wave.note}</p>}
          {!wave.stored && <EmptyState message={`Not stored: ${wave.reason}.`} />}
          {wave.stored && wave.shape.length === 1 && (
            <label className="flex flex-col gap-1 text-xs">X axis
              <select value={xIndex} onChange={(e) => setXIndex(e.target.value === '' ? '' : Number(e.target.value))} className={`${inputClass} max-w-full`}>
                <option value="">Igor's x scaling (point spacing)</option>
                {xChoices.map((w) => <option key={w.index} value={w.index}>{w.path}</option>)}
              </select>
            </label>
          )}
          {error && <ErrorBanner message={error} />}
          {plot && <PlotImage url={plot} alt={wave.name} />}
          {values && (
            <div className="flex min-w-0 flex-col gap-2">
              <div className="flex items-center gap-2 text-xs">
                <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 100))}>Previous</Button>
                <span>Rows {values.offset + 1}–{Math.min(values.offset + 100, values.total)} of {values.total.toLocaleString()}</span>
                <Button variant="secondary" disabled={offset + 100 >= values.total} onClick={() => setOffset(offset + 100)}>Next</Button>
              </div>
              <Table columns={['Row', ...(values.x ? ['x'] : []), ...(values.rows[0]?.length > 1 ? values.rows[0].map((_, i) => `col ${i}`) : ['value'])]}>
                {values.rows.map((row, i) => (
                  <tr key={i}>
                    <td className="px-3 py-1 tabular-nums text-slate-500">{values.offset + i}</td>
                    {values.x && <td className="px-3 py-1 tabular-nums">{formatNumber(values.x[i])}</td>}
                    {row.map((v, j) => <td key={j} className="px-3 py-1 tabular-nums">{v === null ? 'NaN' : typeof v === 'number' ? formatNumber(v) : v}</td>)}
                  </tr>
                ))}
              </Table>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

function TextView({ id, kind }: { id: string; kind: string }) {
  const [text, setText] = useState<string | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    api.igorText(id, kind).then((d) => { if (active) setText(d.text) }).catch((err: Error) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [id, kind])
  if (error) return <ErrorBanner message={error} />
  if (text === null) return <Spinner />
  if (!text.trim()) return <EmptyState message={`No ${kind} saved in this file.`} />
  return (
    <div className="flex flex-col gap-2">
      <p className="text-xs text-slate-500">{kind === 'history' ? "Igor's command history: what was loaded and run, in order." : 'Procedure code saved inside the experiment.'}</p>
      <pre className="max-h-[60vh] overflow-auto whitespace-pre rounded bg-slate-50 p-3 text-xs dark:bg-slate-800">{text}</pre>
    </div>
  )
}

function Figures({ bundle }: { bundle: IgorManifest }) {
  const [selected, setSelected] = useState(bundle.figures[0]?.id ?? '')
  const [image, setImage] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    if (!selected) return
    let active = true
    setImage(''); setError('')
    api.igorFigure(selected).then((d) => { if (active) setImage(d.url) }).catch((err: Error) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [selected])
  const current = bundle.figures.find((f) => f.id === selected)
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[280px_minmax(0,1fr)]">
      <Card className="flex max-h-72 flex-col gap-2 lg:max-h-[75vh]">
        <p className="text-xs text-slate-500">Figures the group exported (PDF/PNG). Identical copies are listed once.</p>
        <ul className="flex flex-col gap-1 overflow-y-auto">
          {bundle.figures.map((f) => (
            <li key={f.id}><button onClick={() => setSelected(f.id)} className={`w-full break-all rounded p-2 text-left text-xs ${f.id === selected ? 'bg-indigo-600 text-white' : 'hover:bg-slate-100 dark:hover:bg-slate-800'}`}>{f.name}</button></li>
          ))}
        </ul>
      </Card>
      <Card className="flex min-w-0 flex-col gap-3">
        {current && <><SectionTitle>{current.name}</SectionTitle><p className="break-all font-mono text-xs text-slate-500">{current.source}</p></>}
        {error && <ErrorBanner message={error} />}
        {image ? <img src={image} alt={current?.name} className="w-full max-w-full rounded border border-slate-200 bg-white" /> : !error && <Spinner label="Loading figure…" />}
        <p className="text-xs text-slate-500">PDF figures are shown as a picture of their first page.</p>
      </Card>
    </div>
  )
}

function Notes({ bundle }: { bundle: IgorManifest }) {
  return (
    <div className="flex min-w-0 flex-col gap-5">
      <Card className="flex flex-col gap-2">
        <SectionTitle>Problems found in the source files</SectionTitle>
        <ul className="list-disc pl-5 text-sm">{bundle.problems.map((p, i) => <li key={i} className="break-words">{p}</li>)}</ul>
      </Card>
      <Card className="flex flex-col gap-2">
        <SectionTitle>Left off the platform</SectionTitle>
        <Table columns={['File', 'Why']}>
          {bundle.excluded.map((e) => <tr key={e.source}><td className="px-3 py-2 break-all font-mono text-xs">{short(e.source)}</td><td className="px-3 py-2">{e.reason}</td></tr>)}
        </Table>
      </Card>
    </div>
  )
}
