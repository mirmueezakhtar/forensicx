import { Disc3, Gauge, HardDriveDownload, Play, ShieldAlert } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { Badge, Button, Empty, ErrorNote, Field, HashStrip, inputCls, IntegrityBadge, NoCase, Page, Panel, Segmented, Table } from '../components/ui'
import { fmtBytes, fmtSec, fmtTs } from '../format'
import { useApp, useLoad } from '../store'

const MODES = [
  { value: 'sequential', label: 'Sequential' },
  { value: 'openmp', label: 'OpenMP' },
  { value: 'mpi', label: 'MPI' },
  { value: 'hybrid', label: 'Hybrid' },
]
const MODE_COLOR = { sequential: '#7d8b98', openmp: '#2f6f8f', mpi: '#16313f', hybrid: '#e0a526' }

function runLabel(r) {
  if (r.mode === 'sequential') return 'Sequential'
  if (r.mode === 'openmp') return `OpenMP ${r.threads}T`
  if (r.mode === 'mpi') return `MPI ${r.processes - 1}W`
  return `Hybrid ${r.processes - 1}W×${r.threads}T`
}

/** Byte map of the image: where each recovered file sat. */
function ImageMap({ image, files }) {
  return (
    <div>
      <div className="relative h-9 overflow-hidden rounded-md border border-line bg-[repeating-linear-gradient(90deg,#eef1f4_0,#eef1f4_6px,#e5e9ee_6px,#e5e9ee_12px)]">
        {files.map((f) => (
          <div key={f.id} title={`${f.name} · offset ${f.carved_offset.toLocaleString()}`}
            className="absolute top-0 h-full bg-tape ring-1 ring-[#9a6c06]"
            style={{ left: `${(f.carved_offset / image.size) * 100}%`, width: `max(3px, ${(f.size / image.size) * 100}%)` }} />
        ))}
      </div>
      <div className="mt-1 flex justify-between font-mono text-[0.72rem] text-muted"><span>0</span><span>{fmtBytes(image.size / 2)}</span><span>{fmtBytes(image.size)}</span></div>
    </div>
  )
}

export default function Carving() {
  const { caseId, currentCase, submitJob, jobRunning } = useApp()
  const { data: images } = useLoad(() => (caseId ? api(`/cases/${caseId}/images`) : Promise.resolve([])), [caseId])
  const { data: devices } = useLoad(() => (caseId ? api(`/cases/${caseId}/devices`) : Promise.resolve([])), [caseId])
  const { data: runs } = useLoad(() => (caseId ? api(`/cases/${caseId}/carve-runs`) : Promise.resolve([])), [caseId])
  const { data: evidence } = useLoad(() => (caseId ? api(`/cases/${caseId}/evidence`) : Promise.resolve([])), [caseId])
  const [path, setPath] = useState('')
  const [deviceId, setDeviceId] = useState('')
  const [mode, setMode] = useState('openmp')
  const [sel, setSel] = useState(null)
  const [error, setError] = useState(null)

  const imgs = images || []
  const image = imgs.find((i) => i.id === sel) || imgs[0]
  const carved = useMemo(() => (evidence || []).filter((f) => f.source === 'carved' && image && f.image_id === image.id), [evidence, image])
  const bench = useMemo(() => {
    const rs = (runs || []).filter((r) => r.benchmark && image && r.image_id === image.id)
    const seen = new Set()
    const out = []
    for (const r of rs) { // newest first: keep the latest run of each configuration
      const k = `${r.mode}-${r.processes}-${r.threads}`
      if (!seen.has(k)) { seen.add(k); out.push(r) }
    }
    const order = { sequential: 0, openmp: 1, mpi: 2, hybrid: 3 }
    out.sort((a, b) => order[a.mode] - order[b.mode] || a.units - b.units)
    const base = out.find((r) => r.mode === 'sequential')?.scan_s
    return out.map((r) => ({ ...r, label: runLabel(r), speedup: base ? base / r.scan_s : null, efficiency: base ? (base / r.scan_s / r.units) * 100 : null }))
  }, [runs, image])

  if (!currentCase) return <Page title="Deleted file recovery"><NoCase /></Page>

  const run = async (p, body) => { setError(null); try { await submitJob(p, body) } catch (e) { setError(e.message) } }

  return (
    <Page title="Deleted file recovery"
      intro="When a file is deleted, its bytes usually stay on the disk until they are overwritten. File carving scans a raw disk image for file headers, checks each file's internal structure, and copies out every complete file. The scan is split across OpenMP threads and MPI processes.">
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
        <Panel title="Disk images" pad={false}>
          <Table rows={imgs} selected={image?.id} onRowClick={(i) => setSel(i.id)} empty="No disk images registered." columns={[
            { key: 'path', label: 'Image', render: (i) => <div><div className="break-all font-medium">{i.path.split(/[\\/]/).pop()}</div><div className="text-[0.76rem] text-muted">{i.device || 'No device'}</div></div> },
            { key: 'size', label: 'Size', align: 'right', render: (i) => fmtBytes(i.size) },
            { key: 'sha256', label: 'Acquisition SHA-256', render: (i) => <HashStrip hash={i.sha256} size="sm" /> },
            { key: 'integrity_status', label: 'Integrity', render: (i) => <IntegrityBadge status={i.integrity_status} /> },
            { key: 'carved_count', label: 'Recovered', align: 'right', render: (i) => i.last_carve_at ? i.carved_count : '—' },
          ]} />
        </Panel>
        <Panel title="Register a disk image">
          <p className="mb-3 text-[0.82rem] leading-relaxed text-muted">A raw image (.dd, .img, .raw) made with a write blocker. It is hashed now, before any carving, and opened read-only.</p>
          <div className="space-y-3">
            <Field label="Image path on this machine"><input className={`${inputCls} font-mono text-[0.82rem]`} value={path} onChange={(e) => setPath(e.target.value)} placeholder="C:\Evidence\usb_stick.dd" /></Field>
            <Field label="Seized device"><select className={inputCls} value={deviceId} onChange={(e) => setDeviceId(e.target.value)}>
              <option value="">Not linked to a device</option>
              {(devices || []).map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
            </select></Field>
            <Button icon={HardDriveDownload} disabled={!path || jobRunning}
              onClick={() => run(`/cases/${caseId}/images`, { path, device_id: deviceId ? Number(deviceId) : null }).then(() => setPath(''))}>Register and hash</Button>
          </div>
        </Panel>
      </div>

      {image && (<>
        <Panel className="mt-4" title={`Carve ${image.path.split(/[\\/]/).pop()}`}
          aside={<div className="flex flex-wrap items-center gap-2">
            <Segmented value={mode} onChange={setMode} options={MODES} />
            <Button icon={Play} disabled={jobRunning} onClick={() => run(`/images/${image.id}/carve`, { mode })}>Recover files</Button>
            <Button variant="secondary" icon={Gauge} disabled={jobRunning} onClick={() => run(`/images/${image.id}/carve-benchmark`, { repeats: 3 })}>Benchmark all modes</Button>
          </div>}>
          {carved.length ? <ImageMap image={image} files={carved} /> : (
            <p className="text-[0.86rem] text-muted">No files recovered from this image yet. Choose an execution mode and press Recover files.</p>
          )}
        </Panel>

        {carved.length > 0 && (
          <Panel className="mt-4" pad={false} title={`Recovered files (${carved.length})`}
            aside={<span className="text-[0.8rem] text-muted">Added to the case as evidence; run an analysis to search and hash-check them</span>}>
            <Table rows={carved} columns={[
              { key: 'name', label: 'Recovered file', render: (f) => <span className="font-medium">{f.name}</span> },
              { key: 'carved_offset', label: 'Offset', align: 'right', render: (f) => <span className="font-mono">{f.carved_offset.toLocaleString()}</span> },
              { key: 'type_desc', label: 'Type', render: (f) => f.type_desc || f.ext.toUpperCase() },
              { key: 'size', label: 'Size', align: 'right', render: (f) => fmtBytes(f.size) },
              { key: 'sha', label: 'SHA-256', render: (f) => <HashStrip hash={f.sha256 || f.ingest_sha256} size="sm" /> },
              { key: 'flag', label: 'Hash set', render: (f) => f.hash_flag ? <Badge tone={f.hash_flag.kind === 'known_bad' ? 'bad' : 'ok'} icon={f.hash_flag.kind === 'known_bad' ? ShieldAlert : undefined}>{f.hash_flag.kind === 'known_bad' ? 'Known bad' : 'Known good'}</Badge> : '—' },
              { key: 'kw', label: 'Keyword hits', align: 'right', render: (f) => f.keyword_hits || '—' },
            ]} />
          </Panel>
        )}

        <div className="mt-4 grid gap-4 xl:grid-cols-[1.1fr_1fr]">
          <Panel title="Carving speedup by execution mode">
            {bench.length > 1 ? (<>
              <div className="h-[260px]">
                <ResponsiveContainer>
                  <BarChart data={bench} margin={{ left: -6, right: 8, top: 10 }}>
                    <CartesianGrid vertical={false} stroke="#e3e8ed" />
                    <XAxis dataKey="label" tick={{ fontSize: 11 }} interval={0} />
                    <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => `${v}×`} />
                    <Tooltip formatter={(v) => [`${Number(v).toFixed(2)}×`, 'Speedup']} />
                    <Bar dataKey="speedup" radius={[3, 3, 0, 0]}>
                      {bench.map((r) => <Cell key={r.id} fill={MODE_COLOR[r.mode]} />)}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <p className="mt-2 text-[0.78rem] text-muted">Speedup = sequential scan time ÷ parallel scan time, median of the benchmark runs. Every configuration must find the same files.</p>
            </>) : <Empty icon={Gauge} title="No carving benchmark yet">Benchmark all modes runs the same carving sequentially, with OpenMP threads, MPI processes and both, and measures the scan time of each.</Empty>}
          </Panel>
          <Panel title="Carving runs" pad={false}>
            <Table maxHeight={330} rows={(runs || []).filter((r) => r.image_id === image.id)} empty="No runs yet." columns={[
              { key: 'label', label: 'Configuration', render: (r) => <span className="font-medium">{runLabel(r)}</span> },
              { key: 'units', label: 'Units', align: 'right' },
              { key: 'scan_s', label: 'Scan', align: 'right', render: (r) => fmtSec(r.scan_s) },
              { key: 'speed', label: 'Throughput', align: 'right', render: (r) => r.scan_s ? `${(image.size / 1048576 / r.scan_s).toFixed(0)} MB/s` : '—' },
              { key: 'files', label: 'Files', align: 'right' },
              { key: 'k', label: '', render: (r) => r.benchmark ? <Badge tone="steel">benchmark</Badge> : <Badge>recovery</Badge> },
              { key: 'started_at', label: 'When', render: (r) => <span className="whitespace-nowrap text-muted">{fmtTs(r.started_at)}</span> },
            ]} />
          </Panel>
        </div>
      </>)}
      {!image && imgs.length === 0 && (
        <Panel className="mt-4"><Empty icon={Disc3} title="Register a disk image to recover deleted files">
          The demo dataset includes device_case\usb_stick.dd, a 256 MB image of a USB stick whose files were deleted.
        </Empty></Panel>
      )}
    </Page>
  )
}
