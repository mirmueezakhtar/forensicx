import { FolderInput, FolderLock, FolderOpen, Plus, ShieldAlert, ShieldCheck, Trash2, Upload } from 'lucide-react'
import { useMemo, useRef, useState } from 'react'
import { api, uploadFiles } from '../api'
import { Badge, Button, Empty, ErrorNote, Field, HashStrip, inputCls, IntegrityBadge, Page, Panel, ProgressBar, Segmented, Table } from '../components/ui'
import { fmtBytes, fmtTs } from '../format'
import { useApp, useLoad } from '../store'

const CASE_TYPES = ['Data theft', 'Financial fraud', 'Online harassment', 'Child sexual abuse material', 'Hacking / unauthorised access',
  'Identity theft', 'Extortion / blackmail', 'Terror financing', 'Other']

function NewCase({ onCreated }) {
  const { user } = useApp()
  const blank = { name: '', description: '', fir_number: '', case_type: 'Data theft', offence: '', court: '', complainant: '', suspect: '', incident_date: '' }
  const [f, setF] = useState({ ...blank, investigator: user?.full_name || '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const set = (k) => ({ value: f[k], onChange: (e) => setF({ ...f, [k]: e.target.value }) })
  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      const c = await api('/cases', { method: 'POST', body: f })
      setF({ ...blank, investigator: f.investigator })
      onCreated(c)
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={submit} className="space-y-3">
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      <Field label="Case name"><input className={inputCls} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="e.g. Fraud inquiry 2026-114" required /></Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="FIR / reference no."><input className={inputCls} {...set('fir_number')} placeholder="114/2026" /></Field>
        <Field label="Case type"><select className={inputCls} {...set('case_type')}>
          {CASE_TYPES.map((t) => <option key={t}>{t}</option>)}
        </select></Field>
        <Field label="Offence / sections"><input className={inputCls} {...set('offence')} placeholder="PECA 2016 s.3, s.4" /></Field>
        <Field label="Incident date"><input type="date" className={inputCls} {...set('incident_date')} /></Field>
        <Field label="Complainant"><input className={inputCls} {...set('complainant')} /></Field>
        <Field label="Suspect"><input className={inputCls} {...set('suspect')} /></Field>
        <Field label="Court"><input className={inputCls} {...set('court')} /></Field>
        <Field label="Investigator"><input className={inputCls} {...set('investigator')} /></Field>
      </div>
      <Field label="Description">
        <textarea className={`${inputCls} h-20 py-2`} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} placeholder="Scope, authorisation reference, source of the evidence" />
      </Field>
      <Button type="submit" icon={Plus} loading={busy}>Create case</Button>
    </form>
  )
}

function AddEvidence({ c, onDone }) {
  const { submitJob, jobRunning } = useApp()
  const filesRef = useRef(null)
  const folderRef = useRef(null)
  const [progress, setProgress] = useState(null)
  const [path, setPath] = useState('')
  const [error, setError] = useState(null)
  const [deviceId, setDeviceId] = useState('')
  const { data: devices } = useLoad(() => api(`/cases/${c.id}/devices`), [c.id])

  const upload = async (fileList) => {
    const entries = Array.from(fileList).map((file) => ({ file, path: file.webkitRelativePath || file.name }))
    if (!entries.length) return
    setError(null)
    setProgress({ done: 0, total: entries.length })
    try {
      await uploadFiles(c.id, entries, (done, total) => setProgress({ done, total }), deviceId ? Number(deviceId) : null)
      onDone()
    } catch (e) { setError(e.message) } finally {
      setProgress(null)
      if (filesRef.current) filesRef.current.value = ''
      if (folderRef.current) folderRef.current.value = ''
    }
  }
  const register = async () => {
    setError(null)
    try { await submitJob(`/cases/${c.id}/register-folder`, { path, device_id: deviceId ? Number(deviceId) : null }); setPath('') } catch (e) { setError(e.message) }
  }

  return (
    <div className="space-y-5">
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      <Field label="Seized device" hint={devices?.length ? 'Files are filed under the device label, so one case can hold several devices.' : 'Record seized devices on the Devices page to file evidence under them.'}>
        <select className={inputCls} value={deviceId} onChange={(e) => setDeviceId(e.target.value)}>
          <option value="">Not linked to a device</option>
          {(devices || []).map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}
        </select>
      </Field>
      {(
        <div>
          <div className="mb-1 text-[0.88rem] font-semibold">Upload evidence</div>
          <p className="mb-3 text-[0.82rem] leading-relaxed text-muted">
            Each file is copied into the case store, hashed with SHA-256 as it arrives, and made read-only.
            The original modification time is kept.
          </p>
          <div className="flex flex-wrap gap-2">
            <input ref={filesRef} type="file" multiple hidden onChange={(e) => upload(e.target.files)} />
            <input ref={folderRef} type="file" hidden webkitdirectory="" directory="" multiple onChange={(e) => upload(e.target.files)} />
            <Button icon={Upload} onClick={() => filesRef.current.click()} disabled={!!progress}>Upload files</Button>
            <Button variant="secondary" icon={FolderOpen} onClick={() => folderRef.current.click()} disabled={!!progress}>Upload a folder</Button>
          </div>
          {progress && (
            <div className="mt-3">
              <div className="mb-1 flex justify-between text-[0.8rem] text-muted"><span>Uploading and hashing…</span><span className="tabular">{progress.done} / {progress.total}</span></div>
              <ProgressBar value={progress.done} total={progress.total} />
            </div>
          )}
        </div>
      )}
      {(
        <div className="border-t border-line pt-5">
          <div className="mb-1 text-[0.88rem] font-semibold">Or analyse a folder in place</div>
          <p className="mb-3 text-[0.82rem] leading-relaxed text-muted">
            For a device extraction or large dataset on this machine. Nothing is copied, and the files are only ever opened read-only.
          </p>
          <div className="flex gap-2">
            <input className={inputCls} value={path} onChange={(e) => setPath(e.target.value)} placeholder="C:\Evidence\Case114" />
            <Button variant="secondary" icon={FolderInput} onClick={register} disabled={!path || jobRunning}>Register</Button>
          </div>
        </div>
      )}
    </div>
  )
}

export default function Evidence() {
  const { cases, caseId, setCaseId, currentCase, refreshCases, revision } = useApp()
  const [q, setQ] = useState('')
  const [view, setView] = useState('all')
  const [error, setError] = useState(null)
  const { data: files, reload } = useLoad(() => (caseId ? api(`/cases/${caseId}/evidence`) : Promise.resolve([])), [caseId, revision])

  const shown = useMemo(() => {
    if (!files) return []
    const s = q.toLowerCase()
    let out = files
    if (view === 'alerts') out = out.filter((f) => f.hash_flag?.kind === 'known_bad')
    if (view === 'review') out = out.filter((f) => f.hash_flag?.kind !== 'known_good')
    if (view === 'carved') out = out.filter((f) => f.source === 'carved')
    return s ? out.filter((f) => f.rel_path.toLowerCase().includes(s) || (f.sha256 || f.ingest_sha256 || '').startsWith(s)) : out
  }, [files, q, view])

  const del = async (c) => {
    if (!window.confirm(`Delete case "${c.name}" and its analysis results?\nUploaded copies and recovered files are removed; registered folders and disk images are not touched.`)) return
    try { await api(`/cases/${c.id}`, { method: 'DELETE' }); await refreshCases() } catch (e) { setError(e.message) }
  }

  return (
    <Page title="Evidence management" intro="Open cases and the evidence acquired for each. Every file keeps its acquisition hash, so it can be checked for changes later.">
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
        <Panel title="Cases" pad={false}>
          <Table rows={cases} selected={caseId} onRowClick={(c) => setCaseId(c.id)} empty="No cases yet. Create one to start." columns={[
            { key: 'id', label: 'Case', render: (c) => <span className="font-semibold">#{c.id}</span> },
            { key: 'name', label: 'Name', render: (c) => <div><div className="font-semibold">{c.name}</div><div className="text-[0.76rem] text-muted">{[c.case_type, c.investigator].filter(Boolean).join(' · ')}</div></div> },
            { key: 'fir', label: 'FIR', render: (c) => c.fir_number ? <span className="font-mono text-[0.8rem]">{c.fir_number}</span> : <span className="text-muted">—</span> },
            { key: 'files', label: 'Files', align: 'right' },
            { key: 'bytes', label: 'Size', align: 'right', render: (c) => fmtBytes(c.bytes) },
            { key: 'status', label: 'Integrity', render: (c) => !c.files ? '—' : c.compromised ? <Badge tone="bad">{c.compromised} failed</Badge> : c.verified === c.files ? <Badge tone="ok">All verified</Badge> : <Badge>{c.verified}/{c.files}</Badge> },
            { key: 'created_at', label: 'Opened', render: (c) => fmtTs(c.created_at) },
            { key: 'x', label: '', render: (c) => <button onClick={(e) => { e.stopPropagation(); del(c) }} className="rounded p-1 text-muted hover:bg-bad-soft hover:text-bad" aria-label={`Delete case ${c.name}`}><Trash2 size={15} /></button> },
          ]} />
        </Panel>
        <div className="space-y-4">
          {currentCase && <Panel title={`Add evidence to #${currentCase.id}`}><AddEvidence c={currentCase} onDone={() => { reload(); refreshCases() }} /></Panel>}
          <Panel title="New case"><NewCase onCreated={async (c) => { await refreshCases(); setCaseId(c.id) }} /></Panel>
        </div>
      </div>

      {currentCase && (
        <Panel className="mt-4" pad={false} title={`Evidence in ${currentCase.name}`}
          aside={<div className="flex flex-wrap items-center gap-2">
            <Segmented value={view} onChange={setView} options={[{ value: 'all', label: 'All' }, { value: 'alerts', label: 'Hash alerts' }, { value: 'review', label: 'Hide known-good' }, { value: 'carved', label: 'Recovered' }]} />
            <input className={`${inputCls} h-8 max-w-[220px]`} placeholder="Filter by path or hash" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>}>
          {files && files.length === 0 ? (
            <Empty icon={FolderLock} title="No evidence acquired yet">Upload files or register a folder above.</Empty>
          ) : (
            <Table rows={shown} maxHeight={560} columns={[
              { key: 'rel_path', label: 'File', render: (f) => (
                <div>
                  <span className="break-all font-medium">{f.rel_path}</span>
                  <div className="mt-0.5 flex flex-wrap gap-1">
                    {f.source === 'carved' && <Badge tone="tape">recovered from image @ {f.carved_offset.toLocaleString()}</Badge>}
                    {f.hash_flag?.kind === 'known_bad' && <Badge tone="bad" icon={ShieldAlert}>known bad: {f.hash_flag.description || f.hash_flag.hashset}</Badge>}
                    {f.hash_flag?.kind === 'known_good' && <Badge tone="ok" icon={ShieldCheck}>known good</Badge>}
                  </div>
                </div>) },
              { key: 'device', label: 'Device', render: (f) => <span className="text-[0.8rem] text-muted">{f.device || '—'}</span> },
              { key: 'size', label: 'Size', align: 'right', render: (f) => fmtBytes(f.size) },
              { key: 'modified', label: 'Modified', render: (f) => <span className="whitespace-nowrap">{fmtTs(f.modified)}</span> },
              { key: 'ingest_sha256', label: 'Acquisition SHA-256', render: (f) => <HashStrip hash={f.ingest_sha256} size="sm" /> },
              { key: 'integrity_status', label: 'Integrity', render: (f) => <IntegrityBadge status={f.integrity_status} /> },
            ]} />
          )}
        </Panel>
      )}
    </Page>
  )
}
