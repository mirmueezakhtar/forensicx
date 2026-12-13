import { CheckCircle2, Gauge, Play, XCircle } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { Badge, Button, Empty, ErrorNote, Field, inputCls, NoCase, Page, Panel, ProgressBar, Table } from '../components/ui'
import { fmtBytes, fmtSec, fmtTs } from '../format'
import { useApp, useLoad } from '../store'

const MODE_COLOR = { sequential: '#9aa6b2', openmp: '#3b6e8f', mpi: '#16313f', hybrid: '#b07d12' }

export default function Performance() {
  const { caseId, currentCase, submitJob, job, jobRunning } = useApp()
  const { data: list } = useLoad(() => (caseId ? api(`/benchmarks?case_id=${caseId}`) : Promise.resolve([])), [caseId])
  const { data: defaults } = useLoad(() => api('/benchmark/defaults'), [])
  const { data: settings } = useLoad(() => api('/settings'), [])
  const [selId, setSelId] = useState(null)
  const [repeats, setRepeats] = useState(3)
  const [error, setError] = useState(null)
  useEffect(() => { if (settings) setRepeats(settings.benchmark_repeats) }, [settings])
  useEffect(() => { setSelId(null) }, [caseId])

  if (!currentCase) return <Page title="Performance comparison"><NoCase /></Page>
  const done = (list || []).filter((b) => b.status === 'done')
  const b = done.find((x) => x.id === selId) || done[0]
  const benchJob = job && job.kind === 'benchmark' && job.case_id === caseId ? job : null

  const start = async () => {
    setError(null)
    try { await submitJob(`/cases/${caseId}/benchmark`, { repeats }) } catch (e) { setError(e.message) }
  }

  const res = b?.results || []
  const scaleData = (() => {
    const m = {}
    for (const r of res) {
      if (r.mode === 'sequential') continue
      m[r.units] = m[r.units] || { units: r.units, ideal: r.units }
      m[r.units][r.mode] = Number(r.speedup.toFixed(3))
    }
    m[1] = { ...(m[1] || {}), units: 1, ideal: 1 }
    return Object.values(m).sort((a, z) => a.units - z.units)
  })()

  return (
    <Page title="Performance comparison"
      intro="The same analysis runs sequentially, with OpenMP threads, with MPI processes, and with both combined. Every time shown was measured on this machine.">
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
        <Panel title="Run a benchmark">
          <p className="text-[0.86rem] leading-relaxed text-muted">
            Evidence is first read once so every configuration starts from the same warm file cache. Each configuration then runs
            several times, and the median processing time is used. Process start-up is reported separately as wall time.
          </p>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {(defaults || []).map((d) => <Badge key={d.label} tone="steel">{d.label}</Badge>)}
          </div>
          <div className="mt-4 flex flex-wrap items-end gap-3">
            <Field label="Runs per configuration">
              <input type="number" min={1} max={10} className={`${inputCls} w-28`} value={repeats} onChange={(e) => setRepeats(Number(e.target.value))} />
            </Field>
            <Button icon={Play} onClick={start} disabled={jobRunning || !currentCase.files}>Start benchmark</Button>
            <span className="text-[0.8rem] text-muted">{currentCase.files} files · {fmtBytes(currentCase.bytes)}</span>
          </div>
          {benchJob && (benchJob.status === 'running' || benchJob.status === 'queued') && (
            <div className="mt-4">
              <div className="mb-1 flex justify-between text-[0.84rem]"><span className="font-semibold">{benchJob.stage}</span><span className="tabular text-muted">{benchJob.done}/{benchJob.total}</span></div>
              <ProgressBar value={benchJob.done} total={benchJob.total || 1} tone="tape" />
            </div>
          )}
          {benchJob?.status === 'failed' && <ErrorNote>{benchJob.error}</ErrorNote>}
        </Panel>
        <Panel title="How the figures are calculated">
          <dl className="space-y-3 text-[0.86rem]">
            <div><dt className="font-semibold">Speedup</dt><dd className="font-mono text-[0.82rem] text-muted">S = T<sub>sequential</sub> / T<sub>parallel</sub></dd></div>
            <div><dt className="font-semibold">Efficiency</dt><dd className="font-mono text-[0.82rem] text-muted">E = S / p × 100%</dd></div>
            <div><dt className="font-semibold">Processing units p</dt>
              <dd className="text-muted">OpenMP: threads. MPI: worker processes (the master only coordinates). Hybrid: workers × threads.</dd></div>
          </dl>
        </Panel>
      </div>

      {!b ? (
        <Panel className="mt-4"><Empty icon={Gauge} title="No benchmark results for this case">Start a benchmark above. With 3 runs per configuration it takes about a minute for 500 MB of evidence.</Empty></Panel>
      ) : (<>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          {done.length > 1 && (
            <select value={b.id} onChange={(e) => setSelId(Number(e.target.value))} className={`${inputCls} h-8.5 w-auto`}>
              {done.map((x) => <option key={x.id} value={x.id}>Benchmark #{x.id} · {fmtTs(x.created_at)}</option>)}
            </select>
          )}
          <span className="text-[0.84rem] text-muted">Benchmark #{b.id}: {b.file_count} files, {fmtBytes(b.total_bytes)}, {b.cpu_count} logical CPUs, {b.config.repeats} runs each</span>
          {b.consistent
            ? <Badge tone="ok" icon={CheckCircle2}>All engines produced identical results</Badge>
            : <Badge tone="bad" icon={XCircle}>Results differ between engines</Badge>}
        </div>

        <div className="mt-4 grid gap-4 xl:grid-cols-2">
          <Panel title="Median processing time (lower is better)">
            <div className="h-[300px]">
              <ResponsiveContainer>
                <BarChart data={res} margin={{ left: -6, right: 8, top: 18 }}>
                  <CartesianGrid vertical={false} stroke="#e6eaee" />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#1b2430' }} interval={0} angle={-20} textAnchor="end" height={54} />
                  <YAxis tick={{ fontSize: 11, fill: '#5f6b7a' }} unit="s" />
                  <Tooltip formatter={(v) => [`${v.toFixed(3)} s`, 'Median']} />
                  <Bar dataKey="processing_s" radius={[3, 3, 0, 0]} label={{ position: 'top', fontSize: 10.5, fill: '#5f6b7a', formatter: (v) => v.toFixed(2) }}>
                    {res.map((r) => <Cell key={r.label} fill={MODE_COLOR[r.mode]} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Panel>
          <Panel title="Speedup against processing units">
            <div className="h-[300px]">
              <ResponsiveContainer>
                <LineChart data={scaleData} margin={{ left: -6, right: 16, top: 10 }}>
                  <CartesianGrid stroke="#e6eaee" />
                  <XAxis dataKey="units" type="number" domain={[1, 'dataMax']} allowDecimals={false} tick={{ fontSize: 11, fill: '#5f6b7a' }} label={{ value: 'Processing units', position: 'insideBottom', offset: -2, fontSize: 11, fill: '#5f6b7a' }} height={40} />
                  <YAxis tick={{ fontSize: 11, fill: '#5f6b7a' }} unit="×" />
                  <Tooltip formatter={(v, n) => [`${Number(v).toFixed(2)}×`, n]} />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <ReferenceLine y={1} stroke="#9aa6b2" strokeDasharray="3 3" />
                  <Line dataKey="ideal" name="Ideal (linear)" stroke="#c4ccd5" strokeDasharray="5 4" dot={false} />
                  <Line dataKey="openmp" name="OpenMP" stroke={MODE_COLOR.openmp} strokeWidth={2.2} connectNulls />
                  <Line dataKey="mpi" name="MPI" stroke={MODE_COLOR.mpi} strokeWidth={2.2} connectNulls />
                  <Line dataKey="hybrid" name="Hybrid" stroke={MODE_COLOR.hybrid} strokeWidth={0} dot={{ r: 5, fill: MODE_COLOR.hybrid }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Panel>
        </div>

        <Panel className="mt-4" title="Measured results" pad={false}>
          <Table rowKey="label" rows={res} columns={[
            { key: 'label', label: 'Configuration', render: (r) => <span className="flex items-center gap-2 font-semibold"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: MODE_COLOR[r.mode] }} />{r.label}</span> },
            { key: 'units', label: 'Units p', align: 'right' },
            { key: 'processing_s', label: 'Median time', align: 'right', render: (r) => fmtSec(r.processing_s) },
            { key: 'range', label: 'Fastest to slowest run', align: 'right', render: (r) => `${r.min_s.toFixed(3)} to ${r.max_s.toFixed(3)} s` },
            { key: 'wall_s', label: 'Wall incl. launch', align: 'right', render: (r) => fmtSec(r.wall_s) },
            { key: 'speedup', label: 'Speedup', align: 'right', render: (r) => <span className="font-semibold">{r.speedup.toFixed(2)}×</span> },
            { key: 'efficiency', label: 'Efficiency', align: 'right', render: (r) => `${r.efficiency.toFixed(0)}%` },
            { key: 'cpp', label: 'vs C++ 1 thread', align: 'right', render: (r) => r.speedup_vs_cpp1 ? `${r.speedup_vs_cpp1.toFixed(2)}× · ${r.efficiency_vs_cpp1.toFixed(0)}%` : '—' },
          ]} />
          <div className="space-y-1.5 border-t border-line px-4 py-3 text-[0.82rem] leading-relaxed text-muted">
            <p>Speedup and efficiency are measured against the sequential Python run. The last column measures OpenMP against its own single-thread C++ run, which isolates how well the threads scale.</p>
            <p>The OpenMP engine extracts DOCX and PDF text in a sequential Python step after the parallel loop. By Amdahl's law, that serial step limits its speedup.</p>
            <p>Efficiency above 100% at p = 1 is run-to-run timing variation (CPU boost, background load). Use more runs per configuration to reduce it.</p>
          </div>
        </Panel>
      </>)}
    </Page>
  )
}
