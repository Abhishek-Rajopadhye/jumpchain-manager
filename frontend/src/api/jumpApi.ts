import axios from 'axios'

const api = axios.create({ baseURL: '/api' })

// ── Types ─────────────────────────────────────────────────────────────────────

export interface DiscountDetail { label: string; amount: number; via: string[]; applied: boolean }
export interface PotentialDiscount { label: string; amount: number; requires_any: string[]; more: number }
export interface Funding { pool: string; stipend_remaining: number; stipend_covered: number; main: number }
export interface CostInfo {
  list_price: number
  effective_cost: number
  paid: number | null
  discounts: DiscountDetail[]
  potential_discounts: PotentialDiscount[]
  funding: Funding | null
}

export interface Stipend {
  section_id: string
  section_title: string
  currency: string
  amount: number
  used: number
  remaining: number
  overflow: number
}

export interface OptionState {
  option_id: string
  section_id: string
  subsection?: string
  description?: string
  annotation?: string
  cost_note?: string
  tags?: string[]
  lock_reason?: string
  cost_info?: CostInfo
  title: string
  cost: number
  effective_cost: number
  currency: string
  discount: number
  is_free: boolean
  is_drawback: boolean
  selected: boolean
  affordable: boolean
  req_met: boolean
  incompat_clear: boolean
  available: boolean
}

export interface CurrencyBudget {
  name: string
  starting_budget: number
  available: number
  type: string
}

export interface SectionMeta {
  id: string
  title: string
  type: string
  option_ids: string[]
}

export interface JumpState {
  session_id: string
  character_id: string
  doc_id: string
  status: string
  document_name: string
  currencies: Record<string, CurrencyBudget>
  stipends?: Stipend[]
  option_states: OptionState[]
  sections: SectionMeta[]
}

export interface Violation {
  option_id: string
  option_title: string
  rule: string
  detail: string
}

// ── API calls ─────────────────────────────────────────────────────────────────

export const jumpApi = {
  getState: (sessionId: string) =>
    api.get<JumpState>(`/jump/${sessionId}/state`).then(r => r.data),

  toggle: (sessionId: string, optionId: string, quantity = 1) =>
    api.post(`/jump/${sessionId}/toggle`, { option_id: optionId, quantity }).then(r => r.data),

  setOrigin: (sessionId: string, originOptionId: string) =>
    api.post(`/jump/${sessionId}/set-origin`, { origin_option_id: originOptionId }).then(r => r.data),

  getBudget: (sessionId: string) =>
    api.get<Record<string, CurrencyBudget>>(`/jump/${sessionId}/budget`).then(r => r.data),

  getViolations: (sessionId: string) =>
    api.get<{ violations: Violation[]; count: number }>(`/jump/${sessionId}/violations`).then(r => r.data),

  complete: (sessionId: string) =>
    api.post(`/jump/${sessionId}/complete`).then(r => r.data),
}

// ── Session API ───────────────────────────────────────────────────────────────

export const sessionApi = {
  open: (characterId: string, docId: string, jumpchainJumpId?: string) =>
    api.post('/sessions/', { character_id: characterId, doc_id: docId, jumpchain_jump_id: jumpchainJumpId }).then(r => r.data),

  list: (characterId?: string) =>
    api.get('/sessions/', { params: { character_id: characterId } }).then(r => r.data),
}

// ── Character API ─────────────────────────────────────────────────────────────

export const characterApi = {
  list: () => api.get('/characters/').then(r => r.data),
  get:  (id: string) => api.get(`/characters/${id}`).then(r => r.data),
  getCurrencies: (id: string) => api.get(`/characters/${id}/currencies`).then(r => r.data),
  getItems: (id: string) => api.get(`/characters/${id}/items`).then(r => r.data),
  getHistory: (id: string) => api.get(`/characters/${id}/history`).then(r => r.data),
  create: (userId: string, name: string) =>
    api.post('/characters/', { user_id: userId, name }).then(r => r.data),
}

// ── AI API ────────────────────────────────────────────────────────────────────

export interface AISource {
  option_id: string
  option_title: string
  section_title: string
  retrieval_method: string
}

export interface BuildResponse {
  ai_session_id: string
  response: string
  sources: AISource[]
  llm_plugin: string
}

export const aiApi = {
  build: (query: string, docIds: string[], characterId?: string, characterName?: string, llmPlugin?: string) =>
    api.post<BuildResponse>('/ai/build', {
      query, doc_ids: docIds, character_id: characterId,
      character_name: characterName, llm_plugin: llmPlugin,
    }).then(r => r.data),

  critique: (sessionId: string, query?: string, llmPlugin?: string) =>
    api.post('/ai/critique', { session_id: sessionId, query, llm_plugin: llmPlugin }).then(r => r.data),

  history: (characterId: string) =>
    api.get(`/ai/sessions/${characterId}`).then(r => r.data),
}

export const documentApi = {
  list: () => api.get('/documents/').then(r => r.data),
  getStatus: (id: string) => api.get(`/documents/${id}/status`).then(r => r.data),
  getData: (id: string) => api.get(`/documents/${id}/data`).then(r => r.data),
  upload: (file: File, name: string, docType: string) => {
    const form = new FormData()
    form.append('file', file)
    form.append('name', name)
    form.append('doc_type', docType)
    return api.post('/documents/upload', form).then(r => r.data)
  },
}
