import { CheckCircle2, KeyRound, Save, UserPlus, XCircle } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '../api'
import { Badge, Button, ErrorNote, Field, inputCls, KeywordInput, Page, Panel, Table } from '../components/ui'
import { useApp, useLoad } from '../store'

const ROLE_HELP = { admin: 'Everything, including users and settings', investigator: 'Add evidence, run analyses, write reports', viewer: 'Read-only: prosecutors, supervisors, court' }

function Users() {
  const { user } = useApp()
  const { data: users, reload } = useLoad(() => api('/users'), [])
  const [f, setF] = useState({ username: '', full_name: '', role: 'investigator', password: '' })
  const [error, setError] = useState(null)
  const set = (k) => ({ value: f[k], onChange: (e) => setF({ ...f, [k]: e.target.value }) })
  const add = async (e) => {
    e.preventDefault()
    setError(null)
    try { await api('/users', { method: 'POST', body: f }); setF({ username: '', full_name: '', role: 'investigator', password: '' }); reload() } catch (err) { setError(err.message) }
  }
  const update = async (u, body) => {
    setError(null)
    try { await api(`/users/${u.id}`, { method: 'PUT', body }); reload() } catch (err) { setError(err.message) }
  }
  return (
    <Panel title="Users and roles" pad={false}>
      <div className="px-4 pt-3"><ErrorNote onClose={() => setError(null)}>{error}</ErrorNote></div>
      <Table rows={users || []} columns={[
        { key: 'username', label: 'User', render: (u) => <div><div className="font-semibold">{u.full_name}</div><div className="text-[0.76rem] text-muted">{u.username}</div></div> },
        { key: 'role', label: 'Role', render: (u) => (
          <select className={`${inputCls} h-8 w-[140px]`} value={u.role} disabled={u.id === user.id} onChange={(e) => update(u, { role: e.target.value })} title={ROLE_HELP[u.role]}>
            {Object.keys(ROLE_HELP).map((r) => <option key={r}>{r}</option>)}
          </select>) },
        { key: 'active', label: 'Status', render: (u) => u.active ? <Badge tone="ok">active</Badge> : <Badge tone="bad">deactivated</Badge> },
        { key: 'x', label: '', render: (u) => u.id !== user.id && <Button size="sm" variant={u.active ? 'danger' : 'secondary'} onClick={() => update(u, { active: !u.active })}>{u.active ? 'Deactivate' : 'Reactivate'}</Button> },
      ]} />
      <form onSubmit={add} className="grid grid-cols-2 gap-3 border-t border-line p-4">
        <Field label="Username"><input className={inputCls} {...set('username')} required autoComplete="off" /></Field>
        <Field label="Full name"><input className={inputCls} {...set('full_name')} /></Field>
        <Field label="Role" hint={ROLE_HELP[f.role]}><select className={inputCls} {...set('role')}>{Object.keys(ROLE_HELP).map((r) => <option key={r}>{r}</option>)}</select></Field>
        <Field label="Initial password" hint="At least 8 characters"><input type="password" className={inputCls} {...set('password')} required minLength={8} autoComplete="new-password" /></Field>
        <div className="col-span-2"><Button type="submit" variant="secondary" icon={UserPlus}>Add user</Button></div>
      </form>
    </Panel>
  )
}

function Check({ ok, label, detail }) {
  return (
    <div className="flex items-start gap-2.5 border-b border-[#edf0f3] py-2.5 last:border-0">
      {ok ? <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-ok" /> : <XCircle size={18} className="mt-0.5 shrink-0 text-bad" />}
      <div className="min-w-0">
        <div className="text-[0.88rem] font-semibold">{label}</div>
        <div className="break-all text-[0.8rem] text-muted">{detail}</div>
      </div>
    </div>
  )
}

export default function SettingsPage() {
  const { user } = useApp()
  const { data: sys } = useLoad(() => api('/system'), [])
  const { data: loaded } = useLoad(() => api('/settings'), [])
  const [s, setS] = useState(null)
  const [msg, setMsg] = useState(null)
  const [error, setError] = useState(null)
  const [pw, setPw] = useState({ current: '', new: '' })
  const [pwMsg, setPwMsg] = useState(null)
  useEffect(() => { if (loaded) setS(loaded) }, [loaded])

  const save = async () => {
    setError(null)
    try { setS(await api('/settings', { method: 'PUT', body: s })); setMsg('Settings saved.') } catch (e) { setError(e.message) }
  }
  const changePw = async (e) => {
    e.preventDefault()
    setPwMsg(null)
    try {
      await api('/auth/change-password', { method: 'POST', body: pw })
      setPwMsg({ ok: true, text: 'Password changed. Sign in again with the new password.' })
      setTimeout(() => window.location.assign('/login'), 1500)
    } catch (err) { setPwMsg({ ok: false, text: err.message }) }
  }
  const num = (k) => ({ value: s?.[k] ?? '', onChange: (e) => setS({ ...s, [k]: Number(e.target.value) }) })

  return (
    <Page title="Settings" intro="Analysis defaults, parallel runtime configuration and your account.">
      <ErrorNote onClose={() => setError(null)}>{error}</ErrorNote>
      <div className="grid gap-4 xl:grid-cols-[1.2fr_1fr]">
        <Panel title="Analysis defaults">
          {s && (
            <div className="space-y-4">
              <Field label="Default keywords"><KeywordInput value={s.default_keywords} onChange={(v) => setS({ ...s, default_keywords: v })} /></Field>
              <div className="grid gap-4 sm:grid-cols-3">
                <Field label="MPI processes" hint="Including the master"><input type="number" min={2} className={inputCls} {...num('mpi_processes')} /></Field>
                <Field label="OpenMP threads"><input type="number" min={1} className={inputCls} {...num('omp_threads')} /></Field>
                <Field label="Hybrid threads per worker"><input type="number" min={1} className={inputCls} {...num('hybrid_threads')} /></Field>
                <Field label="MPI batch size" hint="Files per batch; 0 = automatic"><input type="number" min={0} className={inputCls} {...num('chunk_size')} /></Field>
                <Field label="Benchmark runs" hint="Per configuration"><input type="number" min={1} max={10} className={inputCls} {...num('benchmark_repeats')} /></Field>
              </div>
              <Field label="mpiexec path" hint="Leave empty to detect automatically (MS-MPI or Intel MPI).">
                <input className={inputCls} value={s.mpiexec_path} onChange={(e) => setS({ ...s, mpiexec_path: e.target.value })} placeholder="C:\Program Files\Microsoft MPI\Bin\mpiexec.exe" />
              </Field>
              <Field label="Organisation name" hint="Printed on PDF reports">
                <input className={inputCls} value={s.organization} onChange={(e) => setS({ ...s, organization: e.target.value })} />
              </Field>
              <div className="flex items-center gap-3">
                <Button icon={Save} onClick={save}>Save settings</Button>
                {msg && <span className="text-[0.84rem] text-ok">{msg}</span>}
              </div>
            </div>
          )}
        </Panel>
        <div className="space-y-4">
          <Panel title="Parallel runtime">
            {sys && (<>
              <Check ok label={`${sys.cpu_count} logical CPUs`} detail={sys.processor || sys.platform} />
              <Check ok={!!sys.omp_engine} label="OpenMP engine (C++)"
                detail={sys.omp_engine ? `${sys.omp_engine} · OpenMP ${sys.omp_info?.openmp ?? '?'} · ${sys.omp_info?.max_threads ?? '?'} threads` : 'Not built. Run native\\build.bat.'} />
              <Check ok={!!sys.mpiexec} label="MPI launcher (mpiexec)" detail={sys.mpiexec || 'Not found. Install MS-MPI or run pip install impi-rt.'} />
              <Check ok={!!sys.mpi_library} label="mpi4py MPI library" detail={sys.mpi_library || 'mpi4py could not load an MPI library'} />
              <Check ok label={`Python ${sys.python}`} detail={`Analysis data is stored in ${sys.data_dir}`} />
            </>)}
          </Panel>
          {user?.role === 'admin' && <Users />}
          <Panel title="Change password">
            <form onSubmit={changePw} className="space-y-3">
              {pwMsg && (pwMsg.ok ? <p className="text-[0.84rem] text-ok">{pwMsg.text}</p> : <ErrorNote>{pwMsg.text}</ErrorNote>)}
              <Field label="Current password"><input type="password" className={inputCls} value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} required autoComplete="current-password" /></Field>
              <Field label="New password" hint="At least 8 characters"><input type="password" className={inputCls} value={pw.new} onChange={(e) => setPw({ ...pw, new: e.target.value })} required minLength={8} autoComplete="new-password" /></Field>
              <Button type="submit" variant="secondary" icon={KeyRound}>Change password</Button>
            </form>
          </Panel>
        </div>
      </div>
    </Page>
  )
}
