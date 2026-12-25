import { useEffect, useState } from 'react'
import { api, toPlotUrl } from '../api'
import type { ProjectBundle, ProjectChart, ProjectSheet, ProjectWorkbook } from '../types'
import { Button, Card, EmptyState, ErrorBanner, SectionTitle, Spinner, Table } from './common'

export function ProjectPanel() {
  const [bundle, setBundle] = useState<ProjectBundle | null>(null)
  const [selected, setSelected] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    api.project().then((data) => {
      if (active) {
        setBundle(data)
        setSelected((data.workbooks.find((entry) => entry.charts.length > 0) ?? data.workbooks[0])?.id ?? '')
      }
    }).catch((err: Error) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [])
  if (error) return <ErrorBanner message={error} />
  if (!bundle) return <Spinner label="Loading project workbooks…" />
  const workbook = bundle.workbooks.find((entry) => entry.id === selected)
  return (
    <div className="flex flex-col gap-5">
      <Card>
        <SectionTitle>{bundle.label}</SectionTitle>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-300">{bundle.notes}</p>
        <div className="mt-4 rounded-lg border border-indigo-200 p-3 dark:border-indigo-900">
          <h3 className="font-medium">Available plots ({bundle.workbooks.reduce((total, entry) => total + entry.charts.length, 0)})</h3>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">Choose a plot below to open its workbook. Calibration calculations, inventory and layout tables may have no source plots.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {bundle.workbooks.flatMap((entry) => entry.charts.map((chart) => (
              <Button key={`${entry.id}-${chart.id}`} variant="secondary" onClick={() => setSelected(entry.id)}>
                {entry.source} · {chart.title}
              </Button>
            )))}
          </div>
        </div>
        <label className="mt-4 flex flex-col gap-2 text-sm">
          Workbook
          <select value={selected} onChange={(event) => setSelected(event.target.value)} className="rounded-lg border border-slate-300 bg-white p-2 text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100">
            {bundle.workbooks.map((entry) => <option key={entry.id} value={entry.id}>{entry.source} — {entry.charts.length} plots · {entry.category}</option>)}
          </select>
        </label>
      </Card>
      {workbook && <WorkbookView key={workbook.id} workbook={workbook} />}
      <Card>
        <details>
          <summary className="cursor-pointer font-medium">Source folder catalog ({bundle.source_catalog.length} files)</summary>
          <p className="my-3 text-sm">All {bundle.workbooks.length} spreadsheets are imported. Other files are listed for context; their contents are not included in the measurement tables.</p>
          <Table columns={['File', 'Coverage']}>
            {bundle.source_catalog.map((file) => <tr key={file.path}><td className="break-all p-2 text-xs">{file.path}</td><td className="p-2 text-xs">{file.status}</td></tr>)}
          </Table>
        </details>
      </Card>
    </div>
  )
}

function WorkbookView({ workbook }: { workbook: ProjectWorkbook }) {
  const [sheetName, setSheetName] = useState(workbook.sheets[0]?.name ?? '')
  const sheet = workbook.sheets.find((entry) => entry.name === sheetName)
  return (
    <>
      <Card>
        <SectionTitle>{workbook.category}</SectionTitle>
        <p className="mt-2 text-sm">{workbook.description}</p>
        <p className="mt-2 break-all font-mono text-xs text-slate-500">Source: {workbook.source}</p>
        {workbook.warnings.map((warning) => <p key={warning} className="mt-2 text-sm text-amber-800 dark:text-amber-300">{warning}</p>)}
        <details className="mt-3 text-xs"><summary className="cursor-pointer">Source fingerprint</summary><p className="mt-2 break-all font-mono">SHA-256: {workbook.sha256}</p></details>
      </Card>
      {workbook.charts.length > 0 ? workbook.charts.map((chart) => <ChartView key={chart.id} workbookId={workbook.id} chart={chart} />) : <EmptyState message="No supported source chart in this workbook. Its values, formulas and labels are available below." />}
      <Card>
        <SectionTitle>Source values and formulas</SectionTitle>
        <label className="my-3 flex items-center gap-2 text-sm">Sheet
          <select value={sheetName} onChange={(event) => setSheetName(event.target.value)} className="rounded border bg-white p-2 text-slate-900 dark:bg-slate-900 dark:text-slate-100">
            {workbook.sheets.map((entry) => <option key={entry.name}>{entry.name}</option>)}
          </select>
        </label>
        {sheet && <SheetView key={sheet.name} sheet={sheet} source={workbook.source} />}
      </Card>
    </>
  )
}

function SheetView({ sheet, source }: { sheet: ProjectSheet; source: string }) {
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(0)
  const [grid, setGrid] = useState(true)
  const cells = sheet.cells.filter((cell) => `${cell.address} ${String(cell.value ?? '')} ${cell.formula ?? ''}`.toLowerCase().includes(query.toLowerCase()))
  const columnNumber = (column: string) => [...column].reduce((total, letter) => total * 26 + letter.charCodeAt(0) - 64, 0)
  const columns = [...new Set(sheet.cells.map((cell) => cell.address.replace(/\d+$/, '')))].sort((a, b) => columnNumber(a) - columnNumber(b))
  const rowNumbers = [...new Set(cells.map((cell) => Number(cell.address.match(/\d+$/)?.[0])))].sort((a, b) => a - b)
  const lookup = new Map(sheet.cells.map((cell) => [cell.address, cell]))
  const pageSize = grid ? 40 : 75
  const itemCount = grid ? rowNumbers.length : cells.length
  function download() {
    const quote = (value: unknown) => {
      const text = typeof value === 'string' && /^[=+\-@\t\r]/.test(value) ? `'${value}` : String(value ?? '')
      return `"${text.replaceAll('"', '""')}"`
    }
    const lines = [['Cell', 'Saved value', 'Type', 'Source formula', 'Formula attributes'], ...sheet.cells.map((cell) => [cell.address, cell.value, cell.type, cell.formula === undefined ? '' : `=${cell.formula ?? '(shared formula)'}`, JSON.stringify(cell.formula_attributes ?? {})])]
    const url = URL.createObjectURL(new Blob([lines.map((row) => row.map(quote).join(',')).join('\r\n')], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a'); link.href = url; link.download = `${source.split('/').pop()}_${sheet.name}_cells.csv`; link.click(); URL.revokeObjectURL(url)
  }
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm">{sheet.cells.length} populated cells · {sheet.numeric_count} numeric values · {sheet.formula_count} formulas</p>
      <p className="text-xs text-slate-500">Original cell addresses preserve table context. Blank and formatting-only cells are omitted. Formula results are saved values; blanks are not zero.</p>
      <div className="flex flex-wrap items-center gap-2">
        <input aria-label="Filter source cells" value={query} onChange={(event) => { setQuery(event.target.value); setPage(0) }} placeholder="Find a label, value or cell…" className="rounded border bg-transparent p-2 text-sm" />
        <Button variant="secondary" onClick={download}>Download all sheet cells</Button>
        <Button variant="secondary" onClick={() => { setGrid(!grid); setPage(0) }}>{grid ? 'Show cell audit' : 'Show table'}</Button>
      </div>
      {grid ? <Table columns={['Row', ...columns]}>
        {rowNumbers.slice(page * pageSize, (page + 1) * pageSize).map((row) => <tr key={row}>
          <td className="p-2 font-mono text-xs text-slate-500">{row}</td>
          {columns.map((column) => {
            const cell = lookup.get(`${column}${row}`)
            return <td key={column} title={cell?.formula ? `=${cell.formula}` : undefined} className="max-w-xs whitespace-pre-wrap break-words p-2 text-sm">
              {cell ? cell.value === null ? 'No saved value' : String(cell.value) : '—'}
              {cell && 'formula' in cell && <span className="ml-1 text-xs text-indigo-600" aria-label="Calculated cell">ƒ</span>}
            </td>
          })}
        </tr>)}
      </Table> : <Table columns={['Cell', 'Saved value / label', 'Source formula']}>
        {cells.slice(page * pageSize, (page + 1) * pageSize).map((cell) => <tr key={cell.address}>
          <td className="p-2 font-mono text-xs">{cell.address}</td>
          <td className="max-w-md break-words p-2 text-sm">{cell.value === null ? 'No saved value' : String(cell.value)}</td>
          <td className="max-w-md break-all p-2 font-mono text-xs">{cell.formula === undefined ? '—' : cell.formula ? `=${cell.formula}` : `Shared formula ${JSON.stringify(cell.formula_attributes)}`}</td>
        </tr>)}
      </Table>}
      <div className="flex items-center gap-3">
        <Button variant="secondary" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
        <span className="text-xs">Page {page + 1} of {Math.max(1, Math.ceil(itemCount / pageSize))} · {itemCount} matching {grid ? 'rows' : 'cells'}</span>
        <Button variant="secondary" disabled={(page + 1) * pageSize >= itemCount} onClick={() => setPage(page + 1)}>Next</Button>
      </div>
    </div>
  )
}

function ChartView({ workbookId, chart }: { workbookId: string; chart: ProjectChart }) {
  const [url, setUrl] = useState<string | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    api.projectPlot(workbookId, chart.id).then((result) => { if (active) setUrl(toPlotUrl(result.url)) }).catch((err: Error) => { if (active) setError(err.message) })
    return () => { active = false }
  }, [workbookId, chart.id])
  return (
    <Card>
      <SectionTitle>{chart.title}</SectionTitle>
      <p className="my-2 text-sm">X: {chart.x_label} · Y: {chart.y_label}</p>
      {error ? <ErrorBanner message={error} /> : url ? <img src={url} alt={`${chart.title}: ${chart.y_label} versus ${chart.x_label}`} onError={() => setError('The plot image could not be displayed. Reload the dataset to retry.')} className="w-full rounded bg-white" /> : <Spinner label="Rendering source chart…" />}
      <p className="mt-2 text-xs text-slate-500">{chart.notes}</p>
      <details className="mt-2 text-xs"><summary className="cursor-pointer">Source series</summary>
        {chart.series.map((series) => <p key={`${series.x_reference}-${series.y_reference}`} className="mt-1 break-all">{series.label}: X = {series.x_reference}; Y = {series.y_reference}</p>)}
      </details>
    </Card>
  )
}
