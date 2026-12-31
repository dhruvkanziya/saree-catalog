import { useEffect, useState } from 'react'
import { api } from './api.js'
import Login from './Login.jsx'
import Review from './Review.jsx'
import Settings from './Settings.jsx'
import UploadForm from './UploadForm.jsx'

export const STATUS = {
  DRAFT: 'Draft',
  NEEDS_REVIEW: 'Needs review',
  APPROVED: 'Approved',
  PUBLISHED: 'Published',
  REJECTED: 'Rejected',
  FAILED: 'Failed',
}

export default function App() {
  const [products, setProducts] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [page, setPage] = useState('add') // add, product or settings
  const [loggedIn, setLoggedIn] = useState(true)
  const [mode, setMode] = useState('')
  const [error, setError] = useState('')

  async function load() {
    try {
      const health = await api('/health')
      setMode(health.ai_mode)
      setLoggedIn(health.logged_in)
      if (health.logged_in) setProducts(await api('/products'))
    } catch (e) {
      setError(e.message)
    }
  }

  // Runs once, when the page opens.
  useEffect(() => { load() }, [])

  function open(product) {
    setSelectedId(product.id)
    setPage('product')
  }

  // Put a new or changed product into the list.
  function update(product) {
    setProducts((list) =>
      list.some((p) => p.id === product.id)
        ? list.map((p) => (p.id === product.id ? product : p))
        : [product, ...list],
    )
  }

  const selected = page === 'product' && products.find((p) => p.id === selectedId)

  if (!loggedIn) return <Login onDone={load} />

  return (
    <>
      <header>
        <h1>Saree Catalog Generator</h1>
        {mode === 'mock' && <span className="tag">Mock mode: no AI cost</span>}
        <button className="right" onClick={() => setPage('settings')}>Store settings</button>
      </header>
      <main>
        <aside>
          <button className="primary wide" onClick={() => setPage('add')}>Add a saree</button>
          {products.map((p) => (
            <button key={p.id} className={p === selected ? 'item active' : 'item'}
              onClick={() => open(p)}>
              <img src={p.images[0]?.url} alt="" />
              <span>
                <b>{p.sku}</b>
                <small className={'status ' + p.status}>{STATUS[p.status]}</small>
              </span>
            </button>
          ))}
        </aside>
        <section>
          {error && <p className="error" role="alert">{error}</p>}
          {selected && <Review key={selected.id} product={selected} onChange={update} />}
          {page === 'settings' && <Settings />}
          {page === 'add' && <UploadForm onCreated={(p) => { update(p); open(p) }} />}
        </section>
      </main>
    </>
  )
}
