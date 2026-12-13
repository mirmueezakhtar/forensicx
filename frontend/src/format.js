export function fmtBytes(n) {
  n = Number(n || 0)
  const u = ['B', 'KB', 'MB', 'GB', 'TB']
  let i = 0
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++ }
  return i === 0 ? `${n} B` : `${n.toFixed(n < 10 ? 2 : 1)} ${u[i]}`
}
export const fmtTs = (ts) => (ts ? new Date(ts * 1000).toLocaleString(undefined, { year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' }) : '—')
export const fmtDate = (ts) => (ts ? new Date(ts * 1000).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: '2-digit' }) : '—')
export const fmtSec = (s) => (s == null ? '—' : s < 1 ? `${(s * 1000).toFixed(0)} ms` : `${s.toFixed(s < 10 ? 3 : 1)} s`)
export const fmtNum = (n) => Number(n || 0).toLocaleString()
export const MODE_LABEL = { sequential: 'Sequential', openmp: 'OpenMP', mpi: 'MPI', hybrid: 'Hybrid MPI + OpenMP' }
export const TEXT_STATUS = {
  searched: 'Searched (text)', searched_docx: 'Searched (DOCX)', searched_pdf: 'Searched (PDF)',
  not_text: 'Unsupported format', too_large: 'Too large (>64 MB)', extract_failed: 'Extraction failed', skipped: 'Not searched',
}
