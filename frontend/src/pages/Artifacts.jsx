import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { ArrowDownLeft, ArrowUpRight, Contact, FileClock, Globe, MapPin, MessageSquare, Phone, PhoneMissed, RefreshCw, Terminal, Usb } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { api, downloadUrl } from '../api'
import { Badge, Button, Empty, ErrorNote, NoCase, Page, Panel, Table } from '../components/ui'
import { fmtTs } from '../format'
import { useApp, useLoad } from '../store'

const TABS = [
  { key: 'usb_device', label: 'USB devices', icon: Usb },
  { key: 'recent_file', label: 'Recent files', icon: FileClock },
  { key: 'browser', label: 'Web history', icon: Globe },
  { key: 'sms', label: 'Messages', icon: MessageSquare },
  { key: 'call', label: 'Calls', icon: Phone },
  { key: 'contact', label: 'Contacts', icon: Contact },
  { key: 'shell_command', label: 'Commands', icon: Terminal },
  { key: 'photos', label: 'Photo locations', icon: MapPin },
]

const Src = ({ a }) => <span className="text-[0.76rem] text-muted">{a.device || a.rel_path.split('/')[0]}</span>
const When = ({ ts }) => <span className="whitespace-nowrap tabular">{fmtTs(ts)}</span>

function PhotoMap({ photos }) {
  const el = useRef(null)
  const map = useRef(null)
  const geo = photos.filter((p) => p.lat != null)
  useEffect(() => {
    if (!el.current || !geo.length) return
    map.current = L.map(el.current, { scrollWheelZoom: false })
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 18, attribution: '© OpenStreetMap contributors' }).addTo(map.current)
    const pts = []
    geo.forEach((p, i) => {
      const ll = [p.lat, p.lon]
      pts.push(ll)
      L.circleMarker(ll, { radius: 9, color: '#16313f', weight: 2, fillColor: '#e0a526', fillOpacity: 0.95 })
        .bindTooltip(String(i + 1), { permanent: true, direction: 'center', className: 'fx-pin' })
        .bindPopup(`<b>${p.name}</b><br>${p.taken ? new Date(p.taken * 1000).toLocaleString() : 'no date'}<br>${p.make || ''} ${p.model || ''}<br>${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}`)
        .addTo(map.current)
    })
    if (pts.length > 1) L.polyline(pts, { color: '#16313f', weight: 1.5, dashArray: '4 5' }).addTo(map.current)
    map.current.fitBounds(L.latLngBounds(pts).pad(0.25), { maxZoom: 13 })
    return () => { map.current.remove(); map.current = null }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [JSON.stringify(geo.map((p) => p.evidence_id))])

  return (
    <div className="grid gap-4 xl:grid-cols-[1.4fr_1fr]">
      <Panel title="Where the photos were taken" pad={false}>
        {geo.length ? <div ref={el} className="h-[460px] rounded-b-lg" /> : <Empty icon={MapPin} title="No photos with GPS positions">Phones store the location in the photo's EXIF data when location tagging is on.</Empty>}
        {geo.length > 0 && <p className="border-t border-line px-4 py-2 text-[0.76rem] text-muted">Numbered in the order the photos were taken; the dashed line follows that order. The map needs an internet connection; the coordinates are in the table and report either way.</p>}
      </Panel>
      <Panel title={`Photos with EXIF data (${photos.length})`} pad={false}>
        <ul className="max-h-[500px] overflow-auto">
          {photos.map((p) => (
            <li key={p.evidence_id} className="flex gap-3 border-b border-[#edf0f3] px-4 py-2.5 last:border-0">
              <img src={downloadUrl(`/evidence/${p.evidence_id}/content`)} alt="" loading="lazy" className="h-14 w-20 shrink-0 rounded object-cover ring-1 ring-black/10" />
              <div className="min-w-0 text-[0.82rem]">
                <div className="flex items-center gap-2 font-semibold">
                  {p.lat != null && <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-tape text-[0.7rem] font-bold text-navy">{geo.indexOf(p) + 1}</span>}
                  <span className="truncate">{p.name}</span>
                  {p.source === 'carved' && <Badge tone="tape">recovered</Badge>}
                </div>
                <div className="text-muted">{[p.make, p.model].filter(Boolean).join(' ') || 'Unknown camera'} · {fmtTs(p.taken)}</div>
                <div className="font-mono text-[0.76rem] text-muted">{p.lat != null ? `${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}` : 'no GPS position'}</div>
              </div>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  )
}

export default function Artifacts() {
  const { caseId, currentCase, submitJob, jobRunning } = useApp()
  const [tab, setTab] = useState('usb_device')
  const [error, setError] = useState(null)
  const { data } = useLoad(() => (caseId ? api(`/cases/${caseId}/artifacts`) : Promise.resolve({ items: [], counts: {} })), [caseId])
  const { data: photos } = useLoad(() => (caseId ? api(`/cases/${caseId}/photos`) : Promise.resolve([])), [caseId])
  const items = useMemo(() => (data?.items || []).filter((a) => (tab === 'browser' ? a.kind.startsWith('browser') : a.kind === tab)), [data, tab])
  if (!currentCase) return <Page title="Device artifacts"><NoCase /></Page>
  const counts = { ...(data?.counts || {}), browser: (data?.counts?.browser_visit || 0) + (data?.counts?.browser_download || 0), photos: (photos || []).length }
  const total = (data?.items || []).length

  const columns = {
    usb_device: [
      { key: 'ts', label: 'First connected', render: (a) => <When ts={a.ts} /> },
      { key: 'title', label: 'Device', render: (a) => <span className="font-semibold">{a.title}</span> },
      { key: 's', label: 'Serial number', render: (a) => <span className="font-mono text-[0.8rem]">{a.detail.serial}</span> },
      { key: 'r', label: 'Revision', render: (a) => a.detail.revision },
      { key: 'src', label: 'Found on', render: (a) => <Src a={a} /> },
    ],
    recent_file: [
      { key: 'ts', label: 'Target modified', render: (a) => <When ts={a.ts} /> },
      { key: 'title', label: 'File that was opened', render: (a) => <span className="break-all font-medium">{a.title}</span> },
      { key: 'd', label: 'Drive', render: (a) => a.detail.drive_type === 'REMOVABLE' ? <Badge tone="tape" icon={Usb}>Removable</Badge> : <Badge>{a.detail.drive_type || '?'}</Badge> },
      { key: 'acc', label: 'Last accessed', render: (a) => <When ts={a.detail.accessed} /> },
      { key: 'sh', label: 'Shortcut', render: (a) => <span className="text-[0.78rem] text-muted">{a.detail.shortcut}</span> },
    ],
    browser: [
      { key: 'ts', label: 'Time', render: (a) => <When ts={a.ts} /> },
      { key: 'k', label: '', render: (a) => a.kind === 'browser_download' ? <Badge tone="tape">download</Badge> : <Badge>visit</Badge> },
      { key: 'title', label: 'Page / file', render: (a) => <div><div className="font-medium">{a.title}</div><div className="break-all text-[0.76rem] text-steel">{a.detail.url}</div></div> },
      { key: 'b', label: 'Browser', render: (a) => a.detail.browser },
      { key: 'src', label: 'Found on', render: (a) => <Src a={a} /> },
    ],
    sms: [
      { key: 'ts', label: 'Time', render: (a) => <When ts={a.ts} /> },
      { key: 'dir', label: '', render: (a) => a.detail.direction === 'sent' ? <ArrowUpRight size={16} className="text-steel" aria-label="sent" /> : <ArrowDownLeft size={16} className="text-ok" aria-label="received" /> },
      { key: 'p', label: 'With', render: (a) => <span className="font-mono text-[0.8rem]">{a.detail.party}</span> },
      { key: 'title', label: 'Message', render: (a) => <span className={`inline-block max-w-[560px] rounded-lg px-2.5 py-1.5 ${a.detail.direction === 'sent' ? 'bg-steel-soft' : 'bg-[#eef1f4]'}`}>{a.title}</span> },
      { key: 'pl', label: 'Source', render: (a) => <div><div className="text-[0.78rem]">{a.detail.platform}</div><Src a={a} /></div> },
    ],
    call: [
      { key: 'ts', label: 'Time', render: (a) => <When ts={a.ts} /> },
      { key: 'dir', label: 'Type', render: (a) => a.detail.direction === 'missed' ? <Badge tone="bad" icon={PhoneMissed}>missed</Badge> : <Badge tone={a.detail.direction === 'outgoing' ? 'steel' : 'ok'}>{a.detail.direction}</Badge> },
      { key: 'p', label: 'Number', render: (a) => <span className="font-mono text-[0.8rem]">{a.detail.party}</span> },
      { key: 'n', label: 'Saved as', render: (a) => a.detail.name || '—' },
      { key: 'd', label: 'Duration', align: 'right', render: (a) => `${Math.floor(a.detail.duration_s / 60)}:${String(a.detail.duration_s % 60).padStart(2, '0')}` },
      { key: 'src', label: 'Found on', render: (a) => <Src a={a} /> },
    ],
    contact: [
      { key: 'title', label: 'Name', render: (a) => <span className="font-semibold">{a.title}</span> },
      { key: 'ph', label: 'Phone numbers', render: (a) => <span className="font-mono text-[0.8rem]">{a.detail.phones.join(', ') || '—'}</span> },
      { key: 'em', label: 'Email', render: (a) => a.detail.emails.join(', ') || '—' },
      { key: 'src', label: 'Found on', render: (a) => <Src a={a} /> },
    ],
    shell_command: [
      { key: 'o', label: '#', align: 'right', render: (a) => a.detail.order },
      { key: 'title', label: 'Command typed', render: (a) => <code className="font-mono text-[0.8rem]">{a.title}</code> },
      { key: 'src', label: 'Found on', render: (a) => <Src a={a} /> },
    ],
  }

  return (
    <Page title="Device artifacts"
      intro="Activity records pulled from the seized devices: browser history, USB connections, recently opened files, typed commands, messages, calls, contacts and photo locations. They are extracted automatically after each analysis, with every database opened read-only."
      actions={<Button variant="secondary" icon={RefreshCw} disabled={jobRunning} onClick={async () => { setError(null); try { await submitJob(`/cases/${caseId}/artifacts/extract`) } catch (e) { setError(e.message) } }}>Extract again</Button>}>
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      <div className="mb-4 flex flex-wrap gap-1.5" role="tablist">
        {TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => setTab(t.key)}
            className={`inline-flex items-center gap-2 rounded-md border px-3 py-1.5 text-[0.84rem] font-semibold ${tab === t.key ? 'border-navy bg-navy text-white' : 'border-line bg-panel text-ink hover:border-[#aab5c0]'}`}>
            <t.icon size={15} /> {t.label}
            <span className={`rounded px-1.5 text-[0.72rem] tabular ${tab === t.key ? 'bg-[#21465a] text-tape' : 'bg-[#eef1f4] text-muted'}`}>{counts[t.key] || 0}</span>
          </button>
        ))}
      </div>
      {tab === 'photos' ? <PhotoMap photos={photos || []} /> : total === 0 ? (
        <Panel><Empty icon={Globe} title="No artifacts extracted yet">Add a device's files to the case and run an analysis. Recognised files include Chrome History, setupapi.dev.log, .lnk shortcuts, PowerShell history, Android mmssms.db, calllog.db, contacts2.db and iPhone sms.db.</Empty></Panel>
      ) : (
        <Panel pad={false}><Table rows={items} maxHeight={640} columns={columns[tab]} empty="Nothing of this kind on the seized devices." /></Panel>
      )}
    </Page>
  )
}
