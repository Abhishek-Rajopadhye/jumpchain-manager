/**
 * Render smoke tests: every route mounts under React 19 + MUI 9 + React Router 8 with the
 * API mocked, and the main interactions (dialogs, jump toggle, AI chat) work end to end.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { CssBaseline, ThemeProvider } from '@mui/material'

// One shared fake HTTP client: every `axios.create()` in the app returns it.
const http = vi.hoisted(() => ({
  get: vi.fn(), post: vi.fn(), delete: vi.fn(), patch: vi.fn(), put: vi.fn(),
}))
vi.mock('axios', () => ({ default: { create: () => http } }))

import App from '../App'
import { theme } from '../theme'

// ── Fixtures ──────────────────────────────────────────────────────────────────
const DOCS = [
  { id: 'd1', name: 'Test Jump', doc_type: 'jumpchain', status: 'parsed', parser_used: 'pymupdf',
    parsed_at: '2026-10-01T10:00:00', error_msg: null, created_at: '2026-10-01T09:00:00' },
  { id: 'd2', name: 'Broken Doc', doc_type: 'cyoa', status: 'failed', parser_used: null,
    parsed_at: null, error_msg: 'could not open pdf', created_at: '2026-10-02T09:00:00' },
  { id: 'd3', name: 'Pictures Only', doc_type: 'cyoa', status: 'failed', parser_used: null,
    parsed_at: null, error_msg: 'This document contains only images and no text, so there is nothing to read directly.',
    created_at: '2026-10-03T09:00:00' },
]
const SUMMARY = { completed_jumps: 1, in_progress_jumps: 1, perks: 2, items: 1, companions: 0, drawbacks: 0, cp_available: 750,
  currencies: [{ name: 'CP', total: 1000, spent: 250, available: 750 }] }
const CHARS = [{ id: 'c1', user_id: 'u1', name: 'Hero', description: 'A brave soul', notes: null,
  avatar_path: null, created_at: '2026-10-01T09:00:00', summary: SUMMARY }]
const pick = (o: Record<string, unknown>) => ({ subsection: '', description: '', quantity: 1, cost_paid: 100, list_price: 100,
  discount_applied: 0, currency: 'CP', is_drawback: false, ...o })
const OVERVIEW = {
  character: { id: 'c1', user_id: 'u1', name: 'Hero', description: 'A brave soul', notes: 'Keeps a diary.', avatar_path: null,
    created_at: '2026-10-01T09:00:00' },
  summary: SUMMARY, currencies: SUMMARY.currencies,
  items: [{ id: 'i1', name: 'Magic Sword', description: 'Sharp.', quantity: 1, source_doc_id: 'd1', source_option_id: 'sword', acquired_at: '2026-10-05T10:00:00' }],
  jumps: [
    { session_id: 's1', doc_id: 'd1', document_name: 'Test Jump', document_available: true, status: 'completed',
      started_at: '2026-10-01T10:00:00', completed_at: '2026-10-05T10:00:00', jumpchain_jump_id: null,
      budget: { CP: 1000 }, spent: { CP: 250 }, gained: { CP: 300 }, selection_count: 3,
      sections: [
        { title: 'Perks', type: 'perks', selections: [
          pick({ option_id: 'qs', title: 'Quick Study', subsection: '100 CP Perks', description: 'You learn fast.' }),
          pick({ option_id: 'iw', title: 'Iron Will', cost_paid: 150, list_price: 150, description: 'Hard to break.' })] },
        { title: 'Items', type: 'items', selections: [pick({ option_id: 'sword', title: 'Magic Sword', description: 'Sharp.' })] },
        { title: 'Drawbacks', type: 'drawbacks', selections: [pick({ option_id: 'nem', title: 'Nemesis', cost_paid: 0, list_price: 300, is_drawback: true })] },
      ] },
    { session_id: 's9', doc_id: 'd9', document_name: 'Second Jump', document_available: true, status: 'in_progress',
      started_at: '2026-10-10T10:00:00', completed_at: null, jumpchain_jump_id: null,
      budget: { CP: 1000 }, spent: { CP: 100 }, gained: {}, selection_count: 1,
      sections: [{ title: 'Perks', type: 'perks', selections: [pick({ option_id: 'dr', title: 'Drifter', description: 'Wanders.' })] }] },
  ],
}

const opt = (o: Record<string, unknown>) => ({
  section_id: 's1', cost: 100, effective_cost: 100, currency: 'CP', discount: 0,
  is_free: false, is_drawback: false, selected: false, affordable: true,
  req_met: true, incompat_clear: true, available: true, ...o,
})
const LONG_TEXT = "A very long description. A very long description. A very long description. A very long description. A very long description. A very long description. A very long description. A very long description. A very long description. A very long description. A very long description. A very long description. A very long description. A very long description."
const noInfo = { discounts: [], potential_discounts: [], funding: null, paid: null }
const JUMP_STATE = {
  session_id: 's1', character_id: 'c1', doc_id: 'd1', status: 'in_progress',
  document_name: 'Test Jump',
  currencies: { CP: { name: 'CP', starting_budget: 1000, available: 900, type: 'standard' } },
  stipends: [{ section_id: 's3', section_title: 'Items', currency: 'CP', amount: 400, used: 250, remaining: 150, overflow: 0 }],
  sections: [
    { id: 's1', title: 'Perks', type: 'perks', option_ids: ['basic', 'adv', 'perk_sq'] },
    { id: 's2', title: 'Drawbacks', type: 'drawbacks', option_ids: ['nem'] },
    { id: 's3', title: 'Items', type: 'items', option_ids: ['sword'] },
  ],
  option_states: [
    opt({ option_id: 'basic', title: 'Basic Training', subsection: '100 CP Perks', description: 'The foundation of every build.',
          cost_info: { list_price: 100, effective_cost: 100, ...noInfo } }),
    opt({ option_id: 'adv', title: 'Advanced Technique', cost: 200, effective_cost: 200, req_met: false, available: false,
          description: 'Builds on the basics.', lock_reason: 'Requires Basic Training',
          cost_info: { list_price: 200, effective_cost: 200, ...noInfo } }),
    opt({ option_id: 'perk_sq', title: 'Squaddie Perk', cost: 200, effective_cost: 100, discount: 100, description: 'Cheaper for officers.',
          cost_info: { list_price: 200, effective_cost: 100, paid: null,
            discounts: [{ label: '50% off', amount: 100, via: ['Officer'], applied: true }],
            potential_discounts: [{ label: 'Free', amount: 200, requires_any: ['Squaddie'], more: 0 }], funding: null } }),
    opt({ option_id: 'nem', section_id: 's2', title: 'Nemesis', cost: 300, effective_cost: 300, is_drawback: true,
          description: 'An enemy hunts you.', cost_info: { list_price: 300, effective_cost: 300, ...noInfo } }),
    opt({ option_id: 'sword', section_id: 's3', title: 'Magic Sword', subsection: 'CP Vampire Items', cost: 300, effective_cost: 300,
          description: LONG_TEXT,
          cost_info: { list_price: 300, effective_cost: 300, discounts: [], potential_discounts: [], paid: null,
            funding: { pool: 'Items', stipend_remaining: 150, stipend_covered: 150, main: 150 } } }),
  ],
}

const STATUS = {
  services: { database: { ok: true, detail: 'ok' }, redis: { ok: true, detail: 'ok' }, chroma: { ok: false, detail: 'http 410' } },
  ollama: { ok: false, detail: 'missing: nomic-embed-text', installed: ['llama3:latest'], models: {
    chat: { name: 'llama3', installed: true }, embed: { name: 'nomic-embed-text', installed: false }, vision: { name: 'llama3.2-vision', installed: true } } },
  config: { parser_plugin: 'pymupdf', structurer: 'auto', llm_plugin: 'ollama', ollama_base_url: 'http://host.docker.internal:11434',
    ollama_model: 'llama3', ollama_embed_model: 'nomic-embed-text', ollama_vision_model: 'llama3.2-vision',
    gemini_model: 'gemini-3.8-flash', gemini_embed_model: 'gemini-embedding-001', anthropic_key_set: false, gemini_key_set: true, doc_cache_ttl: 3600 },
}

function mockApi() {
  http.put.mockResolvedValue({ data: {} })
  http.get.mockImplementation((url: string) => {
    if (url === '/documents/' || url.startsWith('/documents/?')) return Promise.resolve({ data: DOCS })
    if (url === '/documents/d1/data')
      return Promise.resolve({ data: { raw_page_count: 12, parse_warnings: [],
        currencies: [{ name: 'CP', starting_budget: 1000 }],
        sections: [
          { id: 'sec1', title: 'Perks', type: 'perks', options: [
            { id: 'o1', title: 'Basic Training', subsection: 'Free', is_free: true, cost: 0, currency: 'CP', annotation: '' },
            { id: 'o2', title: 'Quick Study', subsection: '100 CP Perks', is_free: false, cost: 100, currency: 'CP', annotation: 'Free Squaddie' },
          ] },
          { id: 'sec_items', title: 'Items', type: 'items', stipend: 400, stipend_currency: '', options: [
            { id: 'o3', title: 'Camera', subsection: '', is_free: false, cost: 100, currency: 'CP', annotation: '' },
          ] },
          { id: 'sec0', title: 'Introduction', type: 'notes', options: [] },
        ] } })
    if (url === '/characters/') return Promise.resolve({ data: CHARS })
    if (url === '/users/') return Promise.resolve({ data: [{ id: 'u1', display_name: 'Jumper' }] })
    if (url.startsWith('/graph/')) return Promise.resolve({ data: { doc_id: 'd1', nodes: [], edges: [], truncated: false, total_nodes: 0,
      stats: { options: 0, sections: 0, edges: 0, edges_by_type: {}, isolated_options: 0, requirement_cycles: 0, max_requirement_depth: 0 },
      findings: { requirement_cycles: [], isolated: [], hubs: [], unresolved_rules: [] } } })
    if (url === '/system/status') return Promise.resolve({ data: STATUS })
    if (url === '/characters/c1/overview') return Promise.resolve({ data: OVERVIEW })
    if (url === '/characters/nope/overview') return Promise.reject({ response: { status: 404 } })
    if (url === '/characters/c1/currencies')
      return Promise.resolve({ data: [{ name: 'CP', total: 1000, spent: 250, available: 750 }] })
    if (url === '/characters/c1/items')
      return Promise.resolve({ data: [{ id: 'i1', name: 'Magic Sword', quantity: 1 }] })
    if (url === '/characters/c1/history')
      return Promise.resolve({ data: { completed_jumps: 2, currencies: [], items: [] } })
    if (/^\/jump\/\w+\/state$/.test(url)) return Promise.resolve({ data: JUMP_STATE })
    return Promise.resolve({ data: [] })
  })
  http.post.mockImplementation((url: string) => {
    if (url === '/jump/s1/toggle') return Promise.resolve({ data: { action: 'added' } })
    if (url === '/ai/build')
      return Promise.resolve({ data: {
        ai_session_id: 'a1', llm_plugin: 'ollama',
        response: 'Take Basic Training first.',
        sources: [{ option_id: 'basic', option_title: 'Basic Training',
                    section_title: 'Perks', retrieval_method: 'keyword' }] } })
    if (url === '/sessions/') return Promise.resolve({ data: { id: 's1' } })
    return Promise.resolve({ data: {} })
  })
}

function renderAt(path: string) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        <MemoryRouter initialEntries={[path]}><App /></MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  )
}

beforeEach(() => { vi.clearAllMocks(); mockApi() })
afterEach(() => cleanup())

// ── Tests ─────────────────────────────────────────────────────────────────────
describe('routes mount without runtime errors', () => {
  it('Dashboard', async () => {
    renderAt('/')
    expect(await screen.findByText('Welcome back, Jumper')).toBeTruthy()
    expect(await screen.findByText('Recent Documents')).toBeTruthy()
    expect(screen.getByText('Quick Actions')).toBeTruthy()
  })

  it('Library lists documents with status chips', async () => {
    renderAt('/library')
    expect(await screen.findByText('Test Jump')).toBeTruthy()
    expect(screen.getByText('Broken Doc')).toBeTruthy()
    expect(screen.getByText('could not open pdf')).toBeTruthy()
  })

  it('Characters lists characters', async () => {
    renderAt('/characters')
    expect(await screen.findByText('Hero')).toBeTruthy()
  })

  it('AI Assistant', async () => {
    renderAt('/ai')
    expect(await screen.findByText('What jump are you building for?')).toBeTruthy()
  })

  it('Settings', async () => {
    renderAt('/settings')
    expect(await screen.findByText('PDF Parser')).toBeTruthy()
    expect(screen.getByText('Infrastructure')).toBeTruthy()
  })

  it('Jump builder renders sections, options and budget', async () => {
    renderAt('/jump/s1')
    expect(await screen.findByText('Basic Training')).toBeTruthy()
    expect(screen.getByText('Advanced Technique')).toBeTruthy()
    expect(screen.getByText('Nemesis')).toBeTruthy()
    expect(screen.getByText('900')).toBeTruthy()            // budget bar
  })
})

describe('interactions', () => {
  it('sidebar navigation switches pages', async () => {
    renderAt('/')
    await screen.findByText('Welcome back, Jumper')
    fireEvent.click(screen.getByText('Library'))
    expect(await screen.findByText('Test Jump')).toBeTruthy()
  })

  it('Library: opens the upload dialog', async () => {
    renderAt('/library')
    await screen.findByText('Test Jump')
    fireEvent.click(screen.getAllByText('Upload PDF')[0])
    expect(await screen.findByText('Upload Document')).toBeTruthy()
  })

  it('Library: opens the document detail dialog with parsed data', async () => {
    renderAt('/library')
    fireEvent.click(await screen.findByText('Test Jump'))
    expect(await screen.findByText('12 pages')).toBeTruthy()
  })

  it('Jump builder: clicking an option calls the toggle endpoint', async () => {
    renderAt('/jump/s1')
    fireEvent.click(await screen.findByText('Basic Training'))
    await waitFor(() =>
      expect(http.post).toHaveBeenCalledWith('/jump/s1/toggle', { option_id: 'basic', quantity: 1 }))
  })

  it('Jump builder: locked option (unmet requirement) does not call the API', async () => {
    renderAt('/jump/s1')
    fireEvent.click(await screen.findByText('Advanced Technique'))
    await new Promise(r => setTimeout(r, 50))
    expect(http.post).not.toHaveBeenCalledWith('/jump/s1/toggle', expect.anything())
  })

  it('AI Assistant: sends a question and shows answer with source chips', async () => {
    renderAt('/ai')
    await screen.findByText('What jump are you building for?')
    // wait for the parsed-document picker to populate, then ask a question
    await waitFor(() => expect(http.get).toHaveBeenCalledWith('/documents/?status=parsed'))
    const box = screen.getByPlaceholderText(/Ask about builds/)
    fireEvent.change(box, { target: { value: 'best opening perk?' } })
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(await screen.findByText('Take Basic Training first.')).toBeTruthy()
    const chip = await screen.findByText('Basic Training')
    expect(within(chip.closest('.MuiChip-root') as HTMLElement)).toBeTruthy()
  })

  it('Jump builder: groups options under their sub-heading', async () => {
    renderAt('/jump/s1')
    await screen.findByText('Basic Training')
    expect(screen.getByText('100 CP Perks')).toBeTruthy()
  })

  it('Library: the detail dialog lists the parsed options with prices and annotations', async () => {
    renderAt('/library')
    fireEvent.click(await screen.findByText('Test Jump'))
    await screen.findByText('12 pages')
    fireEvent.click(screen.getByText('Perks'))                       // expand the section
    expect(await screen.findByText('Quick Study')).toBeTruthy()
    expect(screen.getByText('100 CP Perks')).toBeTruthy()
    expect(screen.getByText(/100 CP · Free Squaddie/)).toBeTruthy()
    expect(screen.getAllByText('Free').length).toBe(2)                  // the sub-heading and Basic Training's price
  })

  it('Library: upload sends the chosen structurer to the API', async () => {
    renderAt('/library')
    await screen.findByText('Test Jump')
    fireEvent.click(screen.getAllByText('Upload PDF')[0])
    const dialog = await screen.findByRole('dialog')
    const file = new File(['%PDF-1.4'], 'jump.pdf', { type: 'application/pdf' })
    fireEvent.change(dialog.querySelector('input[type=file]') as HTMLInputElement, { target: { files: [file] } })
    expect(within(dialog).getByText(/Never calls an AI model/)).toBeTruthy()              // default = auto, with its help text
    fireEvent.mouseDown(within(dialog).getByText('Auto (recommended)'))
    fireEvent.click(await screen.findByText('AI model (LLM)'))
    expect(await within(dialog).findByText(/uses the AI provider/)).toBeTruthy()
    fireEvent.click(within(dialog).getByText('Upload & Parse'))
    await waitFor(() => expect(http.post).toHaveBeenCalledWith('/documents/upload', expect.any(FormData)))
    const form = http.post.mock.calls.find(c => c[0] === '/documents/upload')![1] as FormData
    expect(form.get('structurer')).toBe('llm')
    expect(form.get('parser')).toBe('pymupdf')
  })

  it('Library: re-parse lets you pick parser and structurer', async () => {
    renderAt('/library')
    await screen.findByText('Test Jump')
    fireEvent.click(screen.getAllByLabelText('Re-parse')[0])
    const dialog = await screen.findByRole('dialog')
    fireEvent.mouseDown(within(dialog).getByText('Auto (recommended)'))
    fireEvent.click(await screen.findByText('Layout / formatting'))
    fireEvent.click(within(dialog).getByRole('button', { name: 'Re-parse' }))
    await waitFor(() => expect(http.post).toHaveBeenCalledWith('/documents/d1/reparse', expect.any(FormData)))
    const form = http.post.mock.calls.find(c => String(c[0]).endsWith('/reparse'))![1] as FormData
    expect(form.get('structurer')).toBe('layout')
  })

  it('Jump builder: every option shows its description without any interaction', async () => {
    renderAt('/jump/s1')
    expect(await screen.findByText('The foundation of every build.')).toBeTruthy()
    expect(screen.getByText('Builds on the basics.')).toBeTruthy()
    expect(screen.getByText('An enemy hunts you.')).toBeTruthy()
  })

  it('Jump builder: says why an option is locked', async () => {
    renderAt('/jump/s1')
    await screen.findByText('Advanced Technique')
    expect(screen.getByText('Requires Basic Training')).toBeTruthy()
  })

  it('Jump builder: long descriptions can be expanded without selecting the option', async () => {
    renderAt('/jump/s1')
    await screen.findByText('Magic Sword')
    fireEvent.click(screen.getByText('Show more'))
    expect(screen.getByText('Show less')).toBeTruthy()
    expect(http.post).not.toHaveBeenCalledWith('/jump/s1/toggle', expect.anything())     // the click didn't toggle the option
    fireEvent.click(screen.getByText('Show less'))
    fireEvent.click(screen.getByText('Expand all descriptions'))
    expect(screen.queryByText('Show more')).toBeNull()
    expect(screen.getByText('Collapse long descriptions')).toBeTruthy()
  })

  it('Jump builder: the filter also searches descriptions', async () => {
    renderAt('/jump/s1')
    await screen.findByText('Basic Training')
    fireEvent.change(screen.getByPlaceholderText(/Filter by name or description/), { target: { value: 'foundation' } })
    expect(screen.getByText('Basic Training')).toBeTruthy()
    expect(screen.queryByText('Advanced Technique')).toBeNull()
  })

  it('Jump builder: a discounted option shows the discount, and hovering explains it', async () => {
    renderAt('/jump/s1')
    await screen.findByText('Squaddie Perk')
    const row = screen.getByText('Squaddie Perk').closest('[role=checkbox]') as HTMLElement
    expect(within(row).getByText(/50% off · Officer/)).toBeTruthy()                       // chip on the row
    expect(within(row).getByText('200')).toBeTruthy()                                     // list price struck through
    fireEvent.mouseOver(within(row).getByText('100 CP'))
    expect(await screen.findByText('List price')).toBeTruthy()
    expect(screen.getByText('50% off: Officer selected')).toBeTruthy()
    expect(screen.getByText('−100 CP')).toBeTruthy()
    expect(screen.getByText('Squaddie: Free')).toBeTruthy()                               // a discount you could unlock
  })

  it('Jump builder: hovering a stipend item shows how it would be paid', async () => {
    renderAt('/jump/s1')
    await screen.findByText('Magic Sword')
    const row = screen.getByText('Magic Sword').closest('[role=checkbox]') as HTMLElement
    fireEvent.mouseOver(within(row).getByText('300 CP'))
    expect(await screen.findByText('From the Items stipend')).toBeTruthy()
    expect(screen.getByText('From the main budget')).toBeTruthy()
    expect(screen.getByText(/150 CP of the stipend left before this/)).toBeTruthy()
  })

  it('Jump builder: shows the stipend in the budget bar and on its section', async () => {
    renderAt('/jump/s1')
    await screen.findByText('Magic Sword')
    expect(screen.getByText('Items stipend')).toBeTruthy()                                // budget bar
    expect(screen.getByText('Stipend: 150/400 CP left')).toBeTruthy()                     // section header
  })

  it('Jump builder: a drawback explains that it gives points', async () => {
    renderAt('/jump/s1')
    await screen.findByText('Nemesis')
    const row = screen.getByText('Nemesis').closest('[role=checkbox]') as HTMLElement
    fireEvent.mouseOver(within(row).getByText('+300 CP'))
    expect(await screen.findByText('Taking this gives you')).toBeTruthy()
  })

  it('Library: shows a section stipend and lets you change it', async () => {
    renderAt('/library')
    fireEvent.click(await screen.findByText('Test Jump'))
    expect(await screen.findByText('stipend 400 CP')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('Edit stipend for Items'))
    const dialog = await screen.findByRole('dialog', { name: /Stipend for/ })
    fireEvent.change(within(dialog).getByLabelText('Amount'), { target: { value: '250' } })
    fireEvent.click(within(dialog).getByText('Save stipend'))
    await waitFor(() =>
      expect(http.put).toHaveBeenCalledWith('/documents/d1/sections/sec_items/stipend', { amount: 250, currency: 'CP' }))
    expect(await screen.findByText('stipend 250 CP')).toBeTruthy()
  })
})


describe('image documents and AI vision', () => {
  const png = (name: string) => new File(['x'], name, { type: 'image/png' })

  async function openUpload() {
    renderAt('/library')
    await screen.findByText('Test Jump')
    fireEvent.click(screen.getAllByText('Upload PDF')[0])
    const dialog = await screen.findByRole('dialog')
    return { dialog, input: dialog.querySelector('input[type=file]') as HTMLInputElement }
  }

  it('Library: choosing images selects AI vision, lists them in order and sends them as files', async () => {
    const { dialog, input } = await openUpload()
    expect(input.getAttribute('accept')).toBe('.pdf,image/*')
    expect(input.multiple).toBe(true)
    fireEvent.change(input, { target: { files: [png('page1.png'), png('page2.png')] } })
    expect(await within(dialog).findByText(/2 images, merged in this order/)).toBeTruthy()
    expect(within(dialog).getByText('page1.png')).toBeTruthy()
    expect(within(dialog).getByText(/so “AI vision” was selected/)).toBeTruthy()
    expect(within(dialog).getByText('AI vision (images)')).toBeTruthy()
    fireEvent.click(within(dialog).getByText('Upload & Parse'))
    await waitFor(() => expect(http.post).toHaveBeenCalledWith('/documents/upload', expect.any(FormData)))
    const form = http.post.mock.calls.find(c => c[0] === '/documents/upload')![1] as FormData
    expect(form.getAll('files').map(f => (f as File).name)).toEqual(['page1.png', 'page2.png'])
    expect(form.get('file')).toBeNull()
    expect(form.get('structurer')).toBe('vision')
    expect(form.get('name')).toBe('page1')
  })

  it('Library: a PDF is sent as file, keeps auto, and shows no provider choice', async () => {
    const { dialog, input } = await openUpload()
    fireEvent.change(input, { target: { files: [new File(['%PDF-1.4'], 'jump.pdf', { type: 'application/pdf' })] } })
    expect(await within(dialog).findByText('jump.pdf')).toBeTruthy()
    expect(within(dialog).queryByText(/so “AI vision” was selected/)).toBeNull()
    expect(within(dialog).queryByText('AI provider')).toBeNull()
    fireEvent.click(within(dialog).getByText('Upload & Parse'))
    await waitFor(() => expect(http.post).toHaveBeenCalledWith('/documents/upload', expect.any(FormData)))
    const form = http.post.mock.calls.find(c => c[0] === '/documents/upload')![1] as FormData
    expect((form.get('file') as File).name).toBe('jump.pdf')
    expect(form.getAll('files')).toEqual([])
    expect(form.get('structurer')).toBe('auto')
    expect(form.get('llm')).toBeNull()
  })

  it('Library: picking a PDF after images undoes the automatic AI vision choice', async () => {
    const { dialog, input } = await openUpload()
    fireEvent.change(input, { target: { files: [png('a.png')] } })
    await within(dialog).findByText(/so “AI vision” was selected/)
    fireEvent.change(input, { target: { files: [new File(['%PDF'], 'b.pdf', { type: 'application/pdf' })] } })
    await waitFor(() => expect(within(dialog).queryByText(/so “AI vision” was selected/)).toBeNull())
    expect(within(dialog).getByText('Auto (recommended)')).toBeTruthy()
  })

  it('Library: the provider choice appears for AI structuring and is sent as llm', async () => {
    const { dialog, input } = await openUpload()
    fireEvent.change(input, { target: { files: [png('a.png')] } })
    await within(dialog).findByText('AI provider')
    fireEvent.mouseDown(within(dialog).getByText('Default (server setting)'))
    fireEvent.click(await screen.findByText('Gemini'))
    fireEvent.click(within(dialog).getByText('Upload & Parse'))
    await waitFor(() => expect(http.post).toHaveBeenCalledWith('/documents/upload', expect.any(FormData)))
    const form = http.post.mock.calls.find(c => c[0] === '/documents/upload')![1] as FormData
    expect(form.get('llm')).toBe('gemini')
  })

  it('Library: re-parse can use AI vision with a chosen provider', async () => {
    renderAt('/library')
    await screen.findByText('Test Jump')
    fireEvent.click(screen.getAllByLabelText('Re-parse')[0])
    const dialog = await screen.findByRole('dialog')
    expect(within(dialog).queryByText('AI provider')).toBeNull()
    fireEvent.mouseDown(within(dialog).getByText('Auto (recommended)'))
    fireEvent.click(await screen.findByText('AI vision (images)'))
    fireEvent.mouseDown(await within(dialog).findByText('Default (server setting)'))
    fireEvent.click(await screen.findByText('Claude'))
    fireEvent.click(within(dialog).getByRole('button', { name: 'Re-parse' }))
    await waitFor(() => expect(http.post).toHaveBeenCalledWith('/documents/d1/reparse', expect.any(FormData)))
    const form = http.post.mock.calls.find(c => String(c[0]).endsWith('/reparse'))![1] as FormData
    expect([form.get('structurer'), form.get('llm')]).toEqual(['vision', 'claude'])
  })

  it('Library: only a failed image-only document offers "Parse with AI vision", and it re-parses with vision', async () => {
    renderAt('/library')
    await screen.findByText('Pictures Only')
    const buttons = screen.getAllByText('Parse with AI vision')
    expect(buttons).toHaveLength(1)                                    // not on Broken Doc (a different failure) or Test Jump
    fireEvent.click(buttons[0])
    await waitFor(() => expect(http.post).toHaveBeenCalledWith('/documents/d3/reparse', expect.any(FormData)))
    const form = http.post.mock.calls.find(c => String(c[0]).endsWith('/reparse'))![1] as FormData
    expect(form.get('structurer')).toBe('vision')
    expect(form.get('parser')).toBe('pymupdf')
    expect(form.get('llm')).toBeNull()
    expect(screen.queryByRole('dialog')).toBeNull()                    // the click did not also open the detail dialog
  })

  it('Jump builder: sections keep the document order', async () => {
    renderAt('/jump/s1')
    await screen.findByText('Basic Training')
    const order = ['Perks', 'Drawbacks', 'Items'].map(t => screen.getByText(t, { selector: 'h6, .MuiTypography-subtitle1' }))
    const pos = (el: Element) => Array.from(document.querySelectorAll('*')).indexOf(el)
    expect(pos(order[0])).toBeLessThan(pos(order[1]))
    expect(pos(order[1])).toBeLessThan(pos(order[2]))                  // the old type sort put Items before Drawbacks
  })
})


describe('characters: card chips, overview page, history', () => {
  const openPage = async () => {
    renderAt('/characters/c1')
    await screen.findByText('Jumps completed')
  }

  it('Characters: the card chips show the real jump, CP and item counts', async () => {
    renderAt('/characters')
    await screen.findByText('Hero')
    expect(screen.getByText('1 jump')).toBeTruthy()
    expect(screen.getByText('750 CP')).toBeTruthy()
    expect(screen.getByText('1 item')).toBeTruthy()
  })

  it('Characters: "View Character" opens the character page', async () => {
    renderAt('/characters')
    fireEvent.click(await screen.findByText('View Character'))
    expect(await screen.findByText('Jumps completed')).toBeTruthy()
    expect(screen.getByText('Keeps a diary.')).toBeTruthy()
    expect(screen.getByText('Currency wallets')).toBeTruthy()
    expect(screen.getByText('Start a new jump')).toBeTruthy()
  })

  it('Character page: stat tiles, wallet and latest jump on the overview tab', async () => {
    await openPage()
    for (const label of ['CP available', 'Items', 'Companions', 'Drawbacks']) expect(screen.getByText(label)).toBeTruthy()
    expect(screen.getAllByText('Perks')).toHaveLength(2)                // the stat tile and the tab
    expect(screen.getByText('750')).toBeTruthy()
    expect(screen.getByText('750 left')).toBeTruthy()
    expect(screen.getByText('Latest jump')).toBeTruthy()
    expect(screen.getByText('Second Jump')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Continue' })).toBeTruthy()
  })

  it('Character page: the history lists every jump and expands to the picks with descriptions', async () => {
    await openPage()
    fireEvent.click(screen.getByRole('tab', { name: /Jump history \(2\)/ }))
    expect(await screen.findByText('1. Test Jump')).toBeTruthy()
    expect(screen.getByText('2. Second Jump')).toBeTruthy()
    expect(screen.getByText('Completed')).toBeTruthy()
    expect(screen.getByText('In progress')).toBeTruthy()
    expect(screen.getByText(/spent 250 CP · gained 300 CP · 3 picks/)).toBeTruthy()
    fireEvent.click(screen.getByText('1. Test Jump'))
    expect(await screen.findByText('You learn fast.')).toBeTruthy()
    expect(screen.getByText('Perks (2)')).toBeTruthy()
    expect(screen.getByText('Drawbacks (1)')).toBeTruthy()
    expect(screen.getByText('+300 CP')).toBeTruthy()                    // a drawback shows its payout
    expect(screen.getByText('100 CP Perks')).toBeTruthy()
  })

  it('Character page: an in-progress jump can be continued from the history', async () => {
    await openPage()
    fireEvent.click(screen.getByRole('tab', { name: /Jump history/ }))
    fireEvent.click(await screen.findByText('2. Second Jump'))
    fireEvent.click(await screen.findByRole('button', { name: 'Continue this jump' }))
    await waitFor(() => expect(http.get).toHaveBeenCalledWith('/jump/s9/state'))
  })

  it('Character page: the perks tab collects perks across jumps, labelled and filterable', async () => {
    await openPage()
    fireEvent.click(screen.getByRole('tab', { name: 'Perks' }))
    expect(await screen.findByText('Quick Study')).toBeTruthy()
    expect(screen.getByText('Iron Will')).toBeTruthy()
    expect(screen.getByText('Drifter')).toBeTruthy()
    expect(screen.getByText('Second Jump (in progress)')).toBeTruthy()
    expect(screen.queryByText('Nemesis')).toBeNull()                       // drawbacks are not perks
    fireEvent.change(screen.getByPlaceholderText(/Filter perks/), { target: { value: 'wanders' } })   // matches a description
    expect(screen.getByText('Drifter')).toBeTruthy()
    expect(screen.queryByText('Quick Study')).toBeNull()
    fireEvent.change(screen.getByPlaceholderText(/Filter perks/), { target: { value: 'zzz' } })
    expect(screen.getByText('No perks match.')).toBeTruthy()
  })

  it('Character page: the inventory tab lists items', async () => {
    await openPage()
    fireEvent.click(screen.getByRole('tab', { name: /Inventory \(1\)/ }))
    expect(await screen.findByText('Magic Sword')).toBeTruthy()
    expect(screen.getByText('Sharp.')).toBeTruthy()
  })

  it('Character page: start a new jump posts the chosen document and opens the builder', async () => {
    await openPage()
    await waitFor(() => expect(http.get).toHaveBeenCalledWith('/documents/?status=parsed'))
    fireEvent.mouseDown(screen.getByText('Select a document…'))
    fireEvent.click(await screen.findByRole('option', { name: 'Test Jump' }))
    fireEvent.click(screen.getByRole('button', { name: 'Start Jump' }))
    await waitFor(() => expect(http.post).toHaveBeenCalledWith('/sessions/', { character_id: 'c1', doc_id: 'd1' }))
    await waitFor(() => expect(http.get).toHaveBeenCalledWith('/jump/s1/state'))
  })

  it('Character page: an unknown character shows a clear error', async () => {
    renderAt('/characters/nope')
    expect(await screen.findByText('Character not found.')).toBeTruthy()
  })

  it('Dashboard: the Jumps stat and the chain timeline come from real data', async () => {
    renderAt('/')
    expect(await screen.findByText('Hero: 1 of 2 jumps completed')).toBeTruthy()
    expect(screen.getByText('Second Jump')).toBeTruthy()
    expect(screen.queryByText('Fate/Stay Night')).toBeNull()               // the old placeholder chain is gone
    const tile = screen.getByText('Jumps').closest('.MuiCard-root') as HTMLElement
    expect(within(tile).getByText('1')).toBeTruthy()
  })
})


describe('settings status and keyboard access', () => {
  it('Settings: shows real service health, key presence and the Ollama model to pull', async () => {
    renderAt('/settings')
    expect(await screen.findByText('Infrastructure')).toBeTruthy()
    expect(await screen.findByText('Not pulled')).toBeTruthy()
    expect(screen.getByText('Run: ollama pull nomic-embed-text')).toBeTruthy()
    expect(screen.getByText(/falls back to keyword search/)).toBeTruthy()
    expect(screen.getByText('API key set')).toBeTruthy()             // Gemini
    expect(screen.getByText('No API key')).toBeTruthy()              // Claude
    expect(screen.getByText('Unreachable')).toBeTruthy()             // ChromaDB, per the mocked probe
    expect(screen.getByText('gemini-3.8-flash', { exact: false })).toBeTruthy()
    expect(screen.queryByRole('button', { name: /save/i })).toBeNull()   // read-only: nothing pretends to save
  })

  it('Settings: an API failure is reported, not hidden behind "Connected" chips', async () => {
    http.get.mockImplementation((url: string) => url === '/system/status' ? Promise.reject({ response: { data: { detail: 'API is down' } } }) : Promise.resolve({ data: [] }))
    renderAt('/settings')
    expect(await screen.findByText('API is down')).toBeTruthy()
    expect(screen.queryByText('Connected')).toBeNull()
  })

  it('Library: a document card opens from the keyboard', async () => {
    renderAt('/library')
    const card = (await screen.findByText('Test Jump')).closest('.MuiCard-root') as HTMLElement
    expect(card.getAttribute('tabindex')).toBe('0')
    fireEvent.keyDown(card, { key: 'Enter' })
    expect(await screen.findByText('12 pages')).toBeTruthy()
  })

  it('Library: pressing Enter on a button inside a card does not also open the card', async () => {
    renderAt('/library')
    await screen.findByText('Test Jump')
    fireEvent.keyDown(screen.getAllByLabelText('Re-parse')[0], { key: 'Enter' })
    expect(screen.queryByText('12 pages')).toBeNull()
  })

  it('Characters: a card opens the character page from the keyboard', async () => {
    renderAt('/characters')
    const card = (await screen.findByText('Hero')).closest('.MuiCard-root') as HTMLElement
    fireEvent.keyDown(card, { key: ' ' })
    expect(await screen.findByText('Jumps completed')).toBeTruthy()
  })

  it('Dashboard: recent documents and quick actions are keyboard operable', async () => {
    renderAt('/')
    const action = (await screen.findByText('Upload a document')).closest('[role=button]') as HTMLElement
    expect(action.getAttribute('tabindex')).toBe('0')
    fireEvent.keyDown(action, { key: 'Enter' })
    expect(await screen.findByText('Test Jump')).toBeTruthy()          // landed on the Library
  })
})


describe('destructive actions ask first and report refusals', () => {
  it('Library: delete asks for confirmation, and cancelling does nothing', async () => {
    renderAt('/library')
    await screen.findByText('Test Jump')
    fireEvent.click(screen.getAllByLabelText('Delete')[0])
    expect(await screen.findByText('Delete “Test Jump”?')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(screen.queryByText('Delete “Test Jump”?')).toBeNull())
    expect(http.delete).not.toHaveBeenCalled()
  })

  it('Library: confirming deletes the document and removes its card', async () => {
    http.delete.mockResolvedValue({ data: {} })
    renderAt('/library')
    await screen.findByText('Test Jump')
    fireEvent.click(screen.getAllByLabelText('Delete')[0])
    fireEvent.click(await screen.findByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(http.delete).toHaveBeenCalledWith('/documents/d1'))
    await waitFor(() => expect(screen.queryByText('Test Jump')).toBeNull())
  })

  it('Library: a refused delete shows the server reason and keeps the document', async () => {
    http.delete.mockRejectedValue({ response: { status: 409, data: { detail: 'This document is still used by 1 jump session(s). Abandon or delete those first.' } } })
    renderAt('/library')
    await screen.findByText('Test Jump')
    fireEvent.click(screen.getAllByLabelText('Delete')[0])
    fireEvent.click(await screen.findByRole('button', { name: 'Delete' }))
    expect(await screen.findByText(/still used by 1 jump session/)).toBeTruthy()
    expect(screen.getAllByText('Test Jump').length).toBeGreaterThan(0)
  })

  it('Characters: deleting a character is confirmed first', async () => {
    http.delete.mockResolvedValue({ data: {} })
    renderAt('/characters')
    await screen.findByText('Hero')
    fireEvent.click(screen.getByLabelText('Delete character'))
    expect(await screen.findByText(/permanently removes the character/)).toBeTruthy()
    expect(http.delete).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(http.delete).toHaveBeenCalledWith('/characters/c1'))
  })
})


describe('document details: budget and graph', () => {
  it('Library: the starting budget can be corrected, and the warning about it goes away', async () => {
    const orig = http.get.getMockImplementation()!
    const WARN = 'No clear starting-budget statement found; assumed 1000 CP. Set the real amount from the document details.'
    http.get.mockImplementation((url: string) => url === '/documents/d1/data'
      ? orig(url).then((r: { data: Record<string, unknown> }) => ({ data: { ...r.data, parse_warnings: [WARN, 'another warning'] } })) : orig(url))
    renderAt('/library')
    fireEvent.click(await screen.findByText('Test Jump'))
    expect(await screen.findByText(WARN)).toBeTruthy()
    fireEvent.click(screen.getByLabelText('Edit starting budget'))
    const dialog = await screen.findByRole('dialog', { name: 'Starting budget' })
    fireEvent.change(within(dialog).getByLabelText('Amount (CP)'), { target: { value: '700' } })
    fireEvent.click(within(dialog).getByText('Save budget'))
    await waitFor(() => expect(http.put).toHaveBeenCalledWith('/documents/d1/budget', { amount: 700 }))
    expect(await screen.findByText('700 CP')).toBeTruthy()
    expect(screen.queryByText(WARN)).toBeNull()
    expect(screen.getByText('another warning')).toBeTruthy()
  })

  it('Library: "View graph" opens the knowledge graph for that document', async () => {
    renderAt('/library')
    fireEvent.click(await screen.findByText('Test Jump'))
    fireEvent.click(await screen.findByRole('button', { name: 'View graph' }))
    await waitFor(() => expect(http.get).toHaveBeenCalledWith('/graph/d1', expect.anything()))
    expect(await screen.findByText('Knowledge graph')).toBeTruthy()
  })
})
