import { useEffect, useState } from 'react'
import { api } from './api.js'

export default function Settings() {
  const [store, setStore] = useState({ url: '', username: '', password_hint: '' })
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState(null)

  useEffect(() => {
    api('/settings').then(setStore).catch((e) => setMessage({ error: true, text: e.message }))
  }, [])

  // Saves first, then tests, so the test always uses what is on the screen.
  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setMessage(null)
    try {
      setStore(await api('/settings', {
        method: 'PUT', json: { url: store.url, username: store.username, password },
      }))
      setPassword('')
      const result = await api('/settings/test', { method: 'POST' })
      setMessage({ text: 'Saved. ' + result.message })
    } catch (e) {
      setMessage({ error: true, text: e.message })
    }
    setBusy(false)
  }

  return (
    <form className="narrow" onSubmit={submit}>
      <h2>Store settings</h2>
      <label>Store address
        <input type="url" placeholder="https://" required value={store.url}
          onChange={(e) => setStore({ ...store, url: e.target.value })} />
      </label>
      <label>WordPress username
        <input required autoComplete="off" value={store.username}
          onChange={(e) => setStore({ ...store, username: e.target.value })} />
      </label>
      <label>Application password
        <input type="password" autoComplete="new-password" value={password}
          placeholder={store.password_hint && `Saved: ${store.password_hint}`}
          onChange={(e) => setPassword(e.target.value)} />
      </label>
      <p className="muted">Create it in WordPress under Users, Profile, Application Passwords.
        It is not your normal login password.</p>
      {message && <p className={message.error ? 'error' : 'success'} role="status">{message.text}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Testing…' : 'Save and test connection'}</button>
    </form>
  )
}
