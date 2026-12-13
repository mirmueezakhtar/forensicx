import { ShieldAlert, ShieldCheck, Trash2, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { api } from '../api'
import { Badge, Button, Empty, ErrorNote, Field, HashStrip, inputCls, NoCase, Page, Panel, Segmented, Stat, Table } from '../components/ui'
import { fmtBytes, fmtTs } from '../format'
import { useApp, useLoad } from '../store'

export default function HashSets() {
  const { caseId, currentCase } = useApp()
  const { data: sets, reload } = useLoad(() => api('/hashsets'), [])
  const { data: matches, reload: reloadM } = useLoad(() => (caseId ? api(`/cases/${caseId}/hash-matches`) : Promise.resolve([])), [caseId])
  const fileRef = useRef(null)
  const [f, setF] = useState({ name: '', kind: 'known_bad', description: '' })
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const importSet = async () => {
    const file = fileRef.current?.files?.[0]
    if (!file) return setError('Choose a text or CSV file with one SHA-256 per line.')
    setBusy(true)
    setError(null)
    const form = new FormData()
    form.append('file', file)
    form.append('name', f.name || file.name)
    form.append('kind', f.kind)
    form.append('description', f.description)
    try {
      await api('/hashsets', { method: 'POST', form })
      setF({ ...f, name: '', description: '' })
      fileRef.current.value = ''
      reload(); reloadM()
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  const del = async (h) => {
    if (!window.confirm(`Remove hash set "${h.name}"?`)) return
    try { await api(`/hashsets/${h.id}`, { method: 'DELETE' }); reload(); reloadM() } catch (e) { setError(e.message) }
  }

  const m = matches || []
  const bad = m.filter((x) => x.kind === 'known_bad')
  const good = m.filter((x) => x.kind === 'known_good')

  return (
    <Page title="Hash set alerts"
      intro="Compare every file's SHA-256 with lists of known hashes. A known-bad set (malware, previously seized illegal content, leaked documents) raises an alert on any match, whatever the file is called. A known-good set marks standard files that need no review.">
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      {currentCase ? (
        <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Stat icon={ShieldAlert} label="Known-bad matches" value={bad.length} tone={bad.length ? 'bad' : 'ink'} sub={bad.length ? 'Review these files first' : 'No alerts'} />
          <Stat icon={ShieldCheck} label="Known-good matches" value={good.length} tone="ok" sub="Can be excluded from review" />
          <Stat label="Hash sets loaded" value={(sets || []).length} sub={`${(sets || []).reduce((a, s) => a + s.count, 0)} hashes in total`} />
        </div>
      ) : null}

      <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
        <div className="space-y-4">
          {!currentCase ? <NoCase /> : (
            <Panel title="Matches in this case" pad={false}>
              {m.length === 0 ? (
                <Empty icon={ShieldCheck} title={currentCase.analysed ? 'No file matches a loaded hash set' : 'Analyse the case first'}>
                  {currentCase.analysed ? 'Load a hash set on the right; matches appear here at once.' : 'Files are compared by their SHA-256, which the analysis computes.'}
                </Empty>
              ) : (
                <Table rows={m} rowKey="evidence_id" columns={[
                  { key: 'kind', label: 'Alert', render: (x) => x.kind === 'known_bad' ? <Badge tone="bad" icon={ShieldAlert}>Known bad</Badge> : <Badge tone="ok" icon={ShieldCheck}>Known good</Badge> },
                  { key: 'rel_path', label: 'File', render: (x) => <div><div className="break-all font-medium">{x.rel_path}</div>{x.source === 'carved' && <Badge tone="tape">recovered deleted file</Badge>}</div> },
                  { key: 'description', label: 'Hash set entry', render: (x) => <div><div>{x.description || '—'}</div><div className="text-[0.76rem] text-muted">{x.hashset}</div></div> },
                  { key: 'sha256', label: 'SHA-256', render: (x) => <HashStrip hash={x.sha256} size="sm" /> },
                  { key: 'size', label: 'Size', align: 'right', render: (x) => fmtBytes(x.size) },
                ]} />
              )}
            </Panel>
          )}
          <Panel title="Loaded hash sets" pad={false}>
            <Table rows={sets || []} empty="No hash sets loaded." columns={[
              { key: 'name', label: 'Name', render: (h) => <span className="font-medium">{h.name}</span> },
              { key: 'kind', label: 'Kind', render: (h) => h.kind === 'known_bad' ? <Badge tone="bad">known bad</Badge> : <Badge tone="ok">known good</Badge> },
              { key: 'count', label: 'Hashes', align: 'right' },
              { key: 'description', label: 'Description' },
              { key: 'created_at', label: 'Loaded', render: (h) => <span className="whitespace-nowrap text-muted">{fmtTs(h.created_at)} · {h.user}</span> },
              { key: 'x', label: '', render: (h) => <button onClick={() => del(h)} className="rounded p-1 text-muted hover:bg-bad-soft hover:text-bad" aria-label={`Remove ${h.name}`}><Trash2 size={15} /></button> },
            ]} />
          </Panel>
        </div>
        <Panel title="Load a hash set">
          <div className="space-y-3">
            <Field label="File" hint="Text or CSV: one SHA-256 per line, optionally followed by a comma and a description. Lines starting with # are ignored.">
              <input ref={fileRef} type="file" accept=".txt,.csv,.hash,.sha256" className="block w-full text-[0.84rem] file:mr-3 file:rounded-md file:border file:border-line file:bg-panel file:px-3 file:py-1.5 file:font-semibold" />
            </Field>
            <Field label="Kind"><Segmented value={f.kind} onChange={(kind) => setF({ ...f, kind })} options={[{ value: 'known_bad', label: 'Known bad' }, { value: 'known_good', label: 'Known good' }]} /></Field>
            <Field label="Name"><input className={inputCls} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Defaults to the file name" /></Field>
            <Field label="Description"><input className={inputCls} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} placeholder="Source of the list" /></Field>
            <Button icon={Upload} loading={busy} onClick={importSet}>Load hash set</Button>
          </div>
        </Panel>
      </div>
    </Page>
  )
}
