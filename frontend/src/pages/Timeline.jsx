import { AlertTriangle, CalendarClock } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api'
import { Badge, Button, Empty, Field, inputCls, NoCase, Page, Panel, Segmented } from '../components/ui'
import { fmtBytes } from '../format'
import { useApp, useLoad } from '../store'

const EVENT_TONE = { created: 'ok', modified: 'tape', accessed: 'neutral' }

export default function Timeline() {
  const { caseId, currentCase } = useApp()
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [applied, setApplied] = useState({ start: '', end: '' })
  const [kind, setKind] = useState('modified')
  const qs = new URLSearchParams(Object.entries(applied).filter(([, v]) => v)).toString()
  const { data: events } = useLoad(() => (caseId ? api(`/cases/${caseId}/timeline${qs ? `?${qs}` : ''}`) : Promise.resolve([])), [caseId, qs])

  const shown = useMemo(() => (events || []).filter((e) => kind === 'all' || e.event === kind), [events, kind])
  const byMonth = useMemo(() => {
    const m = {}
    for (const e of shown) {
      const d = new Date(e.ts * 1000)
      const k = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
      m[k] = (m[k] || 0) + 1
    }
    return Object.entries(m).sort().map(([month, n]) => ({ month, n }))
  }, [shown])
  const byDay = useMemo(() => {
    const d = []
    let cur = null
    for (const e of shown.slice(0, 1500)) {
      const day = new Date(e.ts * 1000).toLocaleDateString(undefined, { weekday: 'short', year: 'numeric', month: 'long', day: 'numeric' })
      if (!cur || cur.day !== day) { cur = { day, items: [] }; d.push(cur) }
      cur.items.push(e)
    }
    return d
  }, [shown])

  if (!currentCase) return <Page title="Evidence timeline"><NoCase /></Page>

  return (
    <Page title="Evidence timeline" intro="File system timestamps in date order. Narrow the date range to rebuild activity around an incident.">
      <Panel>
        <div className="flex flex-wrap items-end gap-3">
          <Field label="From"><input type="date" className={inputCls} value={start} onChange={(e) => setStart(e.target.value)} /></Field>
          <Field label="To"><input type="date" className={inputCls} value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
          <Button onClick={() => setApplied({ start, end })}>Apply dates</Button>
          {(applied.start || applied.end) && <Button variant="ghost" onClick={() => { setStart(''); setEnd(''); setApplied({ start: '', end: '' }) }}>Clear</Button>}
          <div className="flex-1" />
          <Field label="Event">
            <Segmented value={kind} onChange={setKind} options={[
              { value: 'modified', label: 'Modified' }, { value: 'created', label: 'Created' }, { value: 'accessed', label: 'Accessed' }, { value: 'all', label: 'All' },
            ]} />
          </Field>
        </div>
      </Panel>

      {shown.length === 0 ? (
        <Panel className="mt-4"><Empty icon={CalendarClock} title="No events in this range">Change the dates or the event type.</Empty></Panel>
      ) : (<>
        <Panel className="mt-4" title={`${shown.length.toLocaleString()} ${kind === 'all' ? '' : kind} events by month`}>
          <div className="h-[200px]">
            <ResponsiveContainer>
              <BarChart data={byMonth} margin={{ left: -10, right: 8, top: 4 }}>
                <CartesianGrid vertical={false} stroke="#e6eaee" />
                <XAxis dataKey="month" tick={{ fontSize: 11, fill: '#5f6b7a' }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#5f6b7a' }} />
                <Tooltip formatter={(v) => [v, 'Events']} />
                <Bar dataKey="n" fill="#3b6e8f" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>

        <Panel className="mt-4" title="Chronology" pad={false}>
          <div className="max-h-[720px] overflow-y-auto px-4 py-2">
            {byDay.map((d) => (
              <div key={d.day} className="relative border-l-2 border-line py-2 pl-5">
                <span className="absolute -left-[7px] top-3.5 h-3 w-3 rounded-full border-2 border-panel bg-navy" />
                <div className="mb-1.5 text-[0.86rem] font-bold text-ink">{d.day}</div>
                <ul className="space-y-1">
                  {d.items.map((e, i) => (
                    <li key={i} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[0.84rem]">
                      <span className="w-12 tabular text-muted">{new Date(e.ts * 1000).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })}</span>
                      <Badge tone={EVENT_TONE[e.event]}>{e.event}</Badge>
                      <span className="min-w-0 break-all font-medium">{e.rel_path}</span>
                      <span className="text-muted">{e.type} · {fmtBytes(e.size)}</span>
                      {e.mismatch ? <Badge tone="tape" icon={AlertTriangle}>Extension mismatch</Badge> : null}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            {shown.length > 1500 && <p className="py-3 text-[0.84rem] text-muted">Showing the first 1,500 events. Narrow the date range to see the rest.</p>}
          </div>
        </Panel>
      </>)}
    </Page>
  )
}
