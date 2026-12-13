import { Copy, Cpu, FileSearch, Files, Gauge, HardDriveDownload, MapPin, ShieldAlert, ShieldCheck, Smartphone, Waypoints } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Badge, Button, Empty, Page, Panel, Stat, Table } from '../components/ui'
import { api } from '../api'
import { fmtBytes, fmtNum, fmtSec, fmtTs, MODE_LABEL } from '../format'
import { useApp, useLoad } from '../store'

function IntegrityMeter({ s }) {
  const total = s.files || 1
  const parts = [
    { k: 'verified', label: 'Verified', color: 'var(--color-ok)', n: s.verified },
    { k: 'modified', label: 'Modified', color: 'var(--color-bad)', n: s.modified },
    { k: 'missing', label: 'Missing', color: '#7a1d10', n: s.missing },
    { k: 'pending', label: 'Not yet verified', color: '#c4ccd5', n: s.pending },
  ]
  return (
    <div>
      <div className="flex h-3 overflow-hidden rounded-full bg-[#e3e8ed]">
        {parts.map((p) => p.n > 0 && <div key={p.k} style={{ width: `${(p.n / total) * 100}%`, background: p.color }} />)}
      </div>
      <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5">
        {parts.map((p) => (
          <div key={p.k} className="flex items-center gap-2 text-[0.84rem]">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: p.color }} />
            <span className="text-muted">{p.label}</span>
            <span className="ml-auto font-semibold tabular">{fmtNum(p.n)}</span>
          </div>
        ))}
      </div>
    </div>
  )
}

export default function Dashboard() {
  const { caseId, currentCase, job, jobRunning } = useApp()
  const { data } = useLoad(() => api(`/dashboard${caseId ? `?case_id=${caseId}` : ''}`), [caseId])
  if (!data) return <Page title="Overview" />
  const s = data.stats
  const b = data.benchmark
  const live = jobRunning && job?.live
  const activeWorkers = live ? (live.workers || []).filter((w) => w.state === 'busy').length : 0
  const seq = b?.results?.find((r) => r.mode === 'sequential')
  const best = b?.results?.filter((r) => r.mode !== 'sequential').sort((x, y) => x.processing_s - y.processing_s)[0]

  return (
    <Page title={currentCase ? currentCase.name : 'Overview'}
      intro={currentCase ? `Case #${currentCase.id} · ${currentCase.investigator || 'Unassigned'} · ${currentCase.source_type === 'folder' ? 'Registered folder' : 'Uploaded evidence'}` : 'Create a case and add evidence to begin an investigation.'}
      actions={<>
        <Link to="/evidence"><Button variant="secondary">Manage evidence</Button></Link>
        <Link to="/analysis"><Button icon={FileSearch}>Run analysis</Button></Link>
      </>}>
      {!s.files ? (
        <Panel><Empty icon={Files} title="No evidence in this case yet" action={<Link to="/evidence"><Button>Add evidence</Button></Link>}>
          Upload files or a folder, or register a folder on this machine. Each file is hashed as it arrives, before any analysis.
        </Empty></Panel>
      ) : (<>
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <Stat icon={Files} label="Evidence files" value={fmtNum(s.files)} sub={fmtBytes(s.bytes)} />
          <Stat icon={FileSearch} label="Analysed" value={fmtNum(s.analysed)} sub={`${Math.round((s.analysed / s.files) * 100)}% of evidence`} tone={s.analysed === s.files ? 'ok' : 'ink'} />
          <Stat icon={Copy} label="Duplicate copies" value={fmtNum(data.duplicates.extra)} sub={`in ${data.duplicates.groups} groups`} tone={data.duplicates.extra ? 'tape' : 'ink'} />
          <Stat icon={ShieldCheck} label="Integrity verified" value={fmtNum(s.verified)} sub={s.modified + s.missing ? `${s.modified + s.missing} failed verification` : 'No evidence altered'} tone={s.modified + s.missing ? 'bad' : 'ok'} />
          <Stat icon={Cpu} label="Active MPI workers" value={activeWorkers} sub={jobRunning ? job.stage : 'Idle'} tone={activeWorkers ? 'steel' : 'ink'} />
          <Stat icon={Gauge} label="Best speedup" value={best ? `${best.speedup.toFixed(2)}×` : '—'} sub={best ? `${best.label}, ${best.efficiency.toFixed(0)}% efficient` : 'Run a benchmark'} tone="steel" />
        </div>

        <div className="mt-4 grid gap-4 xl:grid-cols-[1.35fr_1fr]">
          <Panel title="Sequential versus parallel execution time"
            aside={b ? <span className="text-[0.78rem] text-muted">Benchmark #{b.id} · median of {b.results[0]?.times.length} runs</span> : null}>
            {b ? (<>
              <div className="h-[260px]">
                <ResponsiveContainer>
                  <BarChart data={b.results} layout="vertical" margin={{ left: 10, right: 40, top: 4, bottom: 4 }}>
                    <CartesianGrid horizontal={false} stroke="#e6eaee" />
                    <XAxis type="number" tick={{ fontSize: 12, fill: '#5f6b7a' }} unit=" s" />
                    <YAxis type="category" dataKey="label" width={120} tick={{ fontSize: 12, fill: '#1b2430' }} />
                    <Tooltip formatter={(v, n, p) => [`${v.toFixed(3)} s  (speedup ${p.payload.speedup.toFixed(2)}×)`, 'Median time']} />
                    <Bar dataKey="processing_s" radius={[0, 3, 3, 0]} label={{ position: 'right', fontSize: 11, fill: '#5f6b7a', formatter: (v) => v.toFixed(2) }}>
                      {b.results.map((r) => <Cell key={r.label} fill={r.mode === 'sequential' ? '#9aa6b2' : r.label === best?.label ? '#16313f' : '#3b6e8f'} />)}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <p className="mt-2 text-[0.82rem] text-muted">
                Sequential took {fmtSec(seq?.processing_s)}; the fastest configuration, {best?.label}, took {fmtSec(best?.processing_s)}.
                All configurations gave {b.consistent ? 'identical' : 'DIFFERENT'} results.
              </p>
            </>) : (
              <Empty icon={Gauge} title="No benchmark yet" action={<Link to="/performance"><Button variant="secondary">Open performance</Button></Link>}>
                The benchmark runs the same analysis sequentially and with MPI, OpenMP and both combined, then measures the speedup.
              </Empty>
            )}
          </Panel>

          <div className="grid gap-4">
            <Panel title="Evidence integrity"><IntegrityMeter s={s} /></Panel>
            <Panel title="Findings">
              <ul className="space-y-2.5 text-[0.88rem]">
                <li className="flex items-center justify-between"><Link to="/analysis?filter=mismatch" className="hover:underline">Extension does not match content</Link>
                  <Badge tone={s.mismatches ? 'tape' : 'neutral'}>{s.mismatches}</Badge></li>
                <li className="flex items-center justify-between"><Link to="/keywords" className="hover:underline">Files with keyword hits</Link>
                  <Badge tone={data.keyword_hits.files ? 'steel' : 'neutral'}>{fmtNum(data.keyword_hits.files)} files · {fmtNum(data.keyword_hits.total)} hits</Badge></li>
                <li className="flex items-center justify-between"><Link to="/duplicates" className="hover:underline">Duplicate groups</Link>
                  <Badge tone={data.duplicates.groups ? 'tape' : 'neutral'}>{data.duplicates.groups}</Badge></li>
                <li className="flex items-center justify-between"><Link to="/hashsets" className="inline-flex items-center gap-1.5 hover:underline"><ShieldAlert size={14} />Known-bad hash matches</Link>
                  <Badge tone={data.forensic.known_bad ? 'bad' : 'neutral'}>{data.forensic.known_bad}</Badge></li>
                <li className="flex items-center justify-between"><Link to="/devices" className="inline-flex items-center gap-1.5 hover:underline"><Smartphone size={14} />Seized devices</Link>
                  <Badge>{data.forensic.devices}</Badge></li>
                <li className="flex items-center justify-between"><Link to="/carving" className="inline-flex items-center gap-1.5 hover:underline"><HardDriveDownload size={14} />Deleted files recovered</Link>
                  <Badge tone={data.forensic.carved ? 'tape' : 'neutral'}>{data.forensic.carved}</Badge></li>
                <li className="flex items-center justify-between"><Link to="/artifacts" className="inline-flex items-center gap-1.5 hover:underline"><Waypoints size={14} />Device artifacts</Link>
                  <Badge tone={data.forensic.artifacts ? 'steel' : 'neutral'}>{data.forensic.artifacts}</Badge></li>
                <li className="flex items-center justify-between"><Link to="/artifacts" className="inline-flex items-center gap-1.5 hover:underline"><MapPin size={14} />Photos with GPS position</Link>
                  <Badge tone={data.forensic.gps_photos ? 'steel' : 'neutral'}>{data.forensic.gps_photos}</Badge></li>
              </ul>
            </Panel>
          </div>
        </div>

        <div className="mt-4 grid gap-4 xl:grid-cols-[1fr_1fr]">
          <Panel title="File types" pad={false}>
            <Table rowKey="type" maxHeight={300} rows={data.types} columns={[
              { key: 'type', label: 'Detected type' },
              { key: 'n', label: 'Files', align: 'right', render: (r) => fmtNum(r.n) },
              { key: 'bytes', label: 'Size', align: 'right', render: (r) => fmtBytes(r.bytes) },
            ]} />
          </Panel>
          <Panel title="Recent analysis runs" pad={false}>
            <Table rows={data.recent_runs} maxHeight={300} empty="No runs yet." columns={[
              { key: 'id', label: 'Run', render: (r) => `#${r.id}` },
              { key: 'mode', label: 'Mode', render: (r) => MODE_LABEL[r.mode] },
              { key: 'cfg', label: 'Config', render: (r) => r.mode === 'mpi' ? `${r.processes} procs` : r.mode === 'openmp' ? `${r.threads} threads` : r.mode === 'hybrid' ? `${r.processes}p × ${r.threads}t` : '1 process' },
              { key: 'processing_s', label: 'Time', align: 'right', render: (r) => r.status === 'done' ? fmtSec(r.processing_s) : <Badge tone={r.status === 'failed' ? 'bad' : 'steel'}>{r.status}</Badge> },
              { key: 'finished_at', label: 'Finished', render: (r) => fmtTs(r.finished_at) },
            ]} />
          </Panel>
        </div>

        <Panel title="Chain of custody log" className="mt-4" pad={false}>
          <Table rows={data.audit} maxHeight={280} columns={[
            { key: 'ts', label: 'Time', render: (r) => <span className="whitespace-nowrap">{fmtTs(r.ts)}</span> },
            { key: 'user', label: 'Investigator' },
            { key: 'action', label: 'Action', render: (r) => r.action.replaceAll('_', ' ') },
            { key: 'detail', label: 'Detail', className: 'text-muted' },
          ]} />
        </Panel>
      </>)}
    </Page>
  )
}
