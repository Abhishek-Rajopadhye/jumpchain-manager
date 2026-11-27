import { api } from './client'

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

// ── Rows returned by the list endpoints ───────────────────────────────────────

export interface DocumentRow {
  id: string
  name: string
  description?: string | null
  doc_type: string
  status: 'pending' | 'parsing' | 'parsed' | 'failed' | string
  parser_used?: string | null
  parsed_at: string | null
  error_msg: string | null
  created_at: string
}

export interface UserRow { id: string; display_name: string }

/** The parsed document as the Library preview shows it (GET /documents/{id}/data). */
export interface ParsedOptionView {
  id: string; title: string; subsection?: string; annotation?: string
  is_free: boolean; is_drawback?: boolean; cost: number; currency: string
}
export interface ParsedSectionView {
  id: string; title: string; type: string
  stipend?: number; stipend_currency?: string
  options: ParsedOptionView[]
}
export interface ParsedDocView {
  raw_page_count: number
  parse_warnings?: string[]
  currencies?: { name: string; starting_budget: number }[]
  sections?: ParsedSectionView[]
}

// ── Character overview ────────────────────────────────────────────────────────

export interface WalletRow { name: string; total: number; spent: number; available: number }

export interface CharacterSummary {
  completed_jumps: number
  in_progress_jumps: number
  perks: number
  items: number
  companions: number
  drawbacks: number
  cp_available: number
  currencies: WalletRow[]
}

export interface JumpPick {
  option_id: string
  title: string
  subsection: string
  description: string
  quantity: number
  cost_paid: number
  list_price: number
  discount_applied: number
  currency: string
  is_drawback: boolean
}

export interface JumpPickSection { title: string; type: string; selections: JumpPick[] }

export interface JumpHistoryEntry {
  session_id: string
  doc_id: string
  document_name: string
  document_available: boolean
  status: 'in_progress' | 'completed' | string
  started_at: string | null
  completed_at: string | null
  jumpchain_jump_id: string | null
  budget: Record<string, number>
  spent: Record<string, number>
  gained: Record<string, number>
  selection_count: number
  sections: JumpPickSection[]
}

export interface InventoryItem {
  id: string
  name: string
  description: string | null
  quantity: number
  source_doc_id: string | null
  source_option_id: string | null
  acquired_at: string | null
}

export interface CharacterOverview {
  character: { id: string; user_id: string; name: string; description: string | null; avatar_path: string | null; notes: string | null; created_at: string }
  summary: CharacterSummary
  currencies: WalletRow[]
  items: InventoryItem[]
  jumps: JumpHistoryEntry[]
}

// ── Character API ─────────────────────────────────────────────────────────────

export interface CharacterRow {
  id: string; user_id: string; name: string; description: string | null; notes: string | null
  avatar_path: string | null; created_at: string; summary?: CharacterSummary
}

export const characterApi = {
  list: () => api.get<CharacterRow[]>('/characters/').then(r => r.data),
  get:  (id: string) => api.get(`/characters/${id}`).then(r => r.data),
  getCurrencies: (id: string) => api.get(`/characters/${id}/currencies`).then(r => r.data),
  getItems: (id: string) => api.get(`/characters/${id}/items`).then(r => r.data),
  getHistory: (id: string) => api.get(`/characters/${id}/history`).then(r => r.data),
  create: (userId: string, name: string) =>
    api.post('/characters/', { user_id: userId, name }).then(r => r.data),
  getOverview: (id: string) =>
    api.get<CharacterOverview>(`/characters/${id}/overview`).then(r => r.data),
}

// ── AI API ────────────────────────────────────────────────────────────────────

export interface AISource {
  option_id: string
  option_title: string
  section_title: string
  retrieval_method: string
  reason?: string
  score?: number
  doc_id?: string
}

export interface BuildResponse {
  ai_session_id: string
  response: string
  sources: AISource[]
  llm_plugin: string
  retrieval?: RetrievalInfo
}

export const aiApi = {
  build: (query: string, docIds: string[], characterId?: string, characterName?: string, llmPlugin?: string,
          retrievalMode: RetrievalMode = 'graph') =>
    api.post<BuildResponse>('/ai/build', {
      query, doc_ids: docIds, character_id: characterId,
      character_name: characterName, llm_plugin: llmPlugin, retrieval_mode: retrievalMode,
    }).then(r => r.data),

  critique: (sessionId: string, query?: string, llmPlugin?: string) =>
    api.post('/ai/critique', { session_id: sessionId, query, llm_plugin: llmPlugin }).then(r => r.data),

  history: (characterId: string) =>
    api.get(`/ai/sessions/${characterId}`).then(r => r.data),
}

export const documentApi = {
  list: (status?: string) => api.get<DocumentRow[]>('/documents/', status ? { params: { status } } : undefined).then(r => r.data),
  getStatus: (id: string) => api.get(`/documents/${id}/status`).then(r => r.data),
  getData: (id: string) => api.get<ParsedDocView>(`/documents/${id}/data`).then(r => r.data),
  upload: (file: File, name: string, docType: string) => {
    const form = new FormData()
    form.append('file', file)
    form.append('name', name)
    form.append('doc_type', docType)
    return api.post('/documents/upload', form).then(r => r.data)
  },
}


// ── System status (Settings page) ─────────────────────────────────────────────

export interface ServiceStatus { ok: boolean; detail: string }
export interface OllamaStatus extends ServiceStatus {
  installed: string[]
  models: Record<'chat' | 'embed' | 'vision', { name: string; installed: boolean }>
}
export interface SystemStatus {
  services: { database: ServiceStatus; redis: ServiceStatus; chroma: ServiceStatus }
  ollama: OllamaStatus | null
  config: {
    parser_plugin: string; structurer: string; llm_plugin: string
    ollama_base_url: string; ollama_model: string; ollama_embed_model: string; ollama_vision_model: string
    gemini_model: string; gemini_embed_model: string
    anthropic_key_set: boolean; gemini_key_set: boolean; doc_cache_ttl: number
  }
}

export const systemApi = {
  status: () => api.get<SystemStatus>('/system/status').then(r => r.data),
}

// ── Knowledge graph ───────────────────────────────────────────────────────────

export type EdgeType = 'requires' | 'incompatible_with' | 'restricted_to' | 'free_for' | 'discounted_for' | 'mentions' | 'in_section'

export interface GraphNodeData {
  id: string; kind: 'option' | 'section'; label: string
  section_id: string; section_title: string; section_type: string; subsection: string
  cost: number; currency: string; is_free: boolean; is_drawback: boolean; stipend: number; description: string
}
export interface GraphEdgeData { source: string; target: string; type: EdgeType; origin: 'rule' | 'text'; pct_off: number; label: string }
export interface GraphFindings {
  requirement_cycles: { id: string; title: string }[][]
  isolated: { id: string; title: string }[]
  hubs: { id: string; title: string; degree: number; section: string }[]
  unresolved_rules: string[]
}
export interface GraphData {
  doc_id: string
  nodes: GraphNodeData[]
  edges: GraphEdgeData[]
  stats: { options: number; sections: number; edges: number; edges_by_type: Record<string, number>; isolated_options: number; requirement_cycles: number; max_requirement_depth: number }
  truncated: boolean
  total_nodes: number
  findings: GraphFindings
}
export interface RelationRef { id: string; title: string; section: string }
export interface OptionRelations {
  node: GraphNodeData
  relations: Record<'requires' | 'required_by' | 'incompatible_with' | 'restricted_to' | 'free_for' | 'discounted_for' | 'affects' | 'mentions' | 'mentioned_by', RelationRef[]>
  requirement_chain: { id: string; title: string; depth: number }[]
  facts: string[]
}

export const graphApi = {
  get: (docId: string, maxNodes = 800) => api.get<GraphData>(`/graph/${docId}`, { params: { max_nodes: maxNodes } }).then(r => r.data),
  option: (docId: string, optionId: string) => api.get<OptionRelations>(`/graph/${docId}/options/${encodeURIComponent(optionId)}`).then(r => r.data),
}

// ── Retrieval experiments ─────────────────────────────────────────────────────

export type RetrievalMode = 'keyword' | 'vector' | 'hybrid' | 'graph'
export const RETRIEVAL_MODES: RetrievalMode[] = ['keyword', 'vector', 'hybrid', 'graph']

export interface RetrievalInfo {
  requested_mode: RetrievalMode; mode: RetrievalMode; intent: Record<string, unknown>
  notes: string[]; timings_ms: Record<string, number>; facts: string[]
}
export interface RetrievalSource extends AISource { doc_id: string; reason: string; score: number }
export interface RetrievalComparison {
  query: string; top_k: number
  results: Record<string, RetrievalInfo & { sources: RetrievalSource[] }>
}
export interface EvalModeReport {
  mode: string; questions: number; recall_at_k: number; recall_at_context: number; mrr: number
  avg_ms: number; context_options: number; context_chars: number; fell_back: number; by_kind: Record<string, number>
}
export interface EvalReport { doc_id: string; k: number; questions: number; kinds: Record<string, number>; modes: EvalModeReport[]; notes: string[] }

export const ragApi = {
  compare: (query: string, docIds: string[], modes: RetrievalMode[], llmPlugin?: string, topK = 10) =>
    api.post<RetrievalComparison>('/ai/retrieve', { query, doc_ids: docIds, modes, llm_plugin: llmPlugin, top_k: topK }).then(r => r.data),
  evaluate: (docId: string, modes: RetrievalMode[], llmPlugin?: string, k = 8) =>
    api.post<EvalReport>('/ai/eval', { doc_id: docId, modes, llm_plugin: llmPlugin, k }).then(r => r.data),
}
