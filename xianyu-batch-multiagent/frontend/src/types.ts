export type TaskStatus = 'queued' | 'running' | 'completed' | 'failed' | 'interrupted'

export interface Candidate {
  rank?: number
  item_id?: string
  title?: string
  price?: string
  condition?: string
  location?: string
  url?: string
  image_url?: string
  image_urls?: string[]
  similarity_score?: number | null
  match_decision?: string
  match_reason?: string
  validation_status?: string
}

export interface OfficialResult {
  status: string
  product_name: string
  brand: string
  model: string
  specification: string
  official_domain: string
  price: number | null
  currency: string
  price_type: string
  source_url: string
  source_title: string
  evidence: string
  query: string
}

export interface OfficialRun {
  id: string
  status: string
  selected: boolean
  request: Record<string, string>
  result?: OfficialResult
  error?: string
  created_at: string
}

export interface TaskImage {
  id: string
  original_name: string
  stored_path: string
  file_url: string
  status: string
  valuation_price: number | null
  valuation_note: string
  result?: {
    worker_id?: string
    duration_ms?: number
    recognition?: Record<string, unknown>
    results?: Candidate[]
    candidates?: Candidate[]
    error?: string
  }
  official_price_runs: OfficialRun[]
}

export interface Task {
  id: string
  name: string
  status: TaskStatus
  error?: string
  created_at: string
  updated_at: string
  image_count: number
  finished_count: number
  options: Record<string, number>
  meta: Record<string, unknown>
  images?: TaskImage[]
}

export interface ProgressEvent {
  id: number
  timestamp: string
  phase: string
  level: string
  worker_id?: string
  image?: string
  message: string
  completed?: number
  total?: number
  agent_role?: 'search' | 'validation' | 'official_search' | 'system'
  agent_id?: string
  agent_state?: 'idle' | 'running' | 'completed' | 'failed'
}
