import { useCallback, useEffect, useMemo, useState } from 'react'

const API = 'http://127.0.0.1:8000/api'
const ACTORS = [
  { label: 'Alice · Tenant East', email: 'alice@east.test', token: 'alice-east-token' },
  { label: 'Bob · Tenant West', email: 'bob@west.test', token: 'bob-west-token' },
]

function Icon({ children, className = '' }) {
  return <span className={`icon ${className}`} aria-hidden="true">{children}</span>
}

function formatDate(value) {
  if (!value) return '—'
  return value.replace('T', ' ').replace(/([+-]\d\d:\d\d)$/, '')
}

export default function App() {
  const [actorToken, setActorToken] = useState(ACTORS[0].token)
  const [meta, setMeta] = useState(null)
  const [items, setItems] = useState([])
  const [page, setPage] = useState(1)
  const [pageSize] = useState(10)
  const [total, setTotal] = useState(0)
  const [pages, setPages] = useState(1)
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState('issued_at')
  const [order, setOrder] = useState('desc')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(null)
  const [bulkOpen, setBulkOpen] = useState(false)
  const [courseId, setCourseId] = useState('')
  const [bulkBusy, setBulkBusy] = useState(false)
  const [bulkResult, setBulkResult] = useState(null)
  const [notice, setNotice] = useState('')

  const actor = useMemo(() => ACTORS.find((a) => a.token === actorToken) || ACTORS[0], [actorToken])
  const headers = useMemo(() => ({ 'X-Actor-Token': actorToken }), [actorToken])

  const loadMeta = useCallback(async () => {
    const response = await fetch(`${API}/me`, { headers })
    if (!response.ok) throw new Error(`加载账户信息失败（${response.status}）`)
    const data = await response.json()
    setMeta(data)
    if (data.courses.length) setCourseId(String(data.courses[0].id))
  }, [headers])

  const loadList = useCallback(async (opts = {}) => {
    setLoading(true)
    setError('')
    const params = new URLSearchParams({
      q: opts.query ?? query,
      page: String(opts.page ?? page),
      page_size: String(pageSize),
      sort: opts.sort ?? sort,
      order: opts.order ?? order,
    })
    try {
      const response = await fetch(`${API}/certificates?${params}`, { headers })
      if (!response.ok) throw new Error(`加载证书失败（${response.status}）`)
      const data = await response.json()
      setItems(data.items)
      setTotal(data.total)
      setPages(Math.max(1, data.pages))
      setPage(data.page)
    } catch (err) {
      setError(err.message || '网络连接失败，请确认后端已启动')
      setItems([])
    } finally {
      setLoading(false)
    }
  }, [headers, query, page, pageSize, sort, order])

  useEffect(() => {
    loadMeta().catch((err) => setError(err.message))
  }, [loadMeta])

  useEffect(() => {
    const handle = setTimeout(() => loadList({ page: 1 }), 180)
    return () => clearTimeout(handle)
  }, [actorToken, query, sort, order])

  useEffect(() => {
    if (page !== 1) loadList({ page })
  }, [page])

  async function openDetail(id) {
    try {
      const response = await fetch(`${API}/certificates/${id}`, { headers })
      if (!response.ok) throw new Error('无法读取证书详情')
      setSelected(await response.json())
    } catch (err) {
      setNotice(err.message)
    }
  }

  async function revokeCertificate() {
    if (!selected || !window.confirm(`确定撤销证书 ${selected.serial} 吗？此操作会写入审计日志。`)) return
    const response = await fetch(`${API}/certificates/${selected.id}/revoke`, { method: 'POST', headers })
    if (!response.ok) {
      setNotice(`撤销失败（${response.status}）`)
      return
    }
    setNotice('证书已撤销，审计记录已写入')
    setSelected(null)
    await Promise.all([loadMeta(), loadList()])
  }

  async function runBulkIssue() {
    if (!courseId) return
    setBulkBusy(true)
    setBulkResult(null)
    try {
      const response = await fetch(`${API}/certificates/bulk-issue`, {
        method: 'POST',
        headers: { ...headers, 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
        body: JSON.stringify({ course_id: Number(courseId) }),
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.detail || `批量发证失败（${response.status}）`)
      setBulkResult(data)
      await Promise.all([loadMeta(), loadList()])
    } catch (err) {
      setNotice(err.message)
    } finally {
      setBulkBusy(false)
    }
  }

  async function exportCsv() {
    const params = new URLSearchParams({ q: query, sort, order })
    try {
      const response = await fetch(`${API}/certificates/export.csv?${params}`, { headers })
      if (!response.ok) throw new Error(`导出失败（${response.status}）`)
      const blob = await response.blob()
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `certificates-${meta?.tenant?.id || 'tenant'}.csv`
      link.click()
      URL.revokeObjectURL(url)
      setNotice('CSV 导出已完成')
    } catch (err) {
      setNotice(err.message)
    }
  }

  function changeSort(field) {
    if (sort === field) setOrder(order === 'asc' ? 'desc' : 'asc')
    else { setSort(field); setOrder('asc') }
    setPage(1)
  }

  const sortMark = (field) => sort === field ? (order === 'asc' ? '↑' : '↓') : '↕'

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Icon>✦</Icon></div>
          <div><strong>Northstar</strong><small>LEARNING PLATFORM</small></div>
        </div>
        <div className="workspace-label">WORKSPACE</div>
        <button className="nav-item active"><Icon>▤</Icon><span>证书管理</span><span className="nav-count">{meta?.stats?.total ?? '—'}</span></button>
        <div className="sidebar-bottom">
          <div className="sidebar-help"><div className="help-icon">?</div><div><b>需要帮助？</b><small>查看管理指南</small></div><span>↗</span></div>
          <div className="user-mini"><div className="avatar">{actor.email.slice(0, 1).toUpperCase()}</div><div><b>{actor.email}</b><small>Tenant administrator</small></div><span className="more">···</span></div>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><b>证书管理</b></div>
          <div className="top-actions">
            <span className="environment"><i /> DEMO ENVIRONMENT</span>
            <label className="actor-select-label"><span>当前身份</span>
              <select value={actorToken} onChange={(e) => { setActorToken(e.target.value); setPage(1); setSelected(null); setMeta(null) }}>
                {ACTORS.map((a) => <option key={a.token} value={a.token}>{a.label}</option>)}
              </select>
            </label>
            <div className="top-avatar">{actor.email[0].toUpperCase()}</div>
          </div>
        </header>

        <section className="page-heading">
          <div>
            <div className="eyebrow">CERTIFICATE OPERATIONS</div>
            <h1>证书管理</h1>
            <p>查看、签发和管理学习者的课程完成证书。</p>
          </div>
          <div className="heading-actions">
            <button className="button button-secondary" onClick={exportCsv}><Icon>⇩</Icon> 导出 CSV</button>
            <button className="button button-primary" onClick={() => { setBulkOpen(true); setBulkResult(null) }}><Icon>＋</Icon> 批量发证</button>
          </div>
        </section>

        <section className="stats-grid">
          <div className="stat-card"><div className="stat-top"><span>证书总数</span><span className="stat-icon blue">▤</span></div><strong>{meta?.stats?.total?.toLocaleString() ?? '—'}</strong><small>当前租户累计签发</small></div>
          <div className="stat-card"><div className="stat-top"><span>有效证书</span><span className="stat-icon green">✓</span></div><strong>{meta?.stats?.active?.toLocaleString() ?? '—'}</strong><small>当前状态为有效</small></div>
          <div className="stat-card"><div className="stat-top"><span>已撤销</span><span className="stat-icon amber">↶</span></div><strong>{meta?.stats?.revoked?.toLocaleString() ?? '—'}</strong><small>已完成撤销操作</small></div>
          <div className="stat-card tenant-card"><div className="stat-top"><span>当前租户</span><span className="stat-icon violet">⌂</span></div><strong className="tenant-name">{meta?.tenant?.name ?? '加载中…'}</strong><small>{meta?.tenant?.timezone ?? '—'}</small></div>
        </section>

        <section className="table-panel">
          <div className="panel-header">
            <div><h2>证书记录</h2><p>管理当前租户的所有学习者证书</p></div>
            <div className="table-tools">
              <div className="search-box"><Icon>⌕</Icon><input value={query} onChange={(e) => { setQuery(e.target.value); setPage(1) }} placeholder="搜索学员姓名或证书编号"/><kbd>⌘ K</kbd></div>
              <button className="icon-button" title="刷新" onClick={() => loadList()}><Icon>↻</Icon></button>
            </div>
          </div>
          <div className="table-meta"><span>共 <b>{total.toLocaleString()}</b> 条记录</span><span className="timezone-label"><Icon>◷</Icon> 时间显示：{meta?.tenant?.timezone || '—'}</span></div>
          <div className="table-wrap">
            <table>
              <thead><tr>
                <th><button onClick={() => changeSort('serial')}>证书编号 <span>{sortMark('serial')}</span></button></th>
                <th><button onClick={() => changeSort('learner')}>学员 <span>{sortMark('learner')}</span></button></th>
                <th><button onClick={() => changeSort('course')}>课程 <span>{sortMark('course')}</span></button></th>
                <th><button onClick={() => changeSort('issued_at')}>签发时间（本地） <span>{sortMark('issued_at')}</span></button></th>
                <th><button onClick={() => changeSort('status')}>状态 <span>{sortMark('status')}</span></button></th>
                <th><span className="sr-only">操作</span></th>
              </tr></thead>
              <tbody>
                {loading && <tr><td colSpan="6"><div className="table-state"><span className="spinner"/>正在加载证书…</div></td></tr>}
                {!loading && error && <tr><td colSpan="6"><div className="table-state error-state">{error}<button onClick={() => loadList()}>重试</button></div></td></tr>}
                {!loading && !error && items.length === 0 && <tr><td colSpan="6"><div className="table-state empty-state"><div className="empty-symbol">⌕</div><b>没有找到证书</b><span>尝试更换搜索关键词，或为符合条件的学员批量发证。</span></div></td></tr>}
                {!loading && !error && items.map((item) => <tr key={item.id} onClick={() => openDetail(item.id)} className="data-row">
                  <td><span className="serial">{item.serial}</span></td>
                  <td><div className="learner-cell"><div className="learner-avatar">{item.learner_name.split(' ').map((x) => x[0]).join('').slice(0, 2)}</div><b>{item.learner_name}</b></div></td>
                  <td>{item.course_title}</td>
                  <td><span className="date-cell">{formatDate(item.issued_local_datetime)}</span></td>
                  <td><span className={`status-pill ${item.status}`}>{item.status === 'active' ? '有效' : '已撤销'}</span></td>
                  <td><button className="row-more" onClick={(e) => { e.stopPropagation(); openDetail(item.id) }}>···</button></td>
                </tr>)}
              </tbody>
            </table>
          </div>
          <div className="table-footer"><span>显示第 {total === 0 ? 0 : (page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} 条，共 {total.toLocaleString()} 条</span><div className="pagination"><button disabled={page <= 1 || loading} onClick={() => setPage((p) => p - 1)}>←</button><span>第 <b>{page}</b> / {pages} 页</span><button disabled={page >= pages || loading} onClick={() => setPage((p) => p + 1)}>→</button></div></div>
        </section>
        <footer className="page-footer"><span>Northstar Admin Console <i>·</i> Demo build</span><span>Tenant-scoped access <i>·</i> Audit enabled</span></footer>
      </main>

      {bulkOpen && <div className="modal-backdrop" onClick={() => !bulkBusy && setBulkOpen(false)}><section className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-heading"><div><div className="eyebrow">BULK OPERATION</div><h2>批量签发证书</h2><p>系统只会为已完成课程且尚未获得证书的学员签发。</p></div><button className="close-button" onClick={() => setBulkOpen(false)}>×</button></div>
        <label className="field-label">选择课程<select value={courseId} onChange={(e) => setCourseId(e.target.value)}>{meta?.courses?.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}</select></label>
        <div className="info-note"><Icon>ⓘ</Icon><span>重复提交保护已启用。每次操作使用独立幂等键，重复请求不会重复签发。</span></div>
        {bulkBusy && <div className="operation-progress"><span className="spinner"/>正在处理符合条件的学员…</div>}
        {bulkResult && <div className="result-box"><div className="result-summary"><b>操作完成</b><span className="operation-id">{bulkResult.operation_id.slice(0, 8)}</span></div><div className="result-counts"><div><b>{bulkResult.summary.issued}</b><small>已签发</small></div><div><b>{bulkResult.summary.skipped}</b><small>已跳过</small></div><div><b>{bulkResult.summary.failed}</b><small>失败</small></div></div><div className="outcome-list">{bulkResult.outcomes.map((o, i) => <div key={`${o.learner}-${i}`}><span>{o.learner}</span><span className={`outcome-status ${o.status}`}>{o.status === 'issued' ? '已签发' : o.status === 'skipped' ? `已跳过 · ${o.reason}` : `失败 · ${o.reason}`}</span></div>)}</div></div>}
        <div className="modal-actions"><button className="button button-secondary" onClick={() => setBulkOpen(false)}>{bulkResult ? '关闭' : '取消'}</button>{!bulkResult && <button className="button button-primary" disabled={bulkBusy || !courseId} onClick={runBulkIssue}>{bulkBusy ? '处理中…' : '确认批量签发'}</button>}</div>
      </section></div>}

      {selected && <div className="modal-backdrop" onClick={() => setSelected(null)}><section className="modal detail-modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-heading"><div><div className="eyebrow">CERTIFICATE DETAIL</div><h2>证书详情</h2><p>证书信息及相关审计记录</p></div><button className="close-button" onClick={() => setSelected(null)}>×</button></div>
        <div className="detail-serial"><span>证书编号</span><b>{selected.serial}</b><span className={`status-pill ${selected.status}`}>{selected.status === 'active' ? '有效' : '已撤销'}</span></div>
        <div className="detail-grid"><div><small>学员</small><b>{selected.learner_name}</b></div><div><small>课程</small><b>{selected.course_title}</b></div><div><small>签发时间（租户本地）</small><b>{formatDate(selected.issued_local_datetime)}</b></div><div><small>当前状态</small><b>{selected.status === 'active' ? '有效' : '已撤销'}</b></div></div>
        <div className="audit-heading">审计记录 <span>{selected.audit_events?.length || 0}</span></div>
        <div className="audit-list">{selected.audit_events?.map((event, i) => <div key={i}><i className={event.action === 'REVOKED' ? 'audit-dot revoked' : 'audit-dot'}/><div><b>{event.action === 'ISSUED' ? '签发证书' : '撤销证书'}</b><small>{event.actor_email} · {event.occurred_at}</small></div></div>)}</div>
        <div className="modal-actions"><button className="button button-secondary" onClick={() => setSelected(null)}>关闭</button>{selected.status === 'active' && <button className="button button-danger" onClick={revokeCertificate}>撤销证书</button>}</div>
      </section></div>}

      {notice && <div className="toast" onClick={() => setNotice('')}><span>✓</span>{notice}<button>×</button></div>}
    </div>
  )
}
