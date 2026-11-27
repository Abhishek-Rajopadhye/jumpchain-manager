/**
 * Knowledge-graph page, layout, retrieval mode and retrieval lab. Same approach as app.test.tsx: every route mounts
 * under React 19 + MUI with the API mocked.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { CssBaseline, ThemeProvider } from '@mui/material'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), delete: vi.fn(), patch: vi.fn(), put: vi.fn() }))
vi.mock('axios', () => ({ default: { create: () => http } }))

import App from '../App'
import { theme } from '../theme'
import { computeLayout, radiusFor } from '../components/graph/layout'

const node = (id: string, label: string, section_type: string, extra: Record<string, unknown> = {}) => ({
  id, kind: 'option', label, section_id: section_type, section_title: section_type[0].toUpperCase() + section_type.slice(1),
  section_type, subsection: '', cost: 100, currency: 'CP', is_free: false, is_drawback: false, stipend: 0, description: '', ...extra,
})
const edge = (source: string, target: string, type: string) => ({ source, target, type, origin: type === 'mentions' ? 'text' : 'rule', pct_off: 0, label: type })

const GRAPH = {
  doc_id: 'g1',
  nodes: [
    node('sq', 'Squaddie', 'origins', { is_free: true, cost: 0 }),
    node('a', 'Quick Study', 'perks', { description: 'You learn fast.' }),
    node('b', 'Command Voice', 'perks', { cost: 200, description: 'People listen.' }),
    node('c', 'Battle Tactics', 'perks', { cost: 400 }),
    node('d', 'Slow Burner', 'perks'),
    node('e', 'Army Proof', 'perks'),
    node('cam', 'Camera', 'items'),
    node('nem', 'Nemesis', 'drawbacks', { is_drawback: true, cost: 300 }),
  ],
  edges: [edge('b', 'a', 'requires'), edge('c', 'b', 'requires'), edge('d', 'a', 'incompatible_with'), edge('e', 'sq', 'restricted_to'), edge('b', 'a', 'mentions')],
  stats: { options: 8, sections: 4, edges: 13, edges_by_type: { requires: 2, incompatible_with: 1, restricted_to: 1, mentions: 1, in_section: 8 },
    isolated_options: 2, requirement_cycles: 1, max_requirement_depth: 2 },
  truncated: false, total_nodes: 8,
  findings: {
    requirement_cycles: [[{ id: 'x', title: 'Chicken' }, { id: 'y', title: 'Egg Layer' }]],
    isolated: [{ id: 'cam', title: 'Camera' }, { id: 'nem', title: 'Nemesis' }],
    hubs: [{ id: 'a', title: 'Quick Study', degree: 3, section: 'Perks' }, { id: 'b', title: 'Command Voice', degree: 3, section: 'Perks' }],
    unresolved_rules: ['2 discount reference(s) could not be matched to an option and are not enforced: Mecha → Suit'],
  },
}
const ref = (id: string, title: string) => ({ id, title, section: 'Perks' })
const none = { requires: [], required_by: [], incompatible_with: [], restricted_to: [], free_for: [], discounted_for: [], affects: [], mentions: [], mentioned_by: [] }
const DETAILS: Record<string, unknown> = {
  b: { node: GRAPH.nodes[2], relations: { ...none, requires: [ref('a', 'Quick Study')], required_by: [ref('c', 'Battle Tactics')] },
       requirement_chain: [{ id: 'a', title: 'Quick Study', depth: 1 }], facts: ['Command Voice requires Quick Study.'] },
  c: { node: GRAPH.nodes[3], relations: { ...none, requires: [ref('b', 'Command Voice')] },
       requirement_chain: [{ id: 'b', title: 'Command Voice', depth: 1 }, { id: 'a', title: 'Quick Study', depth: 2 }], facts: ['Battle Tactics requires Command Voice.'] },
  a: { node: GRAPH.nodes[1], relations: { ...none, required_by: [ref('b', 'Command Voice')] }, requirement_chain: [], facts: ['Quick Study is a prerequisite of Command Voice.'] },
}
const DOCS = [{ id: 'g1', name: 'Test Jump', doc_type: 'jumpchain', status: 'parsed', parser_used: 'x', parsed_at: null, error_msg: null, created_at: '2026-10-01' }]

const COMPARE = {
  query: 'q', top_k: 10, results: {
    keyword: { requested_mode: 'keyword', mode: 'keyword', intent: {}, notes: [], timings_ms: { total: 1 }, facts: [],
      sources: [{ option_id: 'b', option_title: 'Command Voice', section_title: 'Perks', retrieval_method: 'keyword', reason: '', score: 1, doc_id: 'g1' }] },
    graph: { requested_mode: 'graph', mode: 'graph', intent: { kind: 'requirements' }, notes: ['Vector search unavailable (no embeddings yet); used keyword search.'],
      timings_ms: { total: 4 }, facts: ['Command Voice requires Quick Study.'],
      sources: [{ option_id: 'b', option_title: 'Command Voice', section_title: 'Perks', retrieval_method: 'graph', reason: 'named in the question', score: 1, doc_id: 'g1' },
                { option_id: 'a', option_title: 'Quick Study', section_title: 'Perks', retrieval_method: 'graph', reason: 'prerequisite of Command Voice', score: 0.6, doc_id: 'g1' }] },
  },
}
const EVAL = { doc_id: 'g1', k: 8, questions: 12, kinds: { prerequisites: 4, lookup: 8 }, notes: ['Vector search unavailable (no embeddings yet); used keyword search.'],
  modes: [
    { mode: 'keyword', questions: 12, recall_at_k: 0.5, recall_at_context: 0.5, mrr: 0.4, avg_ms: 1, context_options: 8, context_chars: 3000, fell_back: 0, by_kind: {} },
    { mode: 'graph', questions: 12, recall_at_k: 0.9, recall_at_context: 1, mrr: 0.8, avg_ms: 3, context_options: 12, context_chars: 5200, fell_back: 3, by_kind: {} }] }

function mockApi() {
  http.get.mockImplementation((url: string) => {
    if (url.startsWith('/documents/?status=parsed')) return Promise.resolve({ data: DOCS })
    if (url === '/graph/g1') return Promise.resolve({ data: GRAPH })
    if (url === '/graph/broken') return Promise.reject({ response: { data: { detail: 'not parsed' } } })
    const m = url.match(/^\/graph\/g1\/options\/(\w+)$/)
    if (m) return DETAILS[m[1]] ? Promise.resolve({ data: DETAILS[m[1]] }) : Promise.reject({ response: { status: 404 } })
    if (url === '/characters/') return Promise.resolve({ data: [] })
    return Promise.resolve({ data: [] })
  })
  http.post.mockImplementation((url: string) => {
    if (url === '/ai/retrieve') return Promise.resolve({ data: COMPARE })
    if (url === '/ai/eval') return Promise.resolve({ data: EVAL })
    if (url === '/ai/build') return Promise.resolve({ data: { ai_session_id: 'x', llm_plugin: 'ollama', response: 'Take Quick Study first.',
      sources: [{ option_id: 'a', option_title: 'Quick Study', section_title: 'Perks', retrieval_method: 'graph', reason: 'prerequisite of Command Voice', score: 0.6 }],
      retrieval: { requested_mode: 'graph', mode: 'keyword', intent: {}, notes: ['Vector search unavailable (no embeddings yet); used keyword search.'], timings_ms: { total: 3, llm: 1500 }, facts: ['Command Voice requires Quick Study.'] } } })
    return Promise.resolve({ data: {} })
  })
}

function renderAt(path: string) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <ThemeProvider theme={theme}><CssBaseline /><MemoryRouter initialEntries={[path]}><App /></MemoryRouter></ThemeProvider>
    </QueryClientProvider>,
  )
}
beforeEach(() => { vi.clearAllMocks(); mockApi() })
afterEach(() => cleanup())

const clickNode = (el: Element) => { fireEvent.pointerDown(el); fireEvent.pointerUp(el) }
const circles = (c: HTMLElement) => Array.from(c.querySelectorAll('circle[data-node]')).map(e => e.getAttribute('data-node'))
const edges = (c: HTMLElement) => Array.from(c.querySelectorAll('line[data-edge]')).map(e => e.getAttribute('data-edge'))

describe('layout', () => {
  const nodes = [{ id: 'a', group: 'perks', degree: 2 }, { id: 'b', group: 'perks', degree: 1 }, { id: 'c', group: 'items', degree: 0 }]
  const links = [{ source: 'a', target: 'b', type: 'requires' }]

  it('places every node, deterministically, inside a sensible area', () => {
    const one = computeLayout(nodes, links, 1000, 640), two = computeLayout(nodes, links, 1000, 640)
    expect([...one.keys()].sort()).toEqual(['a', 'b', 'c'])
    expect([...one.entries()]).toEqual([...two.entries()])
    for (const p of one.values()) { expect(Number.isFinite(p.x) && Number.isFinite(p.y)).toBe(true); expect(Math.abs(p.x - 500)).toBeLessThan(700) }
  })

  it('keeps nodes from overlapping', () => {
    const many = Array.from({ length: 30 }, (_, i) => ({ id: `n${i}`, group: 'perks', degree: 1 }))
    const pts = [...computeLayout(many, [], 1000, 640).values()]
    const closest = Math.min(...pts.flatMap((p, i) => pts.slice(i + 1).map(q => Math.hypot(p.x - q.x, p.y - q.y))))
    expect(closest).toBeGreaterThan(radiusFor(1))
  })

  it('handles empty and single-node graphs and sizes hubs bigger', () => {
    expect(computeLayout([], [], 500, 500).size).toBe(0)
    expect(computeLayout([{ id: 'x', group: 'g', degree: 0 }], [], 500, 500).get('x')).toBeTruthy()
    expect(radiusFor(9)).toBeGreaterThan(radiusFor(1))
  })
})

describe('Knowledge graph page', () => {
  it('opens on the first parsed document and draws its options and relations', async () => {
    const { container } = renderAt('/graph')
    expect(await screen.findByText('8 options')).toBeTruthy()
    await waitFor(() => expect(http.get).toHaveBeenCalledWith('/graph/g1', expect.anything()))
    expect(circles(container)).toHaveLength(6)                                  // camera and nemesis have no relations, hidden by default
    expect(circles(container)).not.toContain('cam')
    expect(new Set(edges(container))).toEqual(new Set(['requires', 'incompatible_with', 'restricted_to']))   // soft "mentions" edges start hidden
    expect(screen.getByText('1 prerequisite loop')).toBeTruthy()
    expect(screen.getByLabelText(/Knowledge graph with 6 options/)).toBeTruthy()
  })

  it('shows the findings until something is selected', async () => {
    renderAt('/graph?doc=g1')
    expect(await screen.findByText('Findings')).toBeTruthy()
    expect(screen.getByText(/Chicken ↔ Egg Layer/)).toBeTruthy()
    expect(screen.getByText(/could not be matched/)).toBeTruthy()
    expect(screen.getByText(/2 of 8 options have no relations/)).toBeTruthy()
  })

  it('filters by relation type and by section', async () => {
    const { container } = renderAt('/graph?doc=g1')
    await screen.findByText('Findings')
    fireEvent.click(screen.getByRole('button', { name: /requires 2/ }))
    expect(edges(container)).not.toContain('requires')
    fireEvent.click(screen.getByRole('button', { name: /mentions 1/ }))
    expect(edges(container)).toContain('mentions')
    fireEvent.click(screen.getByRole('button', { name: /^perks 5/ }))
    await waitFor(() => expect(circles(container)).toEqual(['sq']))
  })

  it('can show options that have no relations', async () => {
    const { container } = renderAt('/graph?doc=g1')
    await screen.findByText('Findings')
    fireEvent.click(screen.getByRole('switch', { name: /no relations/ }))
    await waitFor(() => expect(circles(container)).toContain('cam'))
    expect(circles(container)).toHaveLength(8)
  })

  it('search dims everything that does not match', async () => {
    const { container } = renderAt('/graph?doc=g1')
    await screen.findByText('Findings')
    fireEvent.change(screen.getByLabelText('Find an option'), { target: { value: 'command' } })
    const opacity = (id: string) => container.querySelector(`circle[data-node=${id}]`)!.parentElement!.getAttribute('opacity')
    expect(opacity('b')).toBe('1')
    expect(opacity('a')).toBe('0.18')
  })

  it('clicking an option shows its rules in plain words and its relations; chips move the selection', async () => {
    const { container } = renderAt('/graph?doc=g1')
    await screen.findByText('Findings')
    clickNode(container.querySelector('circle[data-node=b]')!.parentElement!)
    expect(await screen.findByText('Command Voice requires Quick Study.')).toBeTruthy()
    expect(screen.queryByText(/Full prerequisite chain/)).toBeNull()               // one prerequisite: the sentence above says it all
    fireEvent.click(screen.getByRole('button', { name: 'Battle Tactics' }))        // "Required by" chip
    await waitFor(() => expect(http.get).toHaveBeenCalledWith('/graph/g1/options/c'))
    expect(await screen.findByText('Full prerequisite chain: Quick Study → Command Voice → Battle Tactics')).toBeTruthy()
  })

  it('nodes work from the keyboard', async () => {
    const { container } = renderAt('/graph?doc=g1')
    await screen.findByText('Findings')
    const g = container.querySelector('circle[data-node=a]')!.parentElement!
    expect(g.getAttribute('tabindex')).toBe('0')
    expect(g.getAttribute('aria-label')).toBe('Quick Study, Perks, 100 CP')
    fireEvent.keyDown(g, { key: 'Enter' })
    expect(await screen.findByText('Quick Study is a prerequisite of Command Voice.')).toBeTruthy()
  })

  it('focus narrows the graph to a neighbourhood and "Show all" restores it', async () => {
    const { container } = renderAt('/graph?doc=g1')
    await screen.findByText('Findings')
    clickNode(container.querySelector('circle[data-node=b]')!.parentElement!)
    fireEvent.click(await screen.findByRole('button', { name: 'Focus on this' }))
    await waitFor(() => expect(circles(container).sort()).toEqual(['a', 'b', 'c']))
    fireEvent.click(screen.getByRole('button', { name: 'Show all' }))
    await waitFor(() => expect(circles(container)).toHaveLength(6))
  })

  it('reports a load failure and an empty state', async () => {
    renderAt('/graph?doc=broken')
    expect(await screen.findByText('not parsed')).toBeTruthy()
    cleanup()
    http.get.mockImplementation((url: string) => url.startsWith('/documents') ? Promise.resolve({ data: [] }) : Promise.resolve({ data: [] }))
    renderAt('/graph')
    expect(await screen.findByText(/Upload and parse a document in the Library first/)).toBeTruthy()
  })

  it('a document with no extracted relations explains why nothing is drawn', async () => {
    http.get.mockImplementation((url: string) => url.startsWith('/documents/?') ? Promise.resolve({ data: DOCS })
      : Promise.resolve({ data: { ...GRAPH, edges: [], stats: { ...GRAPH.stats, edges: 8, edges_by_type: { in_section: 8 }, requirement_cycles: 0 } } }))
    renderAt('/graph?doc=g1')
    expect(await screen.findByText(/has no extracted relations/)).toBeTruthy()
  })

  it('the sidebar has a Graph entry', async () => {
    renderAt('/')
    fireEvent.click(await screen.findByText('Graph'))
    expect(await screen.findByText('Knowledge graph')).toBeTruthy()
  })
})

describe('AI assistant: retrieval modes and lab', () => {
  async function ask() {
    renderAt('/ai')
    await waitFor(() => expect(http.get).toHaveBeenCalledWith('/documents/?status=parsed'))
    await screen.findByText('Retrieval lab')
    const box = screen.getByPlaceholderText(/Ask about builds/)
    return { box, send: (t: string) => { fireEvent.change(box, { target: { value: t } }); fireEvent.keyDown(box, { key: 'Enter' }) } }
  }

  it('sends the chosen retrieval mode (graph by default) and shows how the answer was grounded', async () => {
    const { send } = await ask()
    send('best opening perk?')
    expect(await screen.findByText('Take Quick Study first.')).toBeTruthy()
    expect(http.post).toHaveBeenCalledWith('/ai/build', expect.objectContaining({ retrieval_mode: 'graph' }))
    expect(screen.getByText(/How this was grounded: keyword \(asked for graph\) · 1 options · 1 rules · model 1.5s/)).toBeTruthy()
    fireEvent.click(screen.getByText(/How this was grounded/))
    expect(await screen.findByText(/Vector search unavailable/)).toBeTruthy()
    expect(screen.getByText('Command Voice requires Quick Study.')).toBeTruthy()
  })

  it('the mode can be changed', async () => {
    const { send } = await ask()
    fireEvent.mouseDown(screen.getByText('Retrieval: graph'))
    fireEvent.click(await screen.findByRole('option', { name: 'Retrieval: keyword' }))
    send('anything')
    await waitFor(() => expect(http.post).toHaveBeenCalledWith('/ai/build', expect.objectContaining({ retrieval_mode: 'keyword' })))
  })

  it('the lab compares modes side by side, with reasons, notes and rules', async () => {
    await ask()
    fireEvent.click(screen.getByText('Retrieval lab'))
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Compare' }))
    await waitFor(() => expect(http.post).toHaveBeenCalledWith('/ai/retrieve', expect.objectContaining({ doc_ids: ['g1'], modes: ['keyword', 'hybrid', 'graph'] })))
    expect(await within(dialog).findByText('prerequisite of Command Voice · Perks')).toBeTruthy()
    expect(within(dialog).getByText(/Vector search unavailable/)).toBeTruthy()
    expect(within(dialog).getByText('Command Voice requires Quick Study.')).toBeTruthy()
    expect(within(dialog).getByText('2 options · 1 rules · 4 ms')).toBeTruthy()
  })

  it('the lab scores the modes and flags the ones that fell back', async () => {
    await ask()
    fireEvent.click(screen.getByText('Retrieval lab'))
    const dialog = await screen.findByRole('dialog')
    fireEvent.click(within(dialog).getByRole('button', { name: 'Run on generated questions' }))
    const table = await within(dialog).findByRole('table', { name: 'Retrieval scores' })
    expect(within(table).getByText('90%')).toBeTruthy()                         // graph recall@8
    expect(within(table).getByText('3 fell back')).toBeTruthy()
    expect(http.post).toHaveBeenCalledWith('/ai/eval', expect.objectContaining({ doc_id: 'g1' }))
  })
})
