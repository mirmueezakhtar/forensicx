import { Download, FileSpreadsheet, FileText } from 'lucide-react'
import { downloadUrl } from '../api'
import { api } from '../api'
import { Badge, Button, NoCase, Page, Panel } from '../components/ui'
import { fmtBytes, fmtSec, fmtTs, MODE_LABEL } from '../format'
import { useApp, useLoad } from '../store'

const CSVS = [
  { kind: 'files', title: 'Evidence inventory', text: 'Every file with its metadata, detected type, all three SHA-256 hashes and its integrity status.' },
  { kind: 'keywords', title: 'Keyword hits', text: 'Each keyword match: file, number of hits and the text around them.' },
  { kind: 'duplicates', title: 'Duplicate groups', text: 'Identical files grouped by SHA-256 hash.' },
  { kind: 'performance', title: 'Performance measurements', text: 'Benchmark times for every run, with speedup and efficiency.' },
]

export default function Reports() {
  const { caseId, currentCase } = useApp()
  const { data: d } = useLoad(() => (caseId ? api(`/dashboard?case_id=${caseId}`) : Promise.resolve(null)), [caseId])
  if (!currentCase) return <Page title="Investigation reports"><NoCase /></Page>
  const s = d?.stats
  const lastRun = d?.recent_runs?.find((r) => r.status === 'done')

  return (
    <Page title="Investigation reports" intro="Export the case findings. The PDF report brings together integrity, duplicates, keyword hits, type mismatches and performance. The CSV files hold the complete data.">
      <div className="grid gap-4 xl:grid-cols-[1.1fr_1fr]">
        <Panel title="Investigation report (PDF)">
          <div className="flex items-start gap-4">
            <div className="flex h-24 w-[72px] shrink-0 flex-col justify-between rounded border border-line bg-[#f6f8fa] p-2" aria-hidden>
              <div className="h-1.5 w-8 rounded bg-navy" />
              <div className="space-y-1">{[0, 1, 2, 3, 4].map((i) => <div key={i} className="h-1 rounded bg-[#c4ccd5]" style={{ width: `${90 - i * 9}%` }} />)}</div>
              <div className="h-1.5 w-5 rounded bg-tape" />
            </div>
            <div className="min-w-0 flex-1">
              <div className="text-[1.05rem] font-semibold">{currentCase.name}</div>
              <ul className="mt-2 space-y-1 text-[0.86rem] text-muted">
                <li>{s ? `${s.files} evidence files, ${fmtBytes(s.bytes)}, ${s.analysed} analysed` : '…'}</li>
                <li>{s ? `${s.verified} verified, ${s.modified + s.missing} failed integrity verification` : ''}</li>
                <li>{d ? `${d.duplicates.groups} duplicate groups, ${s.mismatches} extension mismatches, ${d.keyword_hits.files} files with keyword hits` : ''}</li>
                <li>{lastRun ? `Latest analysis: ${MODE_LABEL[lastRun.mode]}, ${fmtSec(lastRun.processing_s)} on ${fmtTs(lastRun.finished_at)}` : 'No analysis has been run yet'}</li>
                <li>{d?.benchmark ? `Includes benchmark #${d.benchmark.id} (${d.benchmark.results.length} configurations)` : 'No benchmark yet. The report will show run times only.'}</li>
              </ul>
              <a href={downloadUrl(`/cases/${caseId}/report.pdf`)} className="mt-4 inline-block">
                <Button icon={FileText}>Download PDF report</Button>
              </a>
              {!s?.analysed && <div className="mt-2"><Badge tone="tape">Run an analysis first for a complete report</Badge></div>}
            </div>
          </div>
        </Panel>
        <Panel title="Data exports (CSV)" pad={false}>
          <ul>
            {CSVS.map((c) => (
              <li key={c.kind} className="flex items-center gap-3 border-b border-[#edf0f3] px-4 py-3 last:border-0">
                <FileSpreadsheet size={20} className="shrink-0 text-steel" />
                <div className="min-w-0 flex-1">
                  <div className="text-[0.9rem] font-semibold">{c.title}</div>
                  <div className="text-[0.8rem] text-muted">{c.text}</div>
                </div>
                <a href={downloadUrl(`/cases/${caseId}/export.csv?kind=${c.kind}`)}>
                  <Button size="sm" variant="secondary" icon={Download}>CSV</Button>
                </a>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
      <p className="mt-4 text-[0.8rem] text-muted">Each export is recorded in the case's chain of custody log.</p>
    </Page>
  )
}
