import React, { useState, useCallback, useRef } from 'react'
import axios from 'axios'
import marcuraLogo from './marcura.png'

const API = 'http://localhost:3000/api'

const DEFAULT_VESSEL = {
  vessel_metadata: {
    name: "SUDESTADA",
    built_year: 2010,
    flag: "MLT - Malta",
    classification_society: "Registro Italiano Navale",
    call_sign: null
  },
  technical_specs: {
    imo_number: null,
    type: "Bulk Carrier",
    dwt: 93274,
    gross_tonnage: 51300,
    net_tonnage: 31192,
    loa_meters: 229.2,
    beam_meters: 38.0,
    moulded_depth_meters: 20.7,
    lbp_meters: 222.0,
    draft_sw_s_w_t: [14.9, 0.0, 0.0],
    suez_gt: null,
    suez_nt: 49069
  },
  operational_data: {
    cargo_quantity_mt: 40000,
    days_alongside: 3.39,
    arrival_time: "2024-11-15T10:12:00",
    departure_time: "2024-11-22T13:00:00",
    activity: "Exporting Iron Ore",
    num_operations: 2,
    num_holds: 7
  }
}

const GROUND_TRUTH = {
  "Light Dues": 60062.04,
  "Port Dues": 199549.22,
  "Towage Dues": 147074.38,
  "VTS Dues": 33315.75,
  "Pilotage Dues": 47189.94,
  "Running Lines Dues": 19639.50,
}

const PORTS = [
  "Durban", "Cape Town", "Richards Bay", "Port Elizabeth",
  "Ngqura", "Saldanha Bay", "East London", "Mossel Bay"
]

const fmt = (n) => n != null
  ? new Intl.NumberFormat('en-ZA', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(n)
  : '—'

const DUE_ICONS = {
  "Light Dues": "🔦",
  "Port Dues": "⚓",
  "VTS Dues": "📡",
  "Towage Dues": "🚢",
  "Pilotage Dues": "🧭",
  "Running Lines Dues": "🪢",
}

export default function App() {
  const [apiStatus, setApiStatus] = useState('checking')
  const [port, setPort] = useState('Durban')
  const [vesselJson, setVesselJson] = useState(JSON.stringify(DEFAULT_VESSEL, null, 2))
  const [question, setQuestion] = useState(
    "Calculate Light Dues, Port Dues, Towage, VTS, Pilotage, Running Lines for this vessel."
  )
  const [includeVat, setIncludeVat] = useState(true)
  const [debugMode, setDebugMode] = useState(false)
  const [activeTab, setActiveTab] = useState('results')

  const [importStatus, setImportStatus] = useState(null)
  const [importing, setImporting] = useState(false)
  const [calculating, setCalculating] = useState(false)
  const [validating, setValidating] = useState(false)

  const [results, setResults] = useState(null)
  const [validationData, setValidationData] = useState(null)
  const [error, setError] = useState(null)

  const [expandedCitations, setExpandedCitations] = useState({})
  const [expandedDebug, setExpandedDebug] = useState({})

  const fileRef = useRef()

  // Health check on mount
  React.useEffect(() => {
    checkHealth()
  }, [])

  const checkHealth = async () => {
    try {
      const res = await axios.get(`${API}/health`)
      setApiStatus(res.data.index_loaded ? 'ready' : 'online')
    } catch {
      setApiStatus('error')
    }
  }

  const handleImport = async (file) => {
    if (!file || importing) return
    setImporting(true)
    setImportStatus({ type: 'loading', msg: `Importing ${file.name}…` })

    const formData = new FormData()
    formData.append('file', file)

    try {
      const res = await axios.post(`${API}/import`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })
      setImportStatus({
        type: 'success',
        msg: `✓ Imported | ${res.data.num_pages} pages | ${res.data.num_chunks} chunks | ID: ${res.data.document_id.slice(0, 8)}…`
      })
      setApiStatus('ready')
    } catch (e) {
      setImportStatus({ type: 'error', msg: `✗ ${e.response?.data?.detail || e.message}` })
    } finally {
      setImporting(false)
    }
  }

  const handleCalculate = async () => {
    setCalculating(true)
    setError(null)
    setResults(null)
    try {
      const vp = JSON.parse(vesselJson)
      const res = await axios.post(`${API}/ask`, {
        port,
        vessel_profile: vp,
        question,
        currency: 'ZAR',
        include_vat: includeVat,
        debug: debugMode,
      })
      setResults(res.data)
      setActiveTab('results')
    } catch (e) {
      const msg = e.response?.data?.detail || e.message
      setError(msg)
    } finally {
      setCalculating(false)
    }
  }

  const handleValidate = async () => {
    setValidating(true)
    setValidationData(null)
    try {
      const res = await axios.post(`${API}/validate`, {
        port,
        include_vat: false,
        tolerance_pct: 2.0,
      })
      setValidationData(res.data)
      setActiveTab('validation')
    } catch (e) {
      setError(e.response?.data?.detail || e.message)
    } finally {
      setValidating(false)
    }
  }

  const toggleCitation = (key) =>
    setExpandedCitations(prev => ({ ...prev, [key]: !prev[key] }))
  const toggleDebug = (key) =>
    setExpandedDebug(prev => ({ ...prev, [key]: !prev[key] }))

  const statusLabel = { checking: 'Checking…', online: 'Online · No PDF', ready: 'Ready', error: 'Offline' }
  const statusClass = { checking: '', online: '', ready: 'online', error: 'error' }

  const total = results?.total

  return (
    <div className="app-shell">
      <div className="footer-credit">Askan ne banaya hai</div>
      {/* ── Header ── */}
      <header className="app-header">
        <div className="app-logo">
          <img src={marcuraLogo} alt="Marcura" className="logo-image" />
          <div className="logo-text">
            <span className="logo-title">MARCURA</span>
            <span className="logo-subtitle">PORT TARIFF CALCULATOR - Made by Askan Mulla </span>
          </div>
        </div>
        <div className="header-status">
          <div className={`status-dot ${statusClass[apiStatus] || ''}`} />
          <span>{statusLabel[apiStatus] || apiStatus}</span>
          <button className="btn btn-ghost" style={{ padding: '4px 10px', fontSize: 11 }}
            onClick={checkHealth}>Refresh</button>
        </div>
      </header>

      {/* ── Body ── */}
      <div className="main-grid">
        {/* ══ LEFT PANEL ══ */}
        <aside className="left-panel">

          {/* 1. PDF Import */}
          <div className="card">
            <div className="card-header">
              <span className="card-title"><span className="card-title-dot" />PDF Import</span>
            </div>
            <div className="upload-zone">
              <input
                ref={fileRef}
                type="file"
                accept=".pdf"
                style={{ position: 'absolute', inset: 0, opacity: 0, cursor: 'pointer' }}
                onClick={e => {
                  e.currentTarget.value = ''
                }}
                onChange={e => {
                  const file = e.target.files?.[0]
                  if (file) handleImport(file)
                }}
              />
              <div className="upload-icon">{importing ? '⏳' : '📄'}</div>
              <div className="upload-text">
                {importing ? 'Processing PDF…' : 'Drop Port_Tariff.pdf here or click'}
              </div>
              <div className="upload-hint">PDF · max 50MB</div>
            </div>
            {importStatus && (
              <div className={`import-status ${importStatus.type}`}>
                {importing && <span className="spinner" style={{ marginRight: 8 }} />}
                {importStatus.msg}
              </div>
            )}
          </div>

          {/* 2. Port Selection */}
          <div className="card">
            <div className="card-header">
              <span className="card-title"><span className="card-title-dot" />Port Configuration</span>
            </div>
            <div className="field">
              <label>Port of Call</label>
              <div className="select-wrapper">
                <select value={port} onChange={e => setPort(e.target.value)}>
                  {PORTS.map(p => <option key={p}>{p}</option>)}
                </select>
              </div>
            </div>
            <div className="field">
              <label>Question / Instruction</label>
              <textarea
                value={question}
                onChange={e => setQuestion(e.target.value)}
                rows={3}
              />
            </div>
          </div>

          {/* 3. Vessel Profile */}
          <div className="card">
            <div className="card-header">
              <span className="card-title"><span className="card-title-dot" />Vessel Profile</span>
              <button
                className="btn btn-ghost"
                style={{ padding: '2px 8px', fontSize: 10 }}
                onClick={() => setVesselJson(JSON.stringify(DEFAULT_VESSEL, null, 2))}
              >Reset</button>
            </div>
            <div className="json-editor">
              <div className="json-editor-toolbar">
                <span>JSON · vessel_profile</span>
                <span className="chip">SUDESTADA · GT 51,300</span>
              </div>
              <textarea
                value={vesselJson}
                onChange={e => setVesselJson(e.target.value)}
                style={{ minHeight: 280 }}
                spellCheck={false}
              />
            </div>
          </div>

          {/* 4. Options */}
          <div className="card">
            <div className="card-header">
              <span className="card-title"><span className="card-title-dot" />Options</span>
            </div>
            <div className="toggle-row">
              <span className="toggle-label">Include 15% VAT</span>
              <button
                className={`toggle ${includeVat ? 'on' : ''}`}
                onClick={() => setIncludeVat(v => !v)}
              />
            </div>
            <div className="toggle-row">
              <span className="toggle-label">Debug Mode (show retrieval)</span>
              <button
                className={`toggle ${debugMode ? 'on' : ''}`}
                onClick={() => setDebugMode(v => !v)}
              />
            </div>
          </div>

          {/* 5. Action buttons */}
          <button
            className="btn btn-primary btn-full"
            onClick={handleCalculate}
            disabled={calculating || apiStatus === 'error'}
          >
            {calculating
              ? <><span className="spinner" />Computing…</>
              : '⚡ Calculate Port Dues'}
          </button>

          <button
            className="btn btn-gold btn-full"
            onClick={handleValidate}
            disabled={validating || apiStatus === 'error'}
          >
            {validating
              ? <><span className="spinner" />Validating…</>
              : '✅ Run Durban Validation'}
          </button>
          <div className="hint" style={{ marginTop: 8 }}>
            Validation compares against SUDESTADA ground truth.
          </div>
        </aside>

        {/* ══ RIGHT PANEL ══ */}
        <main className="right-panel">

          {error && (
            <div className="banner banner-error fade-in">
              ⚠ {error}
            </div>
          )}

          {/* Tab bar */}
          <div className="tab-bar">
            <button className={`tab ${activeTab === 'results' ? 'active' : ''}`} onClick={() => setActiveTab('results')}>
              Results
            </button>
            <button className={`tab ${activeTab === 'validation' ? 'active' : ''}`} onClick={() => setActiveTab('validation')}>
              Validation
            </button>
            {debugMode && results?.retrieval_debug && (
              <button className={`tab ${activeTab === 'debug' ? 'active' : ''}`} onClick={() => setActiveTab('debug')}>
                Debug
              </button>
            )}
          </div>

          {/* ── RESULTS TAB ── */}
          {activeTab === 'results' && (
            <>
              {!results && !calculating && (
                <div className="empty-state fade-in">
                  <div className="empty-state-icon">🚢</div>
                  <div className="empty-state-text">No calculation yet</div>
                  <div className="empty-state-sub">
                    1. Import Port_Tariff.pdf → 2. Select port → 3. Click Calculate
                  </div>
                </div>
              )}

              {results && (
                <div className="fade-in">
                  <div className="results-header">
                    <h2 className="results-title">Port Dues — {results.port}</h2>
                    <span className="results-port mono">
                      {results.currency} {results.include_vat ? '(incl. VAT 15%)' : '(excl. VAT)'}
                    </span>
                  </div>

                  {/* Metrics */}
                  <div className="metrics-grid" style={{ marginBottom: 20, marginTop: 12 }}>
                    <div className="metric-card">
                      <div className="metric-label">Total Due</div>
                      <div className="metric-value" style={{ fontSize: 16 }}>
                        R {fmt(total)}
                      </div>
                      <div className="metric-sub">{results.currency}</div>
                    </div>
                    <div className="metric-card">
                      <div className="metric-label">Line Items</div>
                      <div className="metric-value">{results.line_items.length}</div>
                      <div className="metric-sub">dues computed</div>
                    </div>
                    <div className="metric-card">
                      <div className="metric-label">Warnings</div>
                      <div className="metric-value" style={{ color: results.warnings.length ? 'var(--gold)' : 'var(--green)' }}>
                        {results.warnings.length}
                      </div>
                      <div className="metric-sub">{results.warnings.length === 0 ? 'all clear' : 'review needed'}</div>
                    </div>
                  </div>

                  {/* Dues table */}
                  <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
                    <table className="dues-table">
                      <thead>
                        <tr>
                          <th>Due Type</th>
                          <th>Formula Summary</th>
                          <th>Citations</th>
                          <th>Amount (ZAR)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {results.line_items.map((item, i) => {
                          const key = `item-${i}`
                          const citKey = `cit-${i}`
                          const dbgKey = `dbg-${i}`
                          const conf = item.confidence || 1
                          return (
                            <tr key={key}>
                              <td>
                                <div className="due-name">
                                  {DUE_ICONS[item.name] || '💰'} {item.name}
                                </div>
                                <div style={{ marginTop: 4 }}>
                                  <span className="chip" style={{ fontSize: 9 }}>
                                    conf {(conf * 100).toFixed(0)}%
                                  </span>
                                </div>
                                {item.warnings?.length > 0 && (
                                  <div style={{ marginTop: 4, fontSize: 10, color: 'var(--gold)' }}>
                                    ⚠ {item.warnings[0]}
                                  </div>
                                )}
                              </td>
                              <td>
                                <div className="due-formula">
                                  {item.formula_steps?.slice(0, 3).map((s, si) => (
                                    <div key={si} style={{ borderLeft: '2px solid var(--border)', paddingLeft: 6, marginBottom: 2 }}>
                                      {s}
                                    </div>
                                  ))}
                                  {item.formula_steps?.length > 3 && (
                                    <div style={{ color: 'var(--text-muted)', fontSize: 10 }}>
                                      +{item.formula_steps.length - 3} more steps…
                                    </div>
                                  )}
                                </div>
                              </td>
                              <td>
                                {item.citations?.length > 0 ? (
                                  <>
                                    <button
                                      className="citation-toggle"
                                      onClick={() => toggleCitation(citKey)}
                                    >
                                      {expandedCitations[citKey] ? '▲ hide' : `▼ ${item.citations.length} citation(s)`}
                                    </button>
                                    {expandedCitations[citKey] && (
                                      <div className="citations-panel slide-in">
                                        {item.citations.map((c, ci) => (
                                          <div key={ci} className="citation-item">
                                            <div>
                                              <span className="citation-page">Pg {c.page}</span>
                                              {c.section && <span style={{ color: 'var(--accent-dim)', marginLeft: 6 }}>§{c.section}</span>}
                                            </div>
                                            <div className="citation-quote">"{c.quote?.slice(0, 120)}…"</div>
                                            <div className="citation-conf">confidence: {(c.confidence * 100).toFixed(0)}%</div>
                                          </div>
                                        ))}
                                      </div>
                                    )}
                                  </>
                                ) : <span style={{ color: 'var(--text-muted)', fontSize: 11 }}>—</span>}

                                {debugMode && item.extracted_rule && (
                                  <div style={{ marginTop: 6 }}>
                                    <button
                                      className="citation-toggle"
                                      onClick={() => toggleDebug(dbgKey)}
                                    >
                                      {expandedDebug[dbgKey] ? '▲ hide rule' : '▼ rule JSON'}
                                    </button>
                                    {expandedDebug[dbgKey] && (
                                      <div className="debug-panel slide-in" style={{ marginTop: 6 }}>
                                        <pre>{JSON.stringify(item.extracted_rule, null, 2)}</pre>
                                      </div>
                                    )}
                                  </div>
                                )}
                              </td>
                              <td>
                                <div className={`due-amount ${item.amount == null ? 'null' : ''}`}>
                                  {item.amount != null ? `R ${fmt(item.amount)}` : 'NULL'}
                                </div>
                              </td>
                            </tr>
                          )
                        })}
                        <tr className="total-row">
                          <td colSpan={3} style={{ textAlign: 'right', color: 'var(--text-secondary)', fontSize: 13 }}>
                            TOTAL {results.include_vat ? '(incl. VAT 15%)' : '(excl. VAT)'}
                          </td>
                          <td>R {fmt(total)}</td>
                        </tr>
                      </tbody>
                    </table>
                  </div>

                  {/* Assumptions & Warnings */}
                  {results.assumptions?.length > 0 && (
                    <div className="banner banner-info" style={{ marginTop: 12 }}>
                      <strong>Assumptions:</strong>
                      <ul style={{ marginTop: 6, paddingLeft: 16 }}>
                        {results.assumptions.map((a, i) => <li key={i}>{a}</li>)}
                      </ul>
                    </div>
                  )}
                  {results.warnings?.length > 0 && (
                    <div className="banner banner-warning" style={{ marginTop: 8 }}>
                      <strong>⚠ Warnings:</strong>
                      <ul style={{ marginTop: 6, paddingLeft: 16 }}>
                        {results.warnings.map((w, i) => <li key={i}>{w}</li>)}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </>
          )}

          {/* ── VALIDATION TAB ── */}
          {activeTab === 'validation' && (
            <>
              {!validationData && (
                <div className="empty-state fade-in">
                  <div className="empty-state-icon">✅</div>
                  <div className="empty-state-text">No validation run yet</div>
                  <div className="empty-state-sub">Click "Run Durban Validation" to compare against ground truth</div>
                </div>
              )}

              {validationData && (
                <div className="fade-in">
                  <div className="results-header" style={{ marginBottom: 16 }}>
                    <h2 className="results-title">
                      Validation — {validationData.port}
                    </h2>
                    <span className={`badge ${validationData.all_pass ? 'badge-pass' : 'badge-fail'}`} style={{ fontSize: 14 }}>
                      {validationData.all_pass ? '✅ ALL PASS' : '❌ FAIL'}
                    </span>
                  </div>

                  <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
                    <table className="validation-table">
                      <thead>
                        <tr>
                          <th style={{ textAlign: 'left' }}>Due Type</th>
                          <th>Computed (ZAR)</th>
                          <th>Target (ZAR)</th>
                          <th>Δ Abs</th>
                          <th>Δ %</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {validationData.results.map((r, i) => {
                          const dp = r.delta_pct
                          const dpClass = dp == null ? 'delta-zero'
                            : Math.abs(dp) < 0.001 ? 'delta-zero'
                              : dp > 0 ? 'delta-pos' : 'delta-neg'
                          return (
                            <React.Fragment key={i}>
                              <tr>
                                <td style={{ textAlign: 'left' }}>
                                  {DUE_ICONS[r.name] || '💰'} {r.name}
                                </td>
                                <td>{r.computed != null ? `R ${fmt(r.computed)}` : 'NULL'}</td>
                                <td style={{ color: 'var(--text-muted)' }}>R {fmt(r.target)}</td>
                                <td className={dpClass}>
                                  {r.delta_abs != null ? `${r.delta_abs >= 0 ? '+' : ''}R ${fmt(r.delta_abs)}` : '—'}
                                </td>
                                <td className={dpClass}>
                                  {dp != null ? `${dp >= 0 ? '+' : ''}${dp.toFixed(2)}%` : '—'}
                                </td>
                                <td>
                                  <span className={`badge ${r.passed ? 'badge-pass' : 'badge-fail'}`}>
                                    {r.passed ? '✓ PASS' : '✗ FAIL'}
                                  </span>
                                </td>
                              </tr>
                              {!r.passed && r.fix_hints?.length > 0 && (
                                <tr>
                                  <td colSpan={6} style={{ padding: '4px 12px 12px', textAlign: 'left' }}>
                                    <div className="fix-hints">
                                      <strong style={{ color: 'var(--red)' }}>Fix Plan:</strong>
                                      <ul style={{ marginTop: 4, paddingLeft: 14 }}>
                                        {r.fix_hints.map((h, hi) => <li key={hi} style={{ marginBottom: 2 }}>{h}</li>)}
                                      </ul>
                                    </div>
                                  </td>
                                </tr>
                              )}
                            </React.Fragment>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>

                  {/* Ground truth reference */}
                  <div className="card" style={{ marginTop: 16 }}>
                    <div className="card-header">
                      <span className="card-title"><span className="card-title-dot" />Ground Truth Reference (Durban · SUDESTADA)</span>
                    </div>
                    {Object.entries(GROUND_TRUTH).map(([k, v]) => (
                      <div key={k} className="info-row">
                        <span className="info-key">{DUE_ICONS[k]} {k}</span>
                        <span className="info-val">R {fmt(v)}</span>
                      </div>
                    ))}
                    <div className="info-row" style={{ borderTop: '2px solid var(--accent-dim)', marginTop: 8, paddingTop: 8 }}>
                      <span className="info-key" style={{ color: 'var(--gold)', fontWeight: 700 }}>TOTAL</span>
                      <span className="info-val" style={{ color: 'var(--gold)', fontWeight: 700 }}>
                        R {fmt(Object.values(GROUND_TRUTH).reduce((a, b) => a + b, 0))}
                      </span>
                    </div>
                    <div style={{ marginTop: 10, fontSize: 10, color: 'var(--text-muted)', fontFamily: 'var(--mono)' }}>
                      Tolerance: ±{validationData.tolerance_pct}% · VAT {validationData.include_vat ? 'included' : 'excluded'}
                    </div>
                  </div>
                </div>
              )}
            </>
          )}

          {/* ── DEBUG TAB ── */}
          {activeTab === 'debug' && results?.retrieval_debug && (
            <div className="fade-in">
              <h2 className="results-title" style={{ marginBottom: 16 }}>Retrieval Debug</h2>
              {Object.entries(results.retrieval_debug).map(([due, chunks]) => (
                <div key={due} className="card" style={{ marginBottom: 16 }}>
                  <div className="card-header">
                    <span className="card-title"><span className="card-title-dot" />{due}</span>
                    <span className="chip">{chunks.length} chunks</span>
                  </div>
                  {chunks.map((c, i) => (
                    <div key={i} style={{
                      padding: '10px 0', borderBottom: i < chunks.length - 1 ? '1px solid var(--border)' : 'none'
                    }}>
                      <div style={{ display: 'flex', gap: 12, alignItems: 'center', marginBottom: 4 }}>
                        <span className="chip">pg {c.page_numbers?.join(',')}</span>
                        <span className="chip">§{c.section || '?'}</span>
                        <span className="chip" style={{ color: 'var(--accent)' }}>score {c.score?.toFixed(4)}</span>
                      </div>
                      <div style={{ fontSize: 11, color: 'var(--text-muted)', fontFamily: 'var(--mono)', lineHeight: 1.6 }}>
                        {c.snippet}
                      </div>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          )}
        </main>
      </div>
    </div>
  )
}
