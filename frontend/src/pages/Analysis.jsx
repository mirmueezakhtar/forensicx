import { AlertTriangle, Cpu, Layers, Network, Play, ShieldCheck, Workflow, X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { Badge, Button, ErrorNote, Field, HashStrip, inputCls, IntegrityBadge, KeywordInput, NoCase, Page, Panel, ProgressBar, Segmented, Table } from '../components/ui'
import { fmtBytes, fmtSec, fmtTs, MODE_LABEL, TEXT_STATUS } from '../format'
import { useApp, useLoad } from '../store'

const MODES = [
  { value: 'sequential', icon: Workflow, title: 'Sequential', text: 'One Python process examines every file in turn. This is the baseline for speedup.' },
  { value: 'openmp', icon: Layers, title: 'OpenMP', text: 'One C++ process shares the files among threads on this CPU (shared memory).' },
  { value: 'mpi', icon: Network, title: 'MPI', text: 'A master process sends batches of files to independent worker processes (message passing).' },
  { value: 'hybrid', icon: Cpu, title: 'Hybrid MPI + OpenMP', text: 'MPI workers each run the OpenMP engine on their own batch.' },
]

function Detail({ f, onClose }) {
  if (!f) return null
  const row = (k, v) => (
    <div className="grid grid-cols-[130px_1fr] gap-2 border-b border-[#edf0f3] py-2 text-[0.84rem]">
      <dt className="text-muted">{k}</dt><dd className="min-w-0 break-words">{v}</dd>
    </div>
  )
  return (
    <Panel title="File details" aside={<button onClick={onClose} aria-label="Close details" className="text-muted hover:text-ink"><X size={17} /></button>}>
      <div className="mb-3 break-all text-[0.95rem] font-semibold">{f.name}</div>
      <dl>
        {row('Location', <span className="break-all text-muted">{f.abs_path}</span>)}
        {row('Extension', f.ext ? `.${f.ext}` : '(none)')}
        {row('Detected type', <span>{f.type_desc || '—'} {f.mismatch ? <Badge tone="tape" icon={AlertTriangle}>Mismatch</Badge> : null}</span>)}
        {f.mismatch ? row('Finding', <span className="text-[#8a5f00]">{f.mismatch_reason}</span>) : null}
        {row('Size', `${fmtBytes(f.size)} (${Number(f.size).toLocaleString()} bytes)`)}
        {row('Created', fmtTs(f.created))}
        {row('Modified', fmtTs(f.modified))}
        {row('Accessed', fmtTs(f.accessed))}
        {row('Keyword search', TEXT_STATUS[f.text_status] || '—')}
        {f.text_error && row('Search error', <span className="text-bad">{f.text_error}</span>)}
        {row('Processed by', f.worker == null ? '—' : `Worker ${f.worker} · ${f.analysis_ms?.toFixed(1)} ms`)}
        {row('Integrity', <IntegrityBadge status={f.integrity_status} />)}
      </dl>
      <div className="mt-3 space-y-2.5">
        {[['Acquisition hash', f.ingest_sha256], ['Analysis hash', f.sha256], ['Verification hash', f.verify_sha256]].map(([k, h]) => (
          <div key={k}>
            <div className="mb-1 text-[0.78rem] font-semibold text-muted">{k}</div>
            <HashStrip hash={h} showText={false} />
            <code className="mt-1 block break-all font-mono text-[0.72rem] text-ink">{h || '—'}</code>
          </div>
        ))}
      </div>
    </Panel>
  )
}

export default function Analysis() {
  const { caseId, currentCase, submitJob, job, jobRunning } = useApp()
  const [params] = useSearchParams()
  const { data: settings } = useLoad(() => api('/settings'), [])
  const [mode, setMode] = useState('mpi')
  const [processes, setProcesses] = useState(5)
  const [threads, setThreads] = useState(4)
  const [keywords, setKeywords] = useState([])
  const [error, setError] = useState(null)
  const [filter, setFilter] = useState(params.get('filter') || 'all')
  const [q, setQ] = useState('')
  const [sel, setSel] = useState(null)

  useEffect(() => {
    if (!settings) return
    setProcesses(settings.mpi_processes)
    setThreads(settings.omp_threads)
    setKeywords(settings.default_keywords)
  }, [settings])
  useEffect(() => {
    if (settings) setThreads(mode === 'hybrid' ? settings.hybrid_threads : settings.omp_threads)
  }, [mode, settings])

  const { data: files } = useLoad(() => (caseId ? api(`/cases/${caseId}/evidence`) : Promise.resolve([])), [caseId])
  const { data: runs } = useLoad(() => (caseId ? api(`/cases/${caseId}/runs`) : Promise.resolve([])), [caseId])

  const shown = useMemo(() => {
    let r = files || []
    if (filter === 'mismatch') r = r.filter((f) => f.mismatch)
    if (filter === 'hits') r = r.filter((f) => f.keyword_hits > 0)
    if (filter === 'issues') r = r.filter((f) => f.error || f.integrity_status === 'modified' || f.integrity_status === 'missing')
    if (q) r = r.filter((f) => f.rel_path.toLowerCase().includes(q.toLowerCase()) || (f.type_desc || '').toLowerCase().includes(q.toLowerCase()))
    return r
  }, [files, filter, q])

  if (!currentCase) return <Page title="Evidence analysis"><NoCase /></Page>

  const run = async () => {
    setError(null)
    try { await submitJob(`/cases/${caseId}/analyze`, { mode, processes, threads, keywords }) } catch (e) { setError(e.message) }
  }
  const verify = async () => {
    setError(null)
    try { await submitJob(`/cases/${caseId}/verify`) } catch (e) { setError(e.message) }
  }
  const myJob = job && job.case_id === caseId && job.kind !== 'benchmark' ? job : null
  const selFile = sel && files?.find((f) => f.id === sel)
  const last = runs?.[0]

  return (
    <Page title="Evidence analysis"
      intro="Each run collects metadata, computes SHA-256 hashes, reads file signatures and searches for keywords. Afterwards every file is re-hashed to confirm it did not change.">
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      <Panel title="Configure a run">
        <div className="grid gap-2.5 sm:grid-cols-2 xl:grid-cols-4">
          {MODES.map((m) => (
            <button key={m.value} onClick={() => setMode(m.value)} aria-pressed={mode === m.value}
              className={`rounded-lg border p-3.5 text-left transition-colors ${mode === m.value ? 'border-navy bg-steel-soft ring-1 ring-navy' : 'border-line hover:border-[#aab5c0]'}`}>
              <div className="flex items-center gap-2 font-semibold"><m.icon size={17} className="text-steel" />{m.title}</div>
              <p className="mt-1 text-[0.8rem] leading-snug text-muted">{m.text}</p>
            </button>
          ))}
        </div>
        <div className="mt-4 grid gap-4 md:grid-cols-[150px_150px_1fr]">
          <Field label="MPI processes" hint={mode === 'mpi' || mode === 'hybrid' ? `1 master + ${Math.max(1, processes - 1)} workers` : 'Not used'}>
            <input type="number" min={2} max={32} className={inputCls} value={processes} disabled={!(mode === 'mpi' || mode === 'hybrid')}
              onChange={(e) => setProcesses(Number(e.target.value))} />
          </Field>
          <Field label={mode === 'hybrid' ? 'Threads per worker' : 'OpenMP threads'} hint={mode === 'openmp' || mode === 'hybrid' ? 'Threads in the C++ engine' : 'Not used'}>
            <input type="number" min={1} max={64} className={inputCls} value={threads} disabled={!(mode === 'openmp' || mode === 'hybrid')}
              onChange={(e) => setThreads(Number(e.target.value))} />
          </Field>
          <Field label="Keywords to search for" hint="Case-insensitive. Searches text files, DOCX and PDF.">
            <KeywordInput value={keywords} onChange={setKeywords} />
          </Field>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Button icon={Play} onClick={run} disabled={jobRunning || !currentCase.files}>Run {MODE_LABEL[mode]} analysis</Button>
          <Button variant="secondary" icon={ShieldCheck} onClick={verify} disabled={jobRunning || !currentCase.files}>Verify integrity now</Button>
          {!currentCase.files && <span className="text-[0.84rem] text-muted">This case has no evidence yet.</span>}
        </div>
        {myJob && (
          <div className="mt-4 rounded-md border border-line bg-[#f6f8fa] p-3">
            <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-[0.85rem]">
              <span className="font-semibold">{myJob.stage}</span>
              {myJob.status === 'done' && myJob.result?.processing_s != null && (
                <span className="text-ok">Processed {myJob.result.files} files in {fmtSec(myJob.result.processing_s)} · {myJob.result.integrity?.verified} verified, {myJob.result.integrity?.modified} modified, {myJob.result.integrity?.missing} missing</span>
              )}
              {myJob.status === 'done' && myJob.kind === 'verify' && myJob.result && (
                <span className="text-ok">{myJob.result.verified} verified, {myJob.result.modified} modified, {myJob.result.missing} missing</span>
              )}
              {myJob.status === 'failed' && <span className="text-bad">{myJob.error}</span>}
              {jobRunning && <span className="tabular text-muted">{myJob.done} / {myJob.total}</span>}
            </div>
            {jobRunning && <ProgressBar value={myJob.done} total={myJob.total || 1} tone="tape" />}
          </div>
        )}
      </Panel>

      <div className={`mt-4 grid gap-4 ${selFile ? 'xl:grid-cols-[1fr_400px]' : ''}`}>
        <Panel pad={false} title="Results"
          aside={<div className="flex flex-wrap items-center gap-2">
            <Segmented value={filter} onChange={setFilter} options={[
              { value: 'all', label: 'All' }, { value: 'mismatch', label: 'Mismatches' }, { value: 'hits', label: 'Keyword hits' }, { value: 'issues', label: 'Problems' },
            ]} />
            <input className={`${inputCls} h-8 w-[200px]`} placeholder="Filter files" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>}>
          {last && (
            <div className="border-b border-line px-4 py-2 text-[0.82rem] text-muted">
              Latest run #{last.id}: {MODE_LABEL[last.mode]} · {last.status === 'done' ? `${fmtSec(last.processing_s)} processing, ${fmtSec(last.wall_s)} including process launch` : last.status} · {fmtTs(last.finished_at)}
            </div>
          )}
          <Table rows={shown} maxHeight={620} onRowClick={(f) => setSel(f.id)} selected={sel} empty="No files match this filter." columns={[
            { key: 'rel_path', label: 'File', render: (f) => <span className="break-all font-medium">{f.rel_path}</span> },
            { key: 'type_desc', label: 'Detected type', render: (f) => <span className="whitespace-nowrap">{f.type_desc || '—'} {f.mismatch ? <Badge tone="tape" icon={AlertTriangle}>.{f.ext}?</Badge> : null}</span> },
            { key: 'size', label: 'Size', align: 'right', render: (f) => fmtBytes(f.size) },
            { key: 'sha256', label: 'SHA-256', render: (f) => <HashStrip hash={f.sha256} size="sm" /> },
            { key: 'keyword_hits', label: 'Hits', align: 'right', render: (f) => (f.keyword_hits ? <Badge tone="steel">{f.keyword_hits}</Badge> : <span className="text-muted">—</span>) },
            { key: 'worker', label: 'Worker', align: 'right', render: (f) => f.worker ?? '—' },
            { key: 'integrity_status', label: 'Integrity', render: (f) => <IntegrityBadge status={f.integrity_status} /> },
          ]} />
        </Panel>
        {selFile && <div className="xl:sticky xl:top-4 xl:self-start"><Detail f={selFile} onClose={() => setSel(null)} /></div>}
      </div>
    </Page>
  )
}
