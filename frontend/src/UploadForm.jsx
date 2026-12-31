import { useState } from 'react'
import { api } from './api.js'

export default function UploadForm({ onCreated }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const form = new FormData(event.target)
      if (form.getAll('photos').length > 4) throw new Error('Choose at most 4 photos.')
      onCreated(await api('/products', { method: 'POST', form }))
    } catch (e) {
      setError(e.message)
      setBusy(false)
    }
  }

  return (
    <form className="narrow" onSubmit={submit}>
      <h2>Add a saree</h2>
      <label>Photos (1 to 4)
        <input type="file" name="photos" accept="image/jpeg,image/png,image/webp" multiple required />
      </label>
      <label>SKU <input name="sku" maxLength="64" required /></label>
      <label>Category <input name="category" maxLength="100" required /></label>
      <label>Price (₹) <input name="price" type="number" min="0.01" step="0.01" required /></label>
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary" disabled={busy}>{busy ? 'Uploading…' : 'Upload photos'}</button>
    </form>
  )
}
