import { Cpu, Server } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { Badge, Button, Empty, Page, Panel, ProgressBar, Stat } from '../components/ui'
import { fmtBytes, fmtNum, fmtSec, fmtTs, MODE_LABEL } from '../format'

const STATE_TONE = { busy: 'tape', done: 'ok', starting: 'neutral', idle: 'neutral' }

function Topology({ workers, live }) {
  // master at the top; a line to each worker, drawn in amber while busy
  const n = workers.length
  const w = Math.max(320, n * 120)
  return (
    <svg viewBox={`0 0 ${w} 150`} className="h-[150px] w-full" role="img" aria-label={`Master process connected to ${n} workers`}>
      {workers.map((wk, i) => {
        const x = (w / n) * (i + 0.5)
        const busy = wk.state === 'busy'
        return (
          <g key={wk.id}>
            <line x1={w / 2} y1={42} x2={x} y2={108} stroke={busy ? '#E0A526' : '#c4ccd5'} strokeWidth={busy ? 2.5 : 1.5}
              strokeDasharray={busy && live ? '6 5' : undefined}>
              {busy && live && <animate attributeName="stroke-dashoffset" from="22" to="0" dur="0.8s" repeatCount="indefinite" />}
            </line>
            <rect x={x - 46} y={108} width={92} height={32} rx={6} fill={busy ? '#fbf1d9' : wk.state === 'done' ? '#e3f2ea' : '#fff'} stroke={busy ? '#E0A526' : '#d8dee5'} />
            <text x={x} y={128} textAnchor="middle" fontSize="12" fontWeight="600" fill="#1b2430">
              {wk.kind === 'thread' ? `Thread ${wk.id}` : `Rank ${wk.id}`}
            </text>
          </g>
        )
      })}
      <rect x={w / 2 - 70} y={10} width={140} height={34} rx={6} fill="#16313f" />
      <text x={w / 2} y={32} textAnchor="middle" fontSize="12.5" fontWeight="700" fill="#fff">
        {workers[0]?.kind === 'thread' ? 'OpenMP team' : 'Master · rank 0'}
      </text>
    </svg>
  )
}

export default function Workers() {
  const [m, setM] = useState(null)
  useEffect(() => {
    let t
    let stop = false
    const tick = async () => {
      try {
        const d = await api('/monitor')
        if (!stop) setM(d)
        t = setTimeout(tick, d.active ? 600 : 3000)
      } catch { t = setTimeout(tick, 4000) }
    }
    tick()
    return () => { stop = true; clearTimeout(t) }
  }, [])
  if (!m) return <Page title="MPI worker monitoring" />

  const live = m.active?.live
  const source = live ? {
    title: `Live: ${m.active.title}`, workers: live.workers || [], done: live.done, total: live.total,
    mode: live.mode, processes: live.processes, threads: live.threads, detail: null,
  } : m.last_mpi_run ? {
    title: `Last MPI run #${m.last_mpi_run.id} · ${m.last_mpi_run.case_name || ''} · ${fmtTs(m.last_mpi_run.finished_at)}`,
    workers: m.last_mpi_run.workers, done: m.last_mpi_run.file_count, total: m.last_mpi_run.file_count, mode: m.last_mpi_run.mode,
    processes: m.last_mpi_run.processes, threads: m.last_mpi_run.threads, detail: m.last_mpi_run.detail, processing_s: m.last_mpi_run.processing_s,
  } : null

  const workers = source?.workers || []
  const busyCount = workers.filter((w) => w.state === 'busy').length
  const maxBusy = Math.max(...workers.map((w) => w.busy_s || 0), 0.0001)
  const balance = workers.length > 1 ? (workers.reduce((a, w) => a + (w.busy_s || 0), 0) / workers.length) / maxBusy * 100 : 100

  return (
    <Page title="MPI worker monitoring"
      intro="The master process (rank 0) hands batches of files to whichever worker is free, then gathers each worker's results. This page updates live while a parallel job runs.">
      {!source ? (
        <Panel><Empty icon={Server} title="No MPI run yet" action={<Link to="/analysis"><Button>Run an MPI analysis</Button></Link>}>
          Start an MPI or hybrid analysis and its workers appear here as they work.
          {m.mpiexec ? '' : ' mpiexec was not found; set its path in Settings.'}
        </Empty></Panel>
      ) : (<>
        <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat icon={Cpu} label={live ? 'Active workers' : 'Workers used'} value={live ? `${busyCount} / ${workers.length}` : workers.length}
            sub={`${MODE_LABEL[source.mode]}${source.mode === 'hybrid' ? `, ${source.threads} threads each` : ''}`} tone={live ? 'tape' : 'ink'} />
          <Stat label="Files processed" value={`${fmtNum(source.done)} / ${fmtNum(source.total)}`} sub={live ? 'In progress' : 'Complete'} />
          <Stat label="Processing time" value={live ? '…' : fmtSec(source.processing_s)} sub={source.detail ? `${source.detail.chunks} batches of up to ${source.detail.chunk_size} files` : ''} />
          <Stat label="Load balance" value={`${balance.toFixed(0)}%`} sub="Average worker busy time ÷ busiest worker" tone={balance > 85 ? 'ok' : 'tape'} />
        </div>

        <Panel title={source.title} aside={live ? <Badge tone="tape"><span className="live-dot mr-1 inline-block h-1.5 w-1.5 rounded-full bg-tape" />Live</Badge> : null}>
          <Topology workers={workers} live={!!live} />
          {live && <div className="mt-2"><ProgressBar value={source.done} total={source.total || 1} tone="tape" /></div>}
        </Panel>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {workers.map((w) => (
            <div key={w.id} className="rounded-lg border border-line bg-panel p-4">
              <div className="flex items-center justify-between">
                <span className="font-semibold">{w.kind === 'thread' ? `Thread ${w.id}` : `Worker rank ${w.id}`}</span>
                <Badge tone={STATE_TONE[w.state] || 'neutral'}>{w.state}</Badge>
              </div>
              <div className="mt-1 text-[0.76rem] text-muted">{w.pid ? `PID ${w.pid}` : ''}{w.host ? ` · ${w.host}` : ''}</div>
              <dl className="mt-3 grid grid-cols-2 gap-y-1.5 text-[0.84rem]">
                <dt className="text-muted">Files</dt><dd className="text-right font-semibold tabular">{fmtNum(w.files)}</dd>
                <dt className="text-muted">Data</dt><dd className="text-right tabular">{fmtBytes(w.bytes)}</dd>
                <dt className="text-muted">Busy time</dt><dd className="text-right tabular">{fmtSec(w.busy_s)}</dd>
                {w.chunks != null && (<><dt className="text-muted">Batches</dt><dd className="text-right tabular">{w.chunks}</dd></>)}
              </dl>
              <div className="mt-3"><ProgressBar value={w.busy_s || 0} total={maxBusy} /></div>
              {w.current && <div className="mt-2 truncate text-[0.76rem] text-muted" title={w.current}>Working on {w.current}</div>}
            </div>
          ))}
        </div>

        {workers.length > 0 && (
          <Panel className="mt-4" title="Work distribution">
            <div className="h-[230px]">
              <ResponsiveContainer>
                <BarChart data={workers.map((w) => ({ name: w.kind === 'thread' ? `T${w.id}` : `Rank ${w.id}`, files: w.files, busy: Number((w.busy_s || 0).toFixed(3)) }))} margin={{ left: -10, right: 10, top: 4 }}>
                  <CartesianGrid vertical={false} stroke="#e6eaee" />
                  <XAxis dataKey="name" tick={{ fontSize: 12, fill: '#1b2430' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#5f6b7a' }} />
                  <Tooltip />
                  <Bar dataKey="files" name="Files processed" fill="#3b6e8f" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <p className="mt-2 text-[0.82rem] text-muted">
              Workers that finish early ask the master for the next batch (dynamic scheduling), so file counts differ while busy times stay close.
              {source.detail?.mpi_library ? ` MPI library: ${source.detail.mpi_library}.` : ''}
            </p>
          </Panel>
        )}
      </>)}
    </Page>
  )
}
