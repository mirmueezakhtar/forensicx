import { Copy } from 'lucide-react'
import { api } from '../api'
import { Empty, HashStrip, IntegrityBadge, NoCase, Page, Panel, Stat } from '../components/ui'
import { fmtBytes, fmtTs } from '../format'
import { useApp, useLoad } from '../store'

export default function Duplicates() {
  const { caseId, currentCase } = useApp()
  const { data: groups } = useLoad(() => (caseId ? api(`/cases/${caseId}/duplicates`) : Promise.resolve([])), [caseId])
  if (!currentCase) return <Page title="Duplicate detection"><NoCase /></Page>
  const g = groups || []
  const copies = g.reduce((a, x) => a + x.n - 1, 0)
  const wasted = g.reduce((a, x) => a + x.wasted_bytes, 0)

  return (
    <Page title="Duplicate detection"
      intro="Files with the same SHA-256 hash have identical contents, whatever their names. The colour strip is the hash fingerprint: matching strips mean matching files.">
      <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Stat label="Duplicate groups" value={g.length} />
        <Stat label="Redundant copies" value={copies} sub="Files beyond the first in each group" tone={copies ? 'tape' : 'ink'} />
        <Stat label="Space taken by copies" value={fmtBytes(wasted)} />
      </div>
      {g.length === 0 ? (
        <Panel><Empty icon={Copy} title={currentCase.analysed ? 'No duplicates found' : 'Analyse the case to detect duplicates'}>
          {currentCase.analysed ? 'Every analysed file has a unique SHA-256 hash.' : 'Duplicates are found by comparing the SHA-256 hashes from an analysis run.'}
        </Empty></Panel>
      ) : (
        <div className="space-y-3">
          {g.map((grp, i) => (
            <Panel key={grp.sha256} pad={false}
              title={<span className="flex flex-wrap items-center gap-3"><span>Group {i + 1}</span><HashStrip hash={grp.sha256} /></span>}
              aside={<span className="text-[0.8rem] text-muted">{grp.n} identical files · {fmtBytes(grp.size)} each</span>}>
              <ul>
                {grp.files.map((f, j) => (
                  <li key={f.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-[#edf0f3] px-4 py-2 text-[0.85rem] last:border-0">
                    <span className="w-14 text-[0.76rem] font-semibold text-muted">{j === 0 ? 'Earliest' : `Copy ${j}`}</span>
                    <span className="min-w-0 flex-1 break-all font-medium">{f.rel_path}</span>
                    <span className="text-muted">{f.type_desc}</span>
                    <span className="whitespace-nowrap text-muted">modified {fmtTs(f.modified)}</span>
                    <IntegrityBadge status={f.integrity_status} />
                  </li>
                ))}
              </ul>
            </Panel>
          ))}
        </div>
      )}
    </Page>
  )
}
