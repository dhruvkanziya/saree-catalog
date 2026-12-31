// One small helper for every call to the Python backend.
export async function api(path, { method = 'GET', json, form } = {}) {
  let response
  try {
    response = await fetch('/api' + path, {
      method,
      headers: json ? { 'Content-Type': 'application/json' } : undefined,
      body: json ? JSON.stringify(json) : form,
    })
  } catch {
    throw new Error('Cannot reach the backend. Is the backend window still open?')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    if (typeof detail === 'string') throw new Error(detail)
    if (Array.isArray(detail)) throw new Error(detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join(', '))
    throw new Error('Cannot reach the backend. Is the backend window still open?')
  }
  return data
}
