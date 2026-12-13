import { AlertTriangle, CheckCircle2, CircleDashed, Loader2, ShieldAlert, X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'

export function Page({ title, intro, actions, children }) {
  return (
    <div className="mx-auto w-full max-w-[1400px] px-5 py-6 lg:px-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-3xl">
          <h1 className="text-[1.65rem] font-bold leading-tight tracking-tight text-ink">{title}</h1>
          {intro && <p className="mt-1 text-[0.95rem] leading-relaxed text-muted">{intro}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </header>
      {children}
    </div>
  )
}

export function Panel({ title, aside, children, className = '', pad = true }) {
  return (
    <section className={`rounded-lg border border-line bg-panel ${className}`}>
      {(title || aside) && (
        <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
          <h2 className="text-[0.95rem] font-semibold text-ink">{title}</h2>
          {aside}
        </div>
      )}
      <div className={pad ? 'p-4' : ''}>{children}</div>
    </section>
  )
}

export function Stat({ label, value, sub, tone = 'ink', icon: Icon }) {
  const tones = { ink: 'text-ink', ok: 'text-ok', bad: 'text-bad', tape: 'text-[#9a6c06]', steel: 'text-steel' }
  return (
    <div className="rounded-lg border border-line bg-panel px-4 py-3.5">
      <div className="flex items-center gap-2 text-[0.8rem] font-medium text-muted">
        {Icon && <Icon size={15} strokeWidth={2} />}
        {label}
      </div>
      <div className={`mt-1 text-[1.6rem] font-bold leading-none tabular ${tones[tone]}`}>{value}</div>
      {sub && <div className="mt-1.5 text-[0.78rem] text-muted">{sub}</div>}
    </div>
  )
}

export function Button({ children, variant = 'primary', size = 'md', icon: Icon, loading, className = '', ...p }) {
  const v = {
    primary: 'bg-navy text-white hover:bg-navy-2 disabled:bg-[#8a9aa5]',
    secondary: 'bg-panel text-ink border border-line hover:border-[#aab5c0] disabled:text-muted',
    danger: 'bg-panel text-bad border border-[#e8b4aa] hover:bg-bad-soft',
    ghost: 'text-muted hover:text-ink hover:bg-[#e4e9ee]',
  }[variant]
  const s = size === 'sm' ? 'h-8 px-3 text-[0.82rem]' : 'h-9.5 px-4 text-[0.88rem]'
  return (
    <button className={`inline-flex items-center justify-center gap-2 rounded-md font-semibold transition-colors disabled:cursor-not-allowed ${v} ${s} ${className}`}
      disabled={loading || p.disabled} {...p}>
      {loading ? <Loader2 size={16} className="animate-spin" /> : Icon && <Icon size={16} strokeWidth={2.2} />}
      {children}
    </button>
  )
}

export function Badge({ tone = 'neutral', children, icon: Icon }) {
  const t = {
    neutral: 'bg-[#e9edf1] text-[#46525f]',
    ok: 'bg-ok-soft text-ok',
    bad: 'bg-bad-soft text-bad',
    tape: 'bg-tape-soft text-[#8a5f00]',
    steel: 'bg-steel-soft text-steel',
  }[tone]
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-0.5 text-[0.74rem] font-semibold ${t}`}>
      {Icon && <Icon size={12} strokeWidth={2.4} />}
      {children}
    </span>
  )
}

export function IntegrityBadge({ status }) {
  if (status === 'verified') return <Badge tone="ok" icon={CheckCircle2}>Verified</Badge>
  if (status === 'modified') return <Badge tone="bad" icon={ShieldAlert}>Modified</Badge>
  if (status === 'missing') return <Badge tone="bad" icon={AlertTriangle}>Missing</Badge>
  return <Badge icon={CircleDashed}>Pending</Badge>
}

/**
 * HashStrip draws a SHA-256 as a colour fingerprint: 16 cells, each taking its
 * hue and lightness from 2 bytes of the hash. Identical files give identical
 * strips, which makes duplicates easy to spot.
 */
export function HashStrip({ hash, size = 'md', showText = true }) {
  if (!hash) return <span className="text-[0.8rem] text-muted">not hashed</span>
  const cells = []
  for (let i = 0; i < 16; i++) {
    const a = parseInt(hash.slice(i * 4, i * 4 + 2), 16)
    const b = parseInt(hash.slice(i * 4 + 2, i * 4 + 4), 16)
    cells.push(`hsl(${Math.round((a / 255) * 360)} ${45 + Math.round((b / 255) * 25)}% ${38 + Math.round((b / 255) * 22)}%)`)
  }
  const h = size === 'sm' ? 'h-2.5' : 'h-3.5'
  const w = size === 'sm' ? 'w-1.5' : 'w-2.5'
  return (
    <span className="inline-flex items-center gap-2" title={hash}>
      <span className="inline-flex overflow-hidden rounded-[3px] ring-1 ring-black/10" aria-hidden>
        {cells.map((c, i) => <span key={i} className={`${h} ${w}`} style={{ background: c }} />)}
      </span>
      {showText && <code className="font-mono text-[0.76rem] text-muted">{hash.slice(0, 12)}…{hash.slice(-6)}</code>}
    </span>
  )
}

export function Empty({ icon: Icon, title, children, action }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      {Icon && <Icon size={34} strokeWidth={1.5} className="mb-3 text-[#9aa6b2]" />}
      <div className="text-[1rem] font-semibold text-ink">{title}</div>
      {children && <p className="mt-1 max-w-md text-[0.88rem] leading-relaxed text-muted">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function NoCase() {
  return (
    <Panel>
      <Empty title="Choose or open a case first" action={<Link to="/evidence"><Button>Open evidence management</Button></Link>}>
        Each view shows the findings for one investigation case. Create a case and add evidence on the evidence page.
      </Empty>
    </Panel>
  )
}

export function ErrorNote({ children, onClose }) {
  if (!children) return null
  return (
    <div className="mb-4 flex items-start gap-2 rounded-md border border-[#e8b4aa] bg-bad-soft px-3 py-2.5 text-[0.88rem] text-bad">
      <AlertTriangle size={17} className="mt-0.5 shrink-0" />
      <div className="flex-1 break-words">{children}</div>
      {onClose && <button onClick={onClose} aria-label="Dismiss"><X size={16} /></button>}
    </div>
  )
}

export function Field({ label, hint, children }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[0.82rem] font-semibold text-ink">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[0.76rem] text-muted">{hint}</span>}
    </label>
  )
}

export const inputCls = 'h-9.5 w-full rounded-md border border-line bg-panel px-3 text-[0.9rem] text-ink placeholder:text-[#9aa6b2] focus:border-steel focus:outline-none'

export function Table({ columns, rows, rowKey = 'id', empty = 'Nothing to show.', onRowClick, maxHeight, selected }) {
  return (
    <div className="overflow-auto" style={maxHeight ? { maxHeight } : undefined}>
      <table className="w-full border-collapse text-left text-[0.84rem]">
        <thead className="sticky top-0 z-10 bg-[#f6f8fa]">
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={`whitespace-nowrap border-b border-line px-3 py-2 text-[0.76rem] font-semibold text-muted ${c.align === 'right' ? 'text-right' : ''}`}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && (
            <tr><td colSpan={columns.length} className="px-3 py-8 text-center text-muted">{empty}</td></tr>
          )}
          {rows.map((r, i) => (
            <tr key={r[rowKey] ?? i} onClick={onRowClick ? () => onRowClick(r) : undefined}
              className={`border-b border-[#edf0f3] ${onRowClick ? 'cursor-pointer hover:bg-[#f3f6f9]' : ''} ${selected === r[rowKey] ? 'bg-steel-soft' : ''}`}>
              {columns.map((c) => (
                <td key={c.key} className={`px-3 py-2 align-top ${c.align === 'right' ? 'whitespace-nowrap text-right tabular' : ''} ${c.className || ''}`}>
                  {c.render ? c.render(r) : r[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Segmented({ value, onChange, options }) {
  return (
    <div className="inline-flex rounded-md border border-line bg-[#f3f6f9] p-0.5">
      {options.map((o) => (
        <button key={o.value} onClick={() => onChange(o.value)}
          className={`rounded px-3 py-1 text-[0.82rem] font-semibold ${value === o.value ? 'bg-panel text-ink shadow-sm' : 'text-muted hover:text-ink'}`}>
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function KeywordInput({ value, onChange }) {
  const [draft, setDraft] = useState('')
  const add = () => {
    const k = draft.trim()
    if (k && !value.includes(k)) onChange([...value, k])
    setDraft('')
  }
  return (
    <div className="flex min-h-9.5 flex-wrap items-center gap-1.5 rounded-md border border-line bg-panel px-2 py-1.5">
      {value.map((k) => (
        <span key={k} className="inline-flex items-center gap-1 rounded bg-steel-soft px-2 py-0.5 text-[0.82rem] font-medium text-steel">
          {k}
          <button onClick={() => onChange(value.filter((x) => x !== k))} aria-label={`Remove ${k}`}><X size={13} /></button>
        </span>
      ))}
      <input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={value.length ? 'Add keyword…' : 'Type a keyword and press Enter'}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ',') { e.preventDefault(); add() } else if (e.key === 'Backspace' && !draft && value.length) onChange(value.slice(0, -1)) }}
        onBlur={add} className="min-w-[160px] flex-1 bg-transparent px-1 text-[0.88rem] focus:outline-none" />
    </div>
  )
}

export function ProgressBar({ value, total, tone = 'steel' }) {
  const pct = total ? Math.min(100, (value / total) * 100) : 0
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-[#e3e8ed]">
      <div className={`h-full rounded-full transition-[width] duration-300 ${tone === 'tape' ? 'bg-tape' : 'bg-steel'}`} style={{ width: `${pct}%` }} />
    </div>
  )
}
