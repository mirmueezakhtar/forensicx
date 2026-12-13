import { FileX, Play, Search } from 'lucide-react'
import { Fragment, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import { Badge, Button, Empty, ErrorNote, Field, KeywordInput, NoCase, Page, Panel, Segmented, Table } from '../components/ui'
import { fmtTs, MODE_LABEL, TEXT_STATUS } from '../format'
import { useApp, useLoad } from '../store'

function Highlight({ text, word }) {
  if (!word) return text
  const parts = text.split(new RegExp(`(${word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'ig'))
  return parts.map((p, i) => (p.toLowerCase() === word.toLowerCase()
    ? <mark key={i} className="rounded-[2px] bg-tape-soft px-0.5 font-semibold text-ink ring-1 ring-tape/50">{p}</mark>
    : <Fragment key={i}>{p}</Fragment>))
}

export default function Keywords() {
  const { caseId, currentCase, submitJob, jobRunning } = useApp()
  const { data } = useLoad(() => (caseId ? api(`/cases/${caseId}/keywords`) : Promise.resolve(null)), [caseId])
  const [active, setActive] = useState(null)
  const [keywords, setKeywords] = useState([])
  const [mode, setMode] = useState('openmp')
  const [error, setError] = useState(null)

  useEffect(() => { if (data?.run) setKeywords(data.run.keywords) }, [data])

  const totals = useMemo(() => {
    const t = {}
    for (const h of data?.hits || []) {
      t[h.keyword] = t[h.keyword] || { files: 0, count: 0 }
      t[h.keyword].files++
      t[h.keyword].count += h.count
    }
    return t
  }, [data])
  if (!currentCase) return <Page title="Keyword search"><NoCase /></Page>

  const hits = (data?.hits || []).filter((h) => !active || h.keyword === active)
  const search = async () => {
    setError(null)
    try { await submitJob(`/cases/${caseId}/analyze`, { mode, keywords }) } catch (e) { setError(e.message) }
  }

  return (
    <Page title="Keyword search" intro="A case-insensitive search through plain-text files, Word (DOCX) documents and PDFs. The results show which file matched and the text around each hit.">
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      <Panel title="Search terms">
        <div className="grid items-end gap-3 lg:grid-cols-[1fr_auto_auto]">
          <Field label="Keywords"><KeywordInput value={keywords} onChange={setKeywords} /></Field>
          <Field label="Engine">
            <Segmented value={mode} onChange={setMode} options={[{ value: 'openmp', label: 'OpenMP' }, { value: 'mpi', label: 'MPI' }, { value: 'sequential', label: 'Sequential' }]} />
          </Field>
          <Button icon={Play} onClick={search} disabled={jobRunning || !keywords.length || !currentCase.files}>Search evidence</Button>
        </div>
        {data?.run && <p className="mt-3 text-[0.8rem] text-muted">These results come from run #{data.run.id} ({MODE_LABEL[data.run.mode]}, {fmtTs(data.run.finished_at)}). A new search runs a full analysis with these keywords.</p>}
      </Panel>

      {!data?.run ? (
        <Panel className="mt-4"><Empty icon={Search} title="No search has been run on this case">Add keywords above and select Search evidence.</Empty></Panel>
      ) : (<>
        <div className="mt-4 flex flex-wrap gap-2">
          <button onClick={() => setActive(null)} className={`rounded-md border px-3 py-1.5 text-[0.84rem] font-semibold ${!active ? 'border-navy bg-navy text-white' : 'border-line bg-panel'}`}>
            All keywords
          </button>
          {data.run.keywords.map((k) => (
            <button key={k} onClick={() => setActive(k.toLowerCase())} className={`rounded-md border px-3 py-1.5 text-[0.84rem] font-semibold ${active === k.toLowerCase() ? 'border-navy bg-navy text-white' : 'border-line bg-panel'}`}>
              {k} <span className={active === k.toLowerCase() ? 'text-[#c9d6de]' : 'text-muted'}>· {totals[k.toLowerCase()]?.count || 0} hits in {totals[k.toLowerCase()]?.files || 0} files</span>
            </button>
          ))}
        </div>

        <div className="mt-4 grid gap-4 xl:grid-cols-[1fr_360px]">
          <Panel title={`Matches (${hits.length} file-keyword pairs)`} pad={false}>
            {hits.length === 0 ? <Empty title="No matches">None of the searchable files contain this keyword.</Empty> : (
              <ul className="max-h-[680px] overflow-y-auto">
                {hits.slice(0, 400).map((h, i) => (
                  <li key={i} className="border-b border-[#edf0f3] px-4 py-3 last:border-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="break-all text-[0.88rem] font-semibold">{h.rel_path}</span>
                      <Badge tone="steel">{h.keyword} × {h.count}</Badge>
                      <span className="text-[0.76rem] text-muted">{TEXT_STATUS[h.text_status]}</span>
                    </div>
                    <div className="mt-1.5 space-y-1">
                      {h.snippets.map((s, j) => (
                        <p key={j} className="border-l-2 border-line pl-3 text-[0.84rem] leading-relaxed text-[#3b4654]">…<Highlight text={s} word={h.keyword} />…</p>
                      ))}
                    </div>
                  </li>
                ))}
                {hits.length > 400 && <li className="px-4 py-3 text-[0.84rem] text-muted">Showing the first 400 of {hits.length}. Export the keyword CSV from Reports to see them all.</li>}
              </ul>
            )}
          </Panel>
          <div className="space-y-4">
            <Panel title="Search coverage">
              <ul className="space-y-1.5 text-[0.86rem]">
                {data.status.map((s) => (
                  <li key={s.text_status || 'none'} className="flex justify-between">
                    <span className="text-muted">{TEXT_STATUS[s.text_status] || 'Not analysed'}</span>
                    <span className="font-semibold tabular">{s.n}</span>
                  </li>
                ))}
              </ul>
            </Panel>
            <Panel title={`Not searchable (${data.unsearchable.length})`} pad={false}>
              {data.unsearchable.length === 0 ? <Empty icon={FileX} title="Every file was searched" /> : (
                <Table rows={data.unsearchable} maxHeight={380} columns={[
                  { key: 'rel_path', label: 'File', render: (f) => <span className="break-all">{f.rel_path}</span> },
                  { key: 'text_status', label: 'Reason', render: (f) => <span className="whitespace-nowrap text-muted" title={f.text_error || ''}>{f.type_desc}{f.text_status !== 'not_text' ? ` · ${TEXT_STATUS[f.text_status]}` : ''}</span> },
                ]} />
              )}
            </Panel>
          </div>
        </div>
      </>)}
    </Page>
  )
}
