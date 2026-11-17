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
]
const CHARS = [{ id: 'c1', user_id: 'u1', name: 'Hero', description: 'A brave soul', notes: null,
  avatar_path: null, created_at: '2026-10-01T09:00:00' }]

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
    if (url === '/characters/c1/currencies')
      return Promise.resolve({ data: [{ name: 'CP', total: 1000, spent: 250, available: 750 }] })
    if (url === '/characters/c1/items')
      return Promise.resolve({ data: [{ id: 'i1', name: 'Magic Sword', quantity: 1 }] })
    if (url === '/characters/c1/history')
      return Promise.resolve({ data: { completed_jumps: 2, currencies: [], items: [] } })
    if (url === '/jump/s1/state') return Promise.resolve({ data: JUMP_STATE })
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

  it('Characters: detail dialog shows wallet, inventory and start-jump', async () => {
    renderAt('/characters')
    fireEvent.click(await screen.findByText('Hero'))
    expect(await screen.findByText('Currency Wallets')).toBeTruthy()
    expect(await screen.findByText('Magic Sword')).toBeTruthy()
    expect(screen.getByText('Start a New Jump')).toBeTruthy()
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
