import { useState } from 'react'
import { STATUS } from './App.jsx'
import { api } from './api.js'

const KINDS = { studio: 'Studio', on_model: 'On model' }

export default function Review({ product, onChange }) {
  const [draft, setDraft] = useState(pick(product))
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const url = `/products/${product.id}`
  const generated = !['DRAFT', 'FAILED'].includes(product.status)
  const saved = pick(product)
  const unsaved = Object.keys(saved).some((k) => saved[k] !== draft[k])

  // Every button goes through here: show progress, call the API, show errors.
  async function run(label, path, options, refreshText) {
    setBusy(label)
    setError('')
    try {
      const result = await api(url + path, options)
      onChange(result)
      if (refreshText) setDraft(pick(result))
    } catch (e) {
      setError(e.message)
    }
    setBusy('')
  }

  function regenerate(kind) {
    const note = window.prompt('What should change? (you can leave this empty)', '')
    if (note !== null) run('Making a new image…', `/images/${kind}/regenerate`, { method: 'POST', json: { note } })
  }

  function reject() {
    const reason = window.prompt('Why are you rejecting it?', '')
    if (reason !== null) run('Saving…', '/decision', { method: 'POST', json: { approve: false, reason } })
  }

  const field = (name) => ({
    value: draft[name],
    disabled: !!busy,
    onChange: (e) => setDraft({ ...draft, [name]: e.target.value }),
  })

  return (
    <>
      <div className="row">
        <h2>{product.sku}</h2>
        <span className={'status ' + product.status}>{STATUS[product.status]}</span>
        <span className="muted">{product.category}</span>
        {product.store_url && <a href={product.store_url} target="_blank" rel="noreferrer">View in store</a>}
      </div>
      {product.error && <p className="error">{product.error}</p>}
      {error && <p className="error" role="alert">{error}</p>}
      {busy && <p className="busy" role="status">{busy}</p>}

      <div className="compare">
        <div>
          <h3>Original photos</h3>
          <div className="photos">
            {product.images.filter((i) => i.kind === 'raw').map((i, n) => (
              <img key={i.id} src={i.url} alt={`Original photo ${n + 1}`} />
            ))}
          </div>
        </div>
        <div>
          <h3>AI images</h3>
          {generated ? (
            <div className="photos">
              {product.images.filter((i) => i.kind !== 'raw').map((i) => (
                <figure key={i.id} style={{ order: i.kind === 'studio' ? 0 : 1 }}>
                  <img src={i.url} alt={KINDS[i.kind]} />
                  <figcaption>{KINDS[i.kind]}
                    <button disabled={!!busy} onClick={() => regenerate(i.kind)}>Regenerate</button>
                  </figcaption>
                </figure>
              ))}
            </div>
          ) : (
            <button className="primary" disabled={!!busy}
              onClick={() => run('Generating. Real AI can take a minute or more…', '/generate', { method: 'POST' }, true)}>
              {product.status === 'FAILED' ? 'Try again' : 'Generate with AI'}
            </button>
          )}
        </div>
      </div>

      {generated && (
        <>
          <dl>
            {Object.entries(product.attributes).map(([name, value]) => (
              <div key={name}><dt>{name}</dt><dd>{value}</dd></div>
            ))}
          </dl>
          <label>Title <input maxLength="200" {...field('title')} /></label>
          <label>Description <textarea rows="5" {...field('description')} /></label>
          <label>Price (₹) <input type="number" min="0.01" step="0.01" {...field('price')} /></label>
          <div className="row">
            <button disabled={!!busy || !unsaved}
              onClick={() => run('Saving…', '', { method: 'PUT', json: draft }, true)}>Save changes</button>
            {product.status === 'NEEDS_REVIEW' && (
              <>
                <button className="primary" disabled={!!busy || unsaved}
                  onClick={() => run('Approving…', '/decision', { method: 'POST', json: { approve: true } })}>
                  Approve</button>
                <button className="danger" disabled={!!busy || unsaved} onClick={reject}>Reject</button>
              </>
            )}
            {product.status === 'APPROVED' && (
              <button className="primary" disabled={!!busy || unsaved}
                onClick={() => run('Publishing to the store…', '/publish', { method: 'POST' })}>
                {product.store_url ? 'Update in store' : 'Publish to store'}</button>
            )}
            {unsaved && <span className="muted">Save your changes first.</span>}
          </div>
        </>
      )}

      <h3>History</h3>
      <ol className="history">
        {product.logs.map((l, n) => (
          <li key={n}>
            <time>{new Date(l.at.endsWith('Z') || l.at.includes('+') ? l.at : l.at + 'Z').toLocaleString()}</time>
            <b>{l.action.replaceAll('_', ' ').toLowerCase()}</b> {l.detail}
          </li>
        ))}
      </ol>
    </>
  )
}

function pick(p) {
  return { title: p.title, description: p.description, price: p.price }
}
