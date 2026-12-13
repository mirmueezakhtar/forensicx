import {
  Activity, CalendarClock, Copy, Cpu, FileText, FolderLock, Gauge, HardDriveDownload, LayoutDashboard, LogOut, Menu, Microscope,
  Search, Settings, ShieldAlert, Smartphone, Waypoints, X,
} from 'lucide-react'
import { useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import { useApp } from '../store'
import { ProgressBar } from './ui'

// navigation grouped by the investigation workflow
const NAV = [
  { group: null, items: [{ to: '/', label: 'Overview', icon: LayoutDashboard }] },
  {
    group: 'Acquire', items: [
      { to: '/evidence', label: 'Cases and evidence', icon: FolderLock },
      { to: '/devices', label: 'Devices and custody', icon: Smartphone },
      { to: '/carving', label: 'Deleted files', icon: HardDriveDownload },
    ],
  },
  {
    group: 'Examine', items: [
      { to: '/analysis', label: 'Analysis', icon: Microscope },
      { to: '/hashsets', label: 'Hash set alerts', icon: ShieldAlert },
      { to: '/artifacts', label: 'Device artifacts', icon: Waypoints },
      { to: '/duplicates', label: 'Duplicates', icon: Copy },
      { to: '/keywords', label: 'Keyword search', icon: Search },
      { to: '/timeline', label: 'Timeline', icon: CalendarClock },
    ],
  },
  {
    group: 'Compute', items: [
      { to: '/workers', label: 'MPI workers', icon: Cpu },
      { to: '/performance', label: 'Performance', icon: Gauge },
    ],
  },
  { group: 'Report', items: [{ to: '/reports', label: 'Reports', icon: FileText }] },
]

function Sidebar({ onNavigate }) {
  const { user, logout } = useApp()
  return (
    <div className="flex h-full flex-col bg-navy text-[#c9d6de]">
      <Link to="/" onClick={onNavigate} className="flex items-center gap-2.5 px-5 pb-5 pt-5">
        <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden>
          <rect width="32" height="32" rx="7" fill="#21465a" />
          <path d="M8 22l5-12 4 8 2.5-4 4.5 8" stroke="#E0A526" strokeWidth="2.6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <div>
          <div className="text-[1.05rem] font-extrabold tracking-tight text-white">ForensicX</div>
          <div className="text-[0.7rem] text-[#8fa6b3]">Distributed forensics lab</div>
        </div>
      </Link>
      <nav className="flex-1 overflow-y-auto px-3">
        {NAV.map((g, i) => (
          <div key={i} className="mb-3">
            {g.group && <div className="px-2 pb-1 text-[0.72rem] font-semibold text-[#7d95a3]">{g.group}</div>}
            {g.items.map((it) => (
              <NavLink key={it.to} to={it.to} end={it.to === '/'} onClick={onNavigate}
                className={({ isActive }) => `relative mb-0.5 flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[0.88rem] font-medium transition-colors ${isActive ? 'bg-[#21465a] text-white' : 'hover:bg-[#1c3c4d] hover:text-white'}`}>
                {({ isActive }) => (<>
                  {isActive && <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r bg-tape" />}
                  <it.icon size={17} strokeWidth={2} />
                  {it.label}
                </>)}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      <div className="border-t border-[#21465a] px-3 py-3">
        <NavLink to="/settings" onClick={onNavigate}
          className={({ isActive }) => `mb-1 flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[0.88rem] font-medium ${isActive ? 'bg-[#21465a] text-white' : 'hover:bg-[#1c3c4d] hover:text-white'}`}>
          <Settings size={17} /> Settings
        </NavLink>
        <div className="flex items-center justify-between px-2.5 pt-2">
          <div className="min-w-0">
            <div className="truncate text-[0.84rem] font-semibold text-white">{user?.full_name}</div>
            <div className="truncate text-[0.74rem] text-[#8fa6b3]">{user?.username} · {user?.role}</div>
          </div>
          <button onClick={logout} className="rounded p-1.5 hover:bg-[#21465a] hover:text-white" title="Sign out" aria-label="Sign out">
            <LogOut size={17} />
          </button>
        </div>
      </div>
    </div>
  )
}

function JobPill() {
  const { job, jobRunning } = useApp()
  if (!job) return null
  if (!jobRunning) {
    if (Date.now() / 1000 - (job.finished || 0) > 120) return null
    return (
      <Link to={job.kind === 'benchmark' ? '/performance' : '/analysis'}
        className={`hidden items-center gap-2 rounded-md px-3 py-1.5 text-[0.8rem] font-semibold md:flex ${job.status === 'failed' ? 'bg-bad-soft text-bad' : 'bg-ok-soft text-ok'}`}>
        {job.status === 'failed' ? 'Job failed' : 'Job complete'}: {job.title}
      </Link>
    )
  }
  return (
    <Link to={job.mode === 'mpi' || job.mode === 'hybrid' ? '/workers' : job.kind === 'benchmark' ? '/performance' : '/analysis'}
      className="flex min-w-0 max-w-[460px] items-center gap-3 rounded-md border border-line bg-panel px-3 py-1.5">
      <Activity size={16} className="live-dot shrink-0 text-tape" />
      <div className="min-w-0 flex-1">
        <div className="truncate text-[0.78rem] font-semibold text-ink">{job.stage}</div>
        <ProgressBar value={job.done} total={job.total || 1} tone="tape" />
      </div>
      <span className="tabular shrink-0 text-[0.76rem] text-muted">{job.total ? `${job.done}/${job.total}` : ''}</span>
    </Link>
  )
}

function CaseSelect() {
  const { cases, caseId, setCaseId } = useApp()
  if (!cases.length) return <Link to="/evidence" className="text-[0.85rem] font-semibold text-steel hover:underline">Create your first case</Link>
  return (
    <label className="flex min-w-0 items-center gap-2">
      <span className="hidden text-[0.8rem] font-medium text-muted sm:inline">Case</span>
      <select value={caseId || ''} onChange={(e) => setCaseId(Number(e.target.value))}
        className="h-8.5 min-w-0 max-w-[280px] rounded-md border border-line bg-panel px-2 text-[0.86rem] font-semibold text-ink focus:border-steel focus:outline-none">
        {cases.map((c) => <option key={c.id} value={c.id}>#{c.id} {c.name}</option>)}
      </select>
    </label>
  )
}

export default function Layout() {
  const [open, setOpen] = useState(false)
  return (
    <div className="flex h-full">
      <aside className="hidden w-[232px] shrink-0 lg:block"><Sidebar /></aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/40" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-[250px]"><Sidebar onNavigate={() => setOpen(false)} /></aside>
          <button onClick={() => setOpen(false)} className="absolute left-[262px] top-4 rounded bg-white p-1.5" aria-label="Close menu"><X size={18} /></button>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-bench/90 px-4 backdrop-blur lg:px-8">
          <button className="rounded p-1.5 hover:bg-[#e4e9ee] lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu"><Menu size={20} /></button>
          <CaseSelect />
          <div className="flex-1" />
          <JobPill />
        </header>
        <main className="flex-1 overflow-y-auto"><Outlet /></main>
      </div>
    </div>
  )
}
