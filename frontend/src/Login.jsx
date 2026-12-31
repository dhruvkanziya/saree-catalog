import { useState } from 'react'
import { api } from './api.js'

export default function Login({ onDone }) {
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    try {
      await api('/login', { method: 'POST', json: { password: event.target.password.value } })
      onDone()
    } catch (e) {
      setError(e.message)
    }
  }

  return (
    <form className="narrow login" onSubmit={submit}>
      <h1>Saree Catalog Generator</h1>
      <label>Password <input name="password" type="password" autoComplete="current-password" required /></label>
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary">Log in</button>
    </form>
  )
}
