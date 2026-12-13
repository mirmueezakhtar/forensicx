import { Lock } from 'lucide-react'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button, ErrorNote, Field, inputCls } from '../components/ui'
import { useApp } from '../store'

export default function Login() {
  const { login } = useApp()
  const nav = useNavigate()
  const [username, setUsername] = useState('investigator')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(username, password)
      nav('/', { replace: true })
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  // a fixed hex string, used only for the decorative fingerprint pattern
  const demo = '7c4a5e0f2b9d13e8a6c1f47b0d2e9a35c8b6f1e04d7a2c9b3e5f8a1d6c0b4e72'
  return (
    <div className="grid min-h-full lg:grid-cols-[1.1fr_1fr]">
      <div className="relative hidden flex-col justify-between overflow-hidden bg-navy p-12 text-white lg:flex">
        <div className="flex items-center gap-3">
          <svg width="38" height="38" viewBox="0 0 32 32" aria-hidden>
            <rect width="32" height="32" rx="7" fill="#21465a" />
            <path d="M8 22l5-12 4 8 2.5-4 4.5 8" stroke="#E0A526" strokeWidth="2.6" fill="none" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          <span className="text-[1.3rem] font-extrabold tracking-tight">ForensicX</span>
        </div>
        <div className="max-w-lg">
          <h1 className="text-[2.6rem] font-extrabold leading-[1.08] tracking-tight">
            Examine thousands of evidence files at once, without changing any of them.
          </h1>
          <p className="mt-5 text-[1.02rem] leading-relaxed text-[#b9cad4]">
            ForensicX hashes, identifies and searches digital evidence with MPI worker processes and OpenMP threads,
            then checks that every file is byte-for-byte unchanged when the analysis ends.
          </p>
          <div className="mt-10 space-y-2" aria-hidden>
            {[0, 1, 2, 3].map((r) => (
              <div key={r} className="flex gap-1.5">
                {Array.from({ length: 24 }).map((_, i) => {
                  const ch = parseInt(demo[(i * 2 + r * 7) % 64], 16)
                  const on = r === 1 && i > 7 && i < 13
                  return <span key={i} className="h-2.5 flex-1 rounded-[2px]"
                    style={{ background: on ? '#E0A526' : `hsl(200 30% ${18 + ch * 2.2}%)` }} />
                })}
              </div>
            ))}
          </div>
        </div>
        <div className="text-[0.8rem] text-[#7d95a3]">Parallel and Distributed Computing · Semester project</div>
      </div>

      <div className="flex items-center justify-center px-6 py-12">
        <form onSubmit={submit} className="w-full max-w-sm">
          <div className="mb-8 lg:hidden">
            <span className="text-[1.4rem] font-extrabold tracking-tight text-navy">ForensicX</span>
          </div>
          <h2 className="text-[1.5rem] font-bold tracking-tight text-ink">Sign in to the lab</h2>
          <p className="mb-6 mt-1 text-[0.9rem] text-muted">Only authorised investigators can open case evidence.</p>
          <ErrorNote>{error}</ErrorNote>
          <div className="space-y-4">
            <Field label="Username">
              <input className={inputCls} value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
            </Field>
            <Field label="Password">
              <input className={inputCls} type="password" value={password} onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password" required autoFocus />
            </Field>
            <Button type="submit" icon={Lock} loading={busy} className="w-full">Sign in</Button>
          </div>
          <p className="mt-6 rounded-md bg-[#e4e9ee] px-3 py-2.5 text-[0.8rem] leading-relaxed text-muted">
            First run: sign in as <b className="text-ink">investigator</b> with password <b className="text-ink">forensics123</b>,
            then change the password under Settings.
          </p>
        </form>
      </div>
    </div>
  )
}
