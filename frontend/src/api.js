const TOKEN_KEY = 'fx_token'

export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY))

export async function api(path, { method = 'GET', body, form } = {}) {
  const headers = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let payload
  if (form) payload = form
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  const res = await fetch(`/api${path}`, { method, headers, body: payload })
  if (res.status === 401 && path !== '/auth/login') {
    setToken(null)
    window.location.assign('/login')
    throw new Error('Session expired')
  }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`)
  return data
}

export const downloadUrl = (path) => `/api${path}${path.includes('?') ? '&' : '?'}token=${encodeURIComponent(getToken() || '')}`

/** Upload files in batches, so big folders show progress and stay under request limits. */
export async function uploadFiles(caseId, entries, onProgress, deviceId) {
  const batch = 40
  let done = 0
  for (let i = 0; i < entries.length; i += batch) {
    const form = new FormData()
    if (deviceId) form.append('device_id', String(deviceId))
    for (const { file, path } of entries.slice(i, i + batch)) {
      form.append('files', file, file.name)
      form.append('paths', path)
      form.append('mtimes', String(file.lastModified || ''))
    }
    await api(`/cases/${caseId}/upload`, { method: 'POST', form })
    done += Math.min(batch, entries.length - i)
    onProgress?.(done, entries.length)
  }
}
