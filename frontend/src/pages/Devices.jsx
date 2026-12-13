import { ArrowRightLeft, HardDrive, Laptop, Plus, Smartphone, Usb } from 'lucide-react'
import { useState } from 'react'
import { api } from '../api'
import { Badge, Button, Empty, ErrorNote, Field, inputCls, NoCase, Page, Panel, Table } from '../components/ui'
import { fmtTs } from '../format'
import { useApp, useLoad } from '../store'

export const DEVICE_TYPES = ['Laptop', 'Desktop computer', 'Mobile phone', 'Tablet', 'USB stick', 'External hard disk', 'Memory card', 'Other']

export function deviceIcon(type) {
  if (!type) return HardDrive
  if (/phone|tablet/i.test(type)) return Smartphone
  if (/usb|card/i.test(type)) return Usb
  if (/laptop|desktop|computer/i.test(type)) return Laptop
  return HardDrive
}

const EMPTY = { label: '', device_type: 'Mobile phone', make: '', model: '', serial: '', seal_number: '', seized_from: '',
  seized_at: '', seized_by: '', seizure_location: '', condition: '', notes: '' }

function NewDevice({ caseId, onDone }) {
  const { user } = useApp()
  const [f, setF] = useState({ ...EMPTY, seized_by: user?.full_name || '' })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const set = (k) => ({ value: f[k], onChange: (e) => setF({ ...f, [k]: e.target.value }) })
  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    try {
      await api(`/cases/${caseId}/devices`, { method: 'POST', body: f })
      setF({ ...EMPTY, seized_by: f.seized_by, seized_from: f.seized_from, seizure_location: f.seizure_location })
      onDone()
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  }
  return (
    <form onSubmit={submit} className="space-y-3">
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      <div className="grid grid-cols-2 gap-3">
        <div className="col-span-2"><Field label="Label" hint="How the device is named across the case, e.g. 'Suspect phone - Samsung A54'">
          <input className={inputCls} {...set('label')} required /></Field></div>
        <Field label="Type"><select className={inputCls} {...set('device_type')}>{DEVICE_TYPES.map((t) => <option key={t}>{t}</option>)}</select></Field>
        <Field label="Seal number"><input className={inputCls} {...set('seal_number')} placeholder="S-001" /></Field>
        <Field label="Make"><input className={inputCls} {...set('make')} /></Field>
        <Field label="Model"><input className={inputCls} {...set('model')} /></Field>
        <div className="col-span-2"><Field label="Serial / IMEI"><input className={`${inputCls} font-mono`} {...set('serial')} /></Field></div>
        <Field label="Seized from"><input className={inputCls} {...set('seized_from')} placeholder="Name of the person" /></Field>
        <Field label="Seized by"><input className={inputCls} {...set('seized_by')} /></Field>
        <Field label="Seized at"><input type="datetime-local" className={inputCls} {...set('seized_at')} /></Field>
        <Field label="Location"><input className={inputCls} {...set('seizure_location')} /></Field>
        <div className="col-span-2"><Field label="Condition and notes">
          <textarea className={`${inputCls} h-16 py-2`} {...set('notes')} placeholder="Screen cracked, powered off, SIM removed, Faraday bag…" /></Field></div>
      </div>
      <Button type="submit" icon={Plus} loading={busy}>Record seized device</Button>
    </form>
  )
}

function Transfer({ caseId, devices, onDone }) {
  const { user } = useApp()
  const [f, setF] = useState({ device_id: '', action: 'transfer', from_person: user?.full_name || '', to_person: '', purpose: '', location: '' })
  const [error, setError] = useState(null)
  const set = (k) => ({ value: f[k], onChange: (e) => setF({ ...f, [k]: e.target.value }) })
  const submit = async (e) => {
    e.preventDefault()
    try {
      await api(`/cases/${caseId}/custody`, { method: 'POST', body: { ...f, device_id: Number(f.device_id) } })
      setF({ ...f, to_person: '', purpose: '' })
      onDone()
    } catch (err) { setError(err.message) }
  }
  return (
    <form onSubmit={submit} className="space-y-3">
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      <Field label="Device"><select className={inputCls} {...set('device_id')} required>
        <option value="">Choose a device…</option>
        {devices.map((d) => <option key={d.id} value={d.id}>{d.label}{d.seal_number ? ` (seal ${d.seal_number})` : ''}</option>)}
      </select></Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Action"><select className={inputCls} {...set('action')}>
          {['transfer', 'examination', 'returned to store', 'sent to court', 'released'].map((a) => <option key={a}>{a}</option>)}
        </select></Field>
        <Field label="Location"><input className={inputCls} {...set('location')} placeholder="Evidence store, lab…" /></Field>
        <Field label="Handed over by"><input className={inputCls} {...set('from_person')} required /></Field>
        <Field label="Received by"><input className={inputCls} {...set('to_person')} required /></Field>
      </div>
      <Field label="Purpose"><input className={inputCls} {...set('purpose')} placeholder="Forensic imaging, court hearing…" /></Field>
      <Button type="submit" variant="secondary" icon={ArrowRightLeft} disabled={!devices.length}>Record handover</Button>
    </form>
  )
}

export default function Devices() {
  const { caseId, currentCase } = useApp()
  const { data: devices, reload } = useLoad(() => (caseId ? api(`/cases/${caseId}/devices`) : Promise.resolve([])), [caseId])
  const { data: custody, reload: reloadC } = useLoad(() => (caseId ? api(`/cases/${caseId}/custody`) : Promise.resolve([])), [caseId])
  if (!currentCase) return <Page title="Seized devices"><NoCase /></Page>
  const ds = devices || []
  const done = () => { reload(); reloadC() }

  return (
    <Page title="Seized devices and custody"
      intro="Record every device taken into evidence with its seal number, then log each time it changes hands. The custody log goes into the court report unchanged.">
      <div className="grid gap-4 xl:grid-cols-[1fr_400px]">
        <div className="space-y-4">
          {ds.length === 0 ? (
            <Panel><Empty icon={Smartphone} title="No devices recorded">Record each seized phone, laptop or storage device. Evidence and disk images can then be filed under the device they came from.</Empty></Panel>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {ds.map((d) => {
                const Icon = deviceIcon(d.device_type)
                return (
                  <section key={d.id} className="rounded-lg border border-line bg-panel">
                    <div className="flex items-start gap-3 border-b border-line px-4 py-3">
                      <span className="mt-0.5 rounded-md bg-navy p-2 text-tape"><Icon size={18} /></span>
                      <div className="min-w-0 flex-1">
                        <div className="font-semibold leading-tight">{d.label}</div>
                        <div className="text-[0.8rem] text-muted">{[d.device_type, d.make, d.model].filter(Boolean).join(' · ')}</div>
                      </div>
                      {d.seal_number && <span className="rounded border-2 border-dashed border-tape px-2 py-0.5 font-mono text-[0.78rem] font-bold text-[#8a5f00]">{d.seal_number}</span>}
                    </div>
                    <dl className="grid grid-cols-[110px_1fr] gap-x-3 gap-y-1 px-4 py-3 text-[0.82rem]">
                      <dt className="text-muted">Serial / IMEI</dt><dd className="break-all font-mono">{d.serial || '—'}</dd>
                      <dt className="text-muted">Seized from</dt><dd>{d.seized_from || '—'}</dd>
                      <dt className="text-muted">Seized by</dt><dd>{d.seized_by || '—'}{d.seized_at ? `, ${d.seized_at.replace('T', ' ')}` : ''}</dd>
                      <dt className="text-muted">Location</dt><dd>{d.seizure_location || '—'}</dd>
                      {d.notes && <><dt className="text-muted">Notes</dt><dd>{d.notes}</dd></>}
                      <dt className="text-muted">Evidence</dt>
                      <dd className="flex gap-1.5"><Badge tone={d.files ? 'steel' : 'neutral'}>{d.files} files</Badge>{d.images > 0 && <Badge tone="steel">{d.images} disk image{d.images > 1 ? 's' : ''}</Badge>}</dd>
                    </dl>
                  </section>
                )
              })}
            </div>
          )}
          <Panel title="Chain of custody" pad={false}>
            <Table rows={custody || []} empty="No custody entries yet." columns={[
              { key: 'ts', label: 'Time', render: (c) => <span className="whitespace-nowrap">{fmtTs(c.ts)}</span> },
              { key: 'device', label: 'Device', render: (c) => <span className="font-medium">{c.device}</span> },
              { key: 'action', label: 'Action', render: (c) => <Badge tone={c.action === 'seized' ? 'tape' : 'neutral'}>{c.action}</Badge> },
              { key: 'from_person', label: 'From' },
              { key: 'to_person', label: 'To' },
              { key: 'purpose', label: 'Purpose' },
              { key: 'location', label: 'Location' },
              { key: 'user', label: 'Recorded by', render: (c) => <span className="text-muted">{c.user}</span> },
            ]} />
          </Panel>
        </div>
        <div className="space-y-4">
          <Panel title="Record a seized device"><NewDevice caseId={caseId} onDone={done} /></Panel>
          <Panel title="Hand over a device"><Transfer caseId={caseId} devices={ds} onDone={done} /></Panel>
        </div>
      </div>
    </Page>
  )
}
