import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { api, getToken, setToken } from './api'

const Ctx = createContext(null)
export const useApp = () => useContext(Ctx)

export function AppProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(false)
  const [cases, setCases] = useState([])
  const [caseId, setCaseIdState] = useState(() => Number(localStorage.getItem('fx_case')) || null)
  const [job, setJob] = useState(null)          // the job being watched (latest submitted or active)
  const [revision, setRevision] = useState(0)   // bumped when a job finishes, so pages reload their data
  const pollRef = useRef(null)
  const jobRef = useRef(null)

  const setCaseId = (id) => {
    setCaseIdState(id)
    if (id) localStorage.setItem('fx_case', String(id))
    else localStorage.removeItem('fx_case')
  }

  const refreshCases = useCallback(async () => {
    const list = await api('/cases')
    setCases(list)
    setCaseIdState((cur) => {
      if (cur && list.some((c) => c.id === cur)) return cur
      const next = list[0]?.id || null
      if (next) localStorage.setItem('fx_case', String(next))
      return next
    })
    return list
  }, [])

  useEffect(() => {
    if (!getToken()) { setReady(true); return }
    api('/auth/me')
      .then((u) => { setUser(u); return refreshCases() })
      .catch(() => setToken(null))
      .finally(() => setReady(true))
  }, [refreshCases])

  // watch jobs: poll quickly while one runs, slowly otherwise
  useEffect(() => {
    if (!user) return
    let stopped = false
    const tick = async () => {
      try {
        const { active, recent } = await api('/jobs')
        const watched = active || recent[0] || null
        const prev = jobRef.current
        const wasRunning = prev && (prev.status === 'running' || prev.status === 'queued')
        if (wasRunning && watched && (watched.id !== prev.id || (watched.status !== 'running' && watched.status !== 'queued'))) {
          setRevision((r) => r + 1)
          refreshCases()
        }
        jobRef.current = watched
        setJob(watched)
        pollRef.current = setTimeout(tick, active ? 700 : 4000)
      } catch {
        if (!stopped) pollRef.current = setTimeout(tick, 5000)
      }
    }
    tick()
    return () => { stopped = true; clearTimeout(pollRef.current) }
  }, [user, refreshCases])

  const submitJob = async (path, body) => {
    const j = await api(path, { method: 'POST', body })
    jobRef.current = j
    setJob(j)
    // the background poll keeps running; fetch once more right away for quick feedback
    setTimeout(async () => {
      try {
        const { active, recent } = await api('/jobs')
        const w = active || recent[0] || j
        if (w.status === 'done' || w.status === 'failed') { setRevision((r) => r + 1); refreshCases() }
        jobRef.current = w
        setJob(w)
      } catch { /* ignore */ }
    }, 400)
    return j
  }

  const login = async (username, password) => {
    const r = await api('/auth/login', { method: 'POST', body: { username, password } })
    setToken(r.token)
    setUser(r.user)
    await refreshCases()
  }
  const logout = async () => {
    try { await api('/auth/logout', { method: 'POST', body: { token: getToken() } }) } catch { /* ignore */ }
    setToken(null)
    setUser(null)
  }

  const currentCase = cases.find((c) => c.id === caseId) || null
  const jobRunning = job && (job.status === 'running' || job.status === 'queued')

  return (
    <Ctx.Provider value={{ user, ready, login, logout, cases, refreshCases, caseId, setCaseId, currentCase,
      job, jobRunning, submitJob, revision }}>
      {children}
    </Ctx.Provider>
  )
}

/** Load data for a page; reloads when the dependencies change or a job finishes. */
export function useLoad(fn, deps = []) {
  const { revision } = useApp()
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)
  const reload = useCallback(async () => {
    setLoading(true)
    try { setData(await fn()); setError(null) } catch (e) { setError(e.message) } finally { setLoading(false) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  useEffect(() => { reload() }, [reload, revision])
  return { data, error, loading, reload, setData }
}
