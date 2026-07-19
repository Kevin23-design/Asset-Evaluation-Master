import { FormEvent, useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Activity, ArrowUpRight, Check, ChevronRight, CircleAlert, Download, ExternalLink,
  FileImage, Globe2, History, Info, LoaderCircle, Menu, PackageSearch, Plus, RefreshCw,
  Search, Settings2, ShieldCheck, Sparkles, Upload, X,
} from 'lucide-react'
import { Link, Navigate, Route, Routes, useNavigate, useParams } from 'react-router-dom'
import { api } from './api'
import type { Candidate, OfficialRun, ProgressEvent, Task, TaskImage, TaskStatus } from './types'

const statusText: Record<TaskStatus, string> = {
  queued: '等待中', running: '执行中', completed: '已完成', failed: '失败', interrupted: '已中断',
}

function StatusBadge({ status }: { status: string }) {
  return <span className={`status status-${status}`}><span />{statusText[status as TaskStatus] || status}</span>
}

function App() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const tasks = useQuery({ queryKey: ['tasks'], queryFn: api.listTasks, refetchInterval: 5000 })
  return (
    <div className="app-shell">
      <header className="mobile-header">
        <button className="icon-button" onClick={() => setSidebarOpen(true)} aria-label="打开任务列表"><Menu /></button>
        <strong>资产评估工作台</strong>
      </header>
      <aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`}>
        <div className="brand-row">
          <div className="brand-mark"><PackageSearch /></div>
          <div><strong>资产评估工作台</strong><span>本地图片检索与估价</span></div>
          <button className="icon-button sidebar-close" onClick={() => setSidebarOpen(false)} aria-label="关闭"><X /></button>
        </div>
        <Link to="/new" className="new-task-button" onClick={() => setSidebarOpen(false)}><Plus />新建评估任务</Link>
        <div className="sidebar-label"><History />历史任务</div>
        <nav className="task-nav">
          {tasks.data?.items.map((task) => (
            <Link key={task.id} to={`/tasks/${task.id}`} className={location.pathname.includes(task.id) ? 'active' : ''}>
              <span className="task-nav-main"><FileImage size={15} /><span>{task.name}</span></span>
              <span className="task-nav-meta">{task.finished_count}/{task.image_count}<StatusBadge status={task.status} /></span>
            </Link>
          ))}
          {!tasks.data?.items.length && <p className="empty-sidebar">还没有历史任务</p>}
        </nav>
        <div className="sidebar-footer"><span className="health-dot" />本机服务</div>
      </aside>
      {sidebarOpen && <button className="sidebar-scrim" onClick={() => setSidebarOpen(false)} aria-label="关闭菜单" />}
      <main className="main-content">
        <header className="mobile-header">
          <button className="icon-button" onClick={() => setSidebarOpen(true)} aria-label="打开菜单"><Menu size={20} /></button>
          <strong>资产评估工作台</strong>
        </header>
        <Routes>
          <Route path="/" element={<NewTaskPage />} />
          <Route path="/tasks/:taskId" element={<TaskPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  )
}

function NewTaskPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const inputRef = useRef<HTMLInputElement>(null)
  const [files, setFiles] = useState<File[]>([])
  const [dragging, setDragging] = useState(false)
  const [advanced, setAdvanced] = useState(false)
  const create = useMutation({
    mutationFn: api.createTask,
    onSuccess: async ({ task_id }) => {
      await queryClient.invalidateQueries({ queryKey: ['tasks'] })
      navigate(`/tasks/${task_id}`)
    },
  })
  const addFiles = (incoming: FileList | File[]) => {
    setFiles((current) => [...current, ...Array.from(incoming).filter((file) => file.type.startsWith('image/'))])
  }
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!files.length) return
    const data = new FormData(event.currentTarget)
    files.forEach((file) => data.append('files', file))
    create.mutate(data)
  }
  return (
    <div className="page new-task-page">
      <div className="page-title-row">
        <div><p className="eyebrow">NEW EVALUATION</p><h1>新建图片评估任务</h1><p>上传待评估图片，系统将并行检索二手商品并进行相似度校验。</p></div>
      </div>
      <form onSubmit={submit} className="task-form">
        <section className="section-block">
          <div className="section-title"><span>01</span><div><h2>选择图片</h2><p>支持 JPG、PNG、WEBP 等常见格式，单张不超过 20MB。</p></div></div>
          <div
            className={`dropzone ${dragging ? 'dragging' : ''}`}
            onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files) }}
            onClick={() => inputRef.current?.click()}
          >
            <input ref={inputRef} type="file" multiple accept="image/*" hidden onChange={(e) => e.target.files && addFiles(e.target.files)} />
            <div className="upload-icon"><Upload size={24} /></div>
            <strong>拖入图片，或点击选择文件</strong><span>可一次上传多张图片</span>
          </div>
          {files.length > 0 && <div className="file-grid">
            {files.map((file, index) => <div className="file-tile" key={`${file.name}-${file.lastModified}-${index}`}>
              <FilePreview file={file} />
              <div><strong title={file.name}>{file.name}</strong><span>{(file.size / 1024 / 1024).toFixed(2)} MB</span></div>
              <button type="button" className="icon-button" onClick={() => setFiles((list) => list.filter((_, i) => i !== index))} aria-label="移除图片"><X size={16} /></button>
            </div>)}
          </div>}
        </section>
        <section className="section-block">
          <div className="section-title"><span>02</span><div><h2>任务配置</h2><p>默认参数适用于中小规模批量检索。</p></div></div>
          <div className="config-help"><Info size={17} /><p><strong>参数如何影响任务：</strong>搜索 Agent 数与每批图片数决定图片的分组和并行方式；Top K 与候选上限决定每张原图最终返回及参与校验的商品数量。高级参数控制关键词覆盖、单词召回量、校验批量和校验 Agent 数，数值增大通常会扩大召回范围，也会增加耗时和接口压力。</p></div>
          <div className="form-grid">
            <label className="field field-wide"><span>任务名称</span><input name="name" placeholder="例如：会议室设备估价" /></label>
            <NumberField name="agents" label="搜索 Agent 数" defaultValue={2} min={1} max={20} />
            <NumberField name="agent_batch_size" label="每批图片数" defaultValue={5} min={1} max={1000} />
            <NumberField name="top_k" label="返回 Top K" defaultValue={3} min={1} max={60} />
            <NumberField name="limit" label="候选上限" defaultValue={30} min={1} max={60} />
          </div>
          <button type="button" className="text-button" onClick={() => setAdvanced(!advanced)}><Settings2 size={16} />{advanced ? '收起高级参数' : '展开高级参数'}<ChevronRight className={advanced ? 'rotated' : ''} size={15} /></button>
          {advanced && <div className="form-grid advanced-grid">
            <NumberField name="query_count" label="查询关键词数" defaultValue={4} min={1} max={8} />
            <NumberField name="per_query" label="每词返回数" defaultValue={8} min={1} max={20} />
            <NumberField name="validation_batch_size" label="校验批大小" defaultValue={5} min={1} max={20} />
            <NumberField name="validation_concurrency" label="校验 Agent 数" defaultValue={2} min={1} max={10} />
          </div>}
        </section>
        {create.error && <div className="error-banner"><CircleAlert size={17} />{create.error.message}</div>}
        <div className="form-actions">
          <span>{files.length ? `已选择 ${files.length} 张图片` : '请先选择图片'}</span>
          <button className="primary-button" disabled={!files.length || create.isPending}>
            {create.isPending ? <LoaderCircle className="spin" size={18} /> : <Search size={18} />}
            {create.isPending ? '正在创建任务' : '开始搜索'}
          </button>
        </div>
      </form>
    </div>
  )
}

function NumberField({ name, label, defaultValue, min, max }: { name: string; label: string; defaultValue: number; min: number; max: number }) {
  return <label className="field"><span>{label}</span><input type="number" name={name} defaultValue={defaultValue} min={min} max={max} required /></label>
}

function FilePreview({ file }: { file: File }) {
  const [url] = useState(() => URL.createObjectURL(file))
  useEffect(() => () => URL.revokeObjectURL(url), [url])
  return <img src={url} alt={file.name} />
}

function TaskPage() {
  const { taskId = '' } = useParams()
  const [view, setView] = useState<'progress' | 'review'>('progress')
  const [events, setEvents] = useState<ProgressEvent[]>([])
  const queryClient = useQueryClient()
  const taskQuery = useQuery({
    queryKey: ['task', taskId], queryFn: () => api.getTask(taskId),
    refetchInterval: (query) => ['queued', 'running'].includes(query.state.data?.status || '') ? 2500 : false,
  })
  const task = taskQuery.data
  useEffect(() => {
    const source = new EventSource(`/api/tasks/${taskId}/events`)
    source.addEventListener('progress', (message) => {
      const event = JSON.parse((message as MessageEvent).data) as ProgressEvent
      setEvents((current) => current.some((row) => row.id === event.id) ? current : [...current.slice(-499), event])
      if (['completed', 'failed', 'system', 'official_price'].includes(event.phase)) {
        queryClient.invalidateQueries({ queryKey: ['task', taskId] })
        queryClient.invalidateQueries({ queryKey: ['tasks'] })
      }
    })
    return () => source.close()
  }, [taskId, queryClient])
  useEffect(() => { if (task?.status === 'completed') setView('review') }, [task?.status])
  if (taskQuery.isLoading) return <LoadingState />
  if (!task) return <div className="page"><div className="error-banner">任务不存在</div></div>
  const progress = task.image_count ? Math.round(task.finished_count / task.image_count * 100) : 0
  return (
    <div className="page task-page">
      <div className="task-header">
        <div><div className="title-with-status"><h1>{task.name}</h1><StatusBadge status={task.status} /></div><p>{task.image_count} 张图片 · 创建于 {formatTime(task.created_at)}</p></div>
        <div className="header-actions">
          {['failed', 'interrupted'].includes(task.status) && <button className="secondary-button" onClick={() => api.retryTask(task.id).then(() => taskQuery.refetch())}><RefreshCw size={16} />重试</button>}
          <a className="secondary-button" href={`/api/tasks/${task.id}/export.xlsx`}><Download size={16} />导出 Excel</a>
        </div>
      </div>
      <div className="task-summary-band">
        <div className="progress-stat"><strong>{progress}%</strong><span>整体进度</span></div>
        <div className="progress-track"><span style={{ width: `${progress}%` }} /></div>
        <div className="summary-metrics"><span><b>{task.finished_count}</b> 已处理</span><span><b>{task.image_count - task.finished_count}</b> 待处理</span><span><b>{task.options.agents || 2}</b> 搜索 Agents</span><span><b>{task.options.validationConcurrency || 2}</b> 校验 Agents</span></div>
      </div>
      <div className="segmented-control" role="tablist">
        <button className={view === 'progress' ? 'active' : ''} onClick={() => setView('progress')}><Activity size={16} />实时进度</button>
        <button className={view === 'review' ? 'active' : ''} onClick={() => setView('review')}><Check size={16} />结果评估</button>
      </div>
      {view === 'progress' ? <ProgressView task={task} events={events} /> : <ReviewView task={task} refresh={() => taskQuery.refetch()} />}
    </div>
  )
}

function ProgressView({ task, events }: { task: Task; events: ProgressEvent[] }) {
  const agents = useMemo(() => buildAgentRows(task, events), [task, events])
  return <div className="progress-layout">
    <section className="worker-panel">
      <div className="panel-heading"><div><h2>Agent 状态</h2><p>按角色跟踪处理进度</p></div><span>{agents.length} 个工作单元</span></div>
      <div className="worker-list">
        {agents.map((agent) => <div className={`worker-row agent-role-${agent.role}`} key={agent.id}>
          <div className="agent-icon">{agent.role === 'search' ? <Search size={16} /> : agent.role === 'validation' ? <ShieldCheck size={17} /> : <Globe2 size={17} />}</div>
          <div><div className="agent-name-line"><strong>{agent.name}</strong><span className={`agent-state agent-state-${agent.state}`}>{agentStateText[agent.state]}</span></div><span>{agent.event?.message || agent.idleMessage}</span></div>
          {agent.state === 'running' ? <LoaderCircle className="spin" size={17} /> : agent.state === 'completed' ? <Check size={17} /> : agent.state === 'failed' ? <CircleAlert size={17} /> : <span className="idle-dot" />}
        </div>)}
      </div>
    </section>
    <section className="log-panel">
      <div className="panel-heading"><div><h2>执行日志</h2><p>搜索与校验实时记录</p></div><span className="live-indicator"><i />LIVE</span></div>
      <div className="log-stream">
        {events.length ? events.map((event) => <div className={`log-row ${event.level === 'error' ? 'log-error' : ''}`} key={event.id}>
          <time>{new Date(event.timestamp).toLocaleTimeString('zh-CN', { hour12: false })}</time><span className={`phase-tag phase-${event.phase}`}>{event.phase}</span><p>{event.message}</p>
        </div>) : <div className="empty-state"><LoaderCircle className="spin" size={22} /><p>正在等待任务日志</p></div>}
      </div>
    </section>
  </div>
}

type AgentRole = 'search' | 'validation' | 'official_search'
type AgentState = 'idle' | 'running' | 'completed' | 'failed'
type AgentRow = { id: string; name: string; role: AgentRole; state: AgentState; event?: ProgressEvent; idleMessage: string }

const agentStateText: Record<AgentState, string> = { idle: '空闲', running: '运行中', completed: '已完成', failed: '失败' }

function eventRole(event: ProgressEvent): AgentRole | undefined {
  if (event.agent_role && event.agent_role !== 'system') return event.agent_role
  if (event.phase === 'validation') return 'validation'
  if (event.phase === 'official_price') return 'official_search'
  if (event.worker_id) return 'search'
  return undefined
}

function eventAgentId(event: ProgressEvent, role: AgentRole): string {
  if (event.agent_id) return event.agent_id
  if (role === 'official_search') return 'official-legacy'
  return `${role}-${event.worker_id || 'agent-1'}`
}

function eventState(event: ProgressEvent, role: AgentRole): AgentState {
  if (event.agent_state) return event.agent_state
  if (event.level === 'error' || event.phase === 'failed' || event.message.startsWith('[失败]') || event.message.includes('校验失败') || event.message.includes('查询失败')) return 'failed'
  if (event.phase === 'completed' || event.phase === 'result') return 'completed'
  if (role === 'validation' && event.message.includes('校验完成')) return 'completed'
  if (role === 'official_search' && event.message.includes('查询完成')) return 'completed'
  return 'running'
}

function buildAgentRows(task: Task, events: ProgressEvent[]): AgentRow[] {
  const latest = new Map<string, { event: ProgressEvent; role: AgentRole }>()
  events.forEach((event) => {
    const role = eventRole(event)
    if (role) latest.set(eventAgentId(event, role), { event, role })
  })
  const searchCount = Number(task.options.agents || 2)
  const validationCount = Number(task.options.validationConcurrency || 2)
  const rows: AgentRow[] = []
  for (let index = 1; index <= searchCount; index += 1) {
    const searchId = `search-agent-${index}`
    const current = latest.get(searchId)
    rows.push({ id: searchId, name: `搜索 Agent-${index}`, role: 'search', state: current ? eventState(current.event, 'search') : 'idle', event: current?.event, idleMessage: '等待分配搜索任务' })
  }
  for (let index = 1; index <= validationCount; index += 1) {
    const validationId = `validation-agent-${index}`
    const current = latest.get(validationId)
    rows.push({ id: validationId, name: `校验 Agent-${index}`, role: 'validation', state: current ? eventState(current.event, 'validation') : 'idle', event: current?.event, idleMessage: '等待候选商品进入校验' })
  }
  const officialIds = [...latest.entries()].filter(([, value]) => value.role === 'official_search')
  if (!officialIds.length) {
    rows.push({ id: 'official-idle', name: '官网搜索 Agent-1', role: 'official_search', state: 'idle', idleMessage: '等待人工触发官网价格查询' })
  } else {
    officialIds.forEach(([id, current], index) => rows.push({ id, name: `官网搜索 Agent-${index + 1}`, role: 'official_search', state: eventState(current.event, 'official_search'), event: current.event, idleMessage: '等待人工触发官网价格查询' }))
  }
  return rows
}

function ReviewView({ task, refresh }: { task: Task; refresh: () => void }) {
  if (!task.images?.length) return <div className="empty-state"><FileImage size={28} /><p>暂无图片结果</p></div>
  return <div className="review-list">{task.images.map((image, index) => <EvaluationItem key={image.id} task={task} image={image} index={index} refresh={refresh} />)}</div>
}

function EvaluationItem({ task, image, index, refresh }: { task: Task; image: TaskImage; index: number; refresh: () => void }) {
  const recognition = image.result?.recognition || {}
  const results = image.result?.results || []
  const [price, setPrice] = useState(image.valuation_price?.toString() || '')
  const [note, setNote] = useState(image.valuation_note || '')
  const [officialOpen, setOfficialOpen] = useState(false)
  const valuation = useMutation({ mutationFn: () => api.saveValuation(task.id, image.id, price === '' ? null : Number(price), note), onSuccess: refresh })
  return <article className="evaluation-item">
    <div className="evaluation-heading"><div><span className="item-number">{String(index + 1).padStart(2, '0')}</span><div><h2>{image.original_name}</h2><p>{image.result?.worker_id || '尚未分配'} · {image.result?.duration_ms ? `${Math.round(image.result.duration_ms / 1000)} 秒` : '等待结果'}</p></div></div><StatusBadge status={image.status} /></div>
    <div className="source-overview">
      <img src={image.file_url} alt={image.original_name} />
      <div className="recognition-copy"><span className="small-label">原图识别</span><h3>{String(recognition.brand || '')} {String(recognition.model || recognition.category || '待识别')}</h3><p>{String(recognition.description || image.result?.error || '识别信息尚未生成')}</p><div className="recognition-fields"><span>品类 <b>{String(recognition.category || '-')}</b></span><span>品牌 <b>{String(recognition.brand || '-')}</b></span><span>型号 <b>{String(recognition.model || '-')}</b></span></div></div>
    </div>
    <div className="subsection-heading"><div><h3>二手候选商品</h3><p>按多模态相似度排序，共 {results.length} 条</p></div></div>
    <div className="candidate-list">
      {results.map((candidate, candidateIndex) => <CandidateRow key={candidate.item_id || candidateIndex} candidate={candidate} index={candidateIndex} />)}
      {!results.length && <div className="empty-result">当前图片没有可展示的候选商品</div>}
    </div>
    <div className="official-section">
      <div className="subsection-heading"><div><h3>品牌官网价格</h3><p>仅采信品牌或制造商官方网站</p></div><button className="secondary-button" onClick={() => setOfficialOpen(!officialOpen)}><Sparkles size={16} />查询官网价格</button></div>
      {officialOpen && <OfficialSearchForm task={task} image={image} recognition={recognition} onDone={() => { setOfficialOpen(false); refresh() }} />}
      <OfficialRuns task={task} image={image} refresh={refresh} />
    </div>
    <div className="valuation-section">
      <div><span className="small-label">人工最终判断</span><h3>参考评估价格</h3><p>结合二手候选与官网证据，填写该原图商品的参考价格。</p></div>
      <div className="valuation-fields"><label className="price-input"><span>¥</span><input type="number" min="0" step="0.01" value={price} placeholder="输入评估价" onChange={(e) => setPrice(e.target.value)} onBlur={() => valuation.mutate()} /></label><label className="field"><span>评估备注</span><input value={note} placeholder="可选" onChange={(e) => setNote(e.target.value)} onBlur={() => valuation.mutate()} /></label><span className="save-state">{valuation.isPending ? '保存中' : valuation.isSuccess ? '已保存' : ''}</span></div>
    </div>
  </article>
}

function CandidateRow({ candidate, index }: { candidate: Candidate; index: number }) {
  const image = candidate.image_url || candidate.image_urls?.[0]
  return <div className="candidate-row"><span className="rank">#{index + 1}</span><div className="candidate-image">{image ? <img src={image} alt="商品图" /> : <FileImage size={20} />}</div><div className="candidate-main"><div className="candidate-title"><strong>{candidate.title || '无标题商品'}</strong>{candidate.url && <a href={candidate.url} target="_blank" rel="noreferrer" aria-label="打开商品链接"><ExternalLink size={15} /></a>}</div><span>{candidate.condition || '成色未知'} · {candidate.location || '地区未知'}</span><p>{candidate.match_reason || '暂无校验说明'}</p></div><div className="candidate-score"><strong>{candidate.similarity_score == null ? '-' : `${Math.round(candidate.similarity_score * 100)}%`}</strong><StatusBadge status={candidate.match_decision || 'unvalidated'} /></div><div className="candidate-price"><span>挂牌价</span><strong>{candidate.price || '-'}</strong></div></div>
}

function OfficialSearchForm({ task, image, recognition, onDone }: { task: Task; image: TaskImage; recognition: Record<string, unknown>; onDone: () => void }) {
  const search = useMutation({ mutationFn: (body: Record<string, string>) => api.searchOfficialPrice(task.id, image.id, body), onSuccess: onDone })
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); search.mutate(Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>)
  }
  return <form className="official-form" onSubmit={submit}><div className="form-grid"><label className="field"><span>品牌</span><input name="brand" defaultValue={String(recognition.brand || '')} /></label><label className="field"><span>完整型号</span><input name="model" defaultValue={String(recognition.model || '')} /></label><label className="field field-wide"><span>规格信息</span><input name="specification" placeholder="尺寸、容量、配置、年份等" /></label><label className="field"><span>销售地区</span><input name="region" defaultValue="中国大陆" /></label><label className="field field-wide"><span>补充说明</span><textarea name="details" rows={3} placeholder="提供铭牌文字、具体版本或其他有助于官网查询的信息" /></label></div>{search.error && <div className="inline-error">{search.error.message}</div>}<div className="inline-actions"><button type="submit" className="primary-button" disabled={search.isPending}>{search.isPending ? <LoaderCircle className="spin" size={16} /> : <Search size={16} />}{search.isPending ? '正在提交' : '开始官网查询'}</button></div></form>
}

function OfficialRuns({ task, image, refresh }: { task: Task; image: TaskImage; refresh: () => void }) {
  if (!image.official_price_runs.length) return <div className="official-empty">尚未查询官网价格</div>
  return <div className="official-runs">{image.official_price_runs.map((run: OfficialRun) => <div className={`official-run ${run.selected ? 'selected' : ''}`} key={run.id}><div><StatusBadge status={run.status} /><strong>{run.result?.product_name || run.request.model || '官网价格查询'}</strong><span>{formatTime(run.created_at)}</span></div><p>{run.result?.evidence || run.error || (['queued', 'running'].includes(run.status) ? '正在联网查询品牌官网...' : '暂无证据')}</p><div className="official-run-side">{run.result?.price != null && <strong>{run.result.currency} {run.result.price.toLocaleString()}</strong>}{run.result?.source_url && <a href={run.result.source_url} target="_blank" rel="noreferrer">查看官网<ArrowUpRight size={14} /></a>}{run.status === 'found' && !run.selected && <button onClick={() => api.selectOfficialPrice(task.id, image.id, run.id).then(refresh)}>采用此证据</button>}{run.selected && <span className="selected-label"><Check size={13} />已采用</span>}</div></div>)}</div>
}

function LoadingState() { return <div className="loading-page"><LoaderCircle className="spin" size={26} /><p>正在读取任务</p></div> }
function formatTime(value: string) { return new Date(value).toLocaleString('zh-CN', { hour12: false }) }

export default App
