import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Divider, Grid, InputAdornment, MenuItem, Select,
  Slider, Stack, Switch, TextField, Typography, FormControlLabel,
} from '@mui/material'
import SearchIcon from '@mui/icons-material/Search'
import CenterFocusWeakIcon from '@mui/icons-material/CenterFocusWeak'
import HubIcon from '@mui/icons-material/Hub'
import { api, errorMessage } from '../api/client'
import { DocumentRow, GraphData, OptionRelations, graphApi } from '../api/jumpApi'
import GraphCanvas from '../components/graph/GraphCanvas'
import { edgeStyle, sectionColors } from '../tokens'

const RELATION_LABELS: [keyof OptionRelations['relations'], string][] = [
  ['requires', 'Requires'], ['required_by', 'Required by'], ['incompatible_with', 'Cannot be combined with'],
  ['restricted_to', 'Only for'], ['free_for', 'Free for'], ['discounted_for', 'Discounted for'],
  ['affects', 'Choosing it affects'], ['mentions', 'Its text mentions'], ['mentioned_by', 'Mentioned by'],
]

function price(n: { cost: number; currency: string; is_free: boolean; is_drawback: boolean }) {
  return n.is_drawback ? `+${n.cost} ${n.currency}` : n.is_free ? 'Free' : `${n.cost} ${n.currency}`
}

export default function KnowledgeGraph() {
  const [params, setParams] = useSearchParams()
  const docId = params.get('doc') ?? ''
  const [docs, setDocs] = useState<DocumentRow[]>([])
  const [loaded, setLoaded] = useState<{ id: string; data: GraphData | null; error: string } | null>(null)
  const [sel, setSel] = useState<{ doc: string; id: string } | null>(null)
  const [details, setDetails] = useState<{ key: string; data: OptionRelations | null } | null>(null)
  const [hiddenTypes, setHiddenTypes] = useState<Set<string>>(new Set())
  const [hiddenEdges, setHiddenEdges] = useState<Set<string>>(new Set(['mentions']))
  const [search, setSearch] = useState('')
  const [showIsolated, setShowIsolated] = useState(false)
  const [focus, setFocus] = useState<{ doc: string; id: string } | null>(null)
  const [depth, setDepth] = useState(1)

  useEffect(() => {
    let cancelled = false
    api.get<DocumentRow[]>('/documents/?status=parsed').then(r => {
      if (cancelled) return
      setDocs(r.data)
      if (!params.get('doc') && r.data[0]) setParams({ doc: r.data[0].id }, { replace: true })
    }).catch(() => {})
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run once; the redirect only needs the first load
  }, [])

  useEffect(() => {
    if (!docId) return
    let cancelled = false
    graphApi.get(docId)
      .then(data => { if (!cancelled) setLoaded({ id: docId, data, error: '' }) })
      .catch(e => { if (!cancelled) setLoaded({ id: docId, data: null, error: errorMessage(e, 'Could not load the graph.') }) })
    return () => { cancelled = true }
  }, [docId])

  const current = loaded && loaded.id === docId ? loaded : null
  const graph = current?.data ?? null
  const selectedId = sel && sel.doc === docId ? sel.id : null
  const focusId = focus && focus.doc === docId ? focus.id : null

  useEffect(() => {
    if (!docId || !selectedId) return
    let cancelled = false
    const key = `${docId}:${selectedId}`
    graphApi.option(docId, selectedId)
      .then(data => { if (!cancelled) setDetails({ key, data }) })
      .catch(() => { if (!cancelled) setDetails({ key, data: null }) })
    return () => { cancelled = true }
  }, [docId, selectedId])

  const sectionTypes = useMemo(() => {
    const m = new Map<string, number>()
    graph?.nodes.forEach(n => m.set(n.section_type, (m.get(n.section_type) ?? 0) + 1))
    return [...m.entries()].sort()
  }, [graph])

  const { nodes, edges } = useMemo(() => {
    if (!graph) return { nodes: [], edges: [] }
    const edgesOn = graph.edges.filter(e => !hiddenEdges.has(e.type))
    const connected = new Set(edgesOn.flatMap(e => [e.source, e.target]))
    let ids = new Set(graph.nodes.filter(n => !hiddenTypes.has(n.section_type) && (showIsolated || connected.has(n.id) || n.id === focusId)).map(n => n.id))
    if (focusId) {
      let ring = new Set([focusId])
      const seen = new Set([focusId])
      for (let d = 0; d < depth; d++) {
        const next = new Set<string>()
        edgesOn.forEach(e => {
          if (ring.has(e.source) && !seen.has(e.target)) next.add(e.target)
          if (ring.has(e.target) && !seen.has(e.source)) next.add(e.source)
        })
        next.forEach(i => seen.add(i)); ring = next
      }
      ids = new Set([...ids].filter(i => seen.has(i)))
    }
    return { nodes: graph.nodes.filter(n => ids.has(n.id)), edges: edgesOn.filter(e => ids.has(e.source) && ids.has(e.target)) }
  }, [graph, hiddenTypes, hiddenEdges, showIsolated, focusId, depth])

  const highlight = useMemo(() => {
    const q = search.trim().toLowerCase()
    return q ? new Set(nodes.filter(n => n.label.toLowerCase().includes(q) || n.description.toLowerCase().includes(q)).map(n => n.id)) : new Set<string>()
  }, [nodes, search])

  const toggle = (set: Set<string>, setter: (s: Set<string>) => void, key: string) => {
    const next = new Set(set)
    if (next.has(key)) next.delete(key); else next.add(key)
    setter(next)
  }
  const select = (id: string | null) => setSel(id ? { doc: docId, id } : null)
  const det = details && details.key === `${docId}:${selectedId}` ? details.data : null
  const stats = graph?.stats

  return (
    <Box sx={{ p: 3, maxWidth: 1500 }}>
      <Stack direction="row" sx={{ alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 2, mb: 2 }}>
        <Box>
          <Typography variant="h4" sx={{ fontWeight: 800 }}>Knowledge graph</Typography>
          <Typography sx={{ color: 'text.secondary' }}>
            How the options of one document relate: prerequisites, conflicts, discounts and restrictions, the same graph the AI assistant reads.
          </Typography>
        </Box>
        <Select size="small" displayEmpty value={docId} sx={{ minWidth: 260 }} inputProps={{ 'aria-label': 'Document' }}
          onChange={e => { setParams({ doc: e.target.value }); setFocus(null); setSearch('') }}
          renderValue={v => v ? docs.find(d => d.id === v)?.name ?? v : 'Select a document…'}>
          {docs.length === 0 && <MenuItem disabled value="">No parsed documents yet</MenuItem>}
          {docs.map(d => <MenuItem key={d.id} value={d.id}>{d.name}</MenuItem>)}
        </Select>
      </Stack>

      {!docId && <Alert severity="info">{docs.length === 0 ? 'Upload and parse a document in the Library first.' : 'Choose a document.'}</Alert>}
      {docId && !current && <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}><CircularProgress /></Box>}
      {current?.error && <Alert severity="error">{current.error}</Alert>}

      {graph && stats && (
        <>
          <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap', mb: 2 }}>
            <Chip size="small" label={`${stats.options} options`} />
            <Chip size="small" label={`${stats.edges - (stats.edges_by_type.in_section ?? 0)} relations`} />
            <Chip size="small" label={`longest prerequisite chain: ${stats.max_requirement_depth}`} />
            {stats.requirement_cycles > 0 && <Chip size="small" color="error" label={`${stats.requirement_cycles} prerequisite loop${stats.requirement_cycles > 1 ? 's' : ''}`} />}
            {graph.truncated && <Chip size="small" color="warning" label={`showing the ${graph.nodes.length} best-connected of ${graph.total_nodes}`} />}
          </Stack>

          <Grid container spacing={2}>
            <Grid size={{ xs: 12, lg: 8.5 }}>
              <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap', mb: 1.5, alignItems: 'center' }}>
                <TextField size="small" placeholder="Find an option…" value={search} onChange={e => setSearch(e.target.value)} sx={{ width: 220 }}
                  slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> }, htmlInput: { 'aria-label': 'Find an option' } }} />
                <FormControlLabel sx={{ ml: 0.5 }} control={<Switch size="small" checked={showIsolated} onChange={e => setShowIsolated(e.target.checked)} />}
                  label={<Typography variant="caption">Show options with no relations</Typography>} />
                {focusId && (
                  <Stack direction="row" sx={{ gap: 1, alignItems: 'center', width: 230 }}>
                    <Typography variant="caption" sx={{ whiteSpace: 'nowrap' }}>Depth {depth}</Typography>
                    <Slider size="small" min={1} max={3} step={1} value={depth} onChange={(_, v) => setDepth(v as number)} aria-label="Neighbourhood depth" />
                    <Button size="small" onClick={() => setFocus(null)}>Show all</Button>
                  </Stack>
                )}
              </Stack>
              <Stack direction="row" sx={{ gap: 0.75, flexWrap: 'wrap', mb: 1 }} aria-label="Section filters">
                {sectionTypes.map(([t, n]) => {
                  const on = !hiddenTypes.has(t), color = sectionColors[t] ?? sectionColors.general
                  return <Chip key={t} size="small" clickable label={`${t} ${n}`} onClick={() => toggle(hiddenTypes, setHiddenTypes, t)} aria-pressed={on}
                    variant={on ? 'filled' : 'outlined'} sx={{ bgcolor: on ? color + '33' : undefined, borderColor: color, color: on ? '#fff' : 'text.secondary' }} />
                })}
              </Stack>
              <Stack direction="row" sx={{ gap: 0.75, flexWrap: 'wrap', mb: 1.5 }} aria-label="Relation filters">
                {Object.entries(edgeStyle).map(([t, s]) => {
                  const on = !hiddenEdges.has(t), count = stats.edges_by_type[t] ?? 0
                  return count === 0 ? null : (
                    <Chip key={t} size="small" clickable aria-pressed={on} onClick={() => toggle(hiddenEdges, setHiddenEdges, t)} variant={on ? 'filled' : 'outlined'}
                      icon={<svg width="22" height="8" aria-hidden><line x1="0" y1="4" x2="22" y2="4" stroke={s.color} strokeWidth="2" strokeDasharray={s.dash} /></svg>}
                      label={`${s.label} ${count}`} sx={{ color: on ? '#fff' : 'text.secondary' }} />
                  )
                })}
              </Stack>

              {nodes.length === 0
                ? <Alert severity="info">Nothing to draw with these filters. {stats.edges - (stats.edges_by_type.in_section ?? 0) === 0 ? 'This document has no extracted relations (no prerequisites, discounts or restrictions), so there is no graph to show.' : 'Turn some filters back on, or show options without relations.'}</Alert>
                : <GraphCanvas nodes={nodes} edges={edges} selectedId={selectedId} highlight={highlight} onSelect={select} />}
              <Typography variant="caption" sx={{ display: 'block', mt: 1 }}>
                Scroll to zoom, drag the background to pan, drag a node to move it, click or press Enter on a node for its details.
                Bigger circles have more relations; a red outline marks a drawback.
              </Typography>
            </Grid>

            <Grid size={{ xs: 12, lg: 3.5 }}>
              <Card sx={{ maxHeight: 760, overflowY: 'auto' }}>
                <CardContent>
                  {selectedId && det ? (
                    <Box>
                      <Typography variant="h6" sx={{ fontWeight: 700 }}>{det.node.label}</Typography>
                      <Stack direction="row" sx={{ gap: 0.75, flexWrap: 'wrap', my: 1 }}>
                        <Chip size="small" label={det.node.section_title} sx={{ bgcolor: (sectionColors[det.node.section_type] ?? '#999') + '33' }} />
                        {det.node.subsection && <Chip size="small" variant="outlined" label={det.node.subsection} />}
                        <Chip size="small" color={det.node.is_drawback ? 'success' : 'default'} label={price(det.node)} />
                      </Stack>
                      {det.node.description && <Typography variant="body2" sx={{ color: 'text.secondary', mb: 1.5, display: '-webkit-box', WebkitLineClamp: 6, WebkitBoxOrient: 'vertical', overflow: 'hidden' }}>{det.node.description}</Typography>}
                      <Button size="small" variant="outlined" startIcon={<CenterFocusWeakIcon />} onClick={() => setFocus({ doc: docId, id: det.node.id })} sx={{ mb: 1.5 }}>Focus on this</Button>
                      {det.facts.length > 0 && (
                        <Box sx={{ mb: 1.5 }}>
                          <Typography variant="overline">In plain words</Typography>
                          {det.facts.map((f, i) => <Typography key={i} variant="body2" sx={{ mb: 0.5 }}>{f}</Typography>)}
                        </Box>
                      )}
                      {RELATION_LABELS.map(([key, label]) => det.relations[key].length > 0 && (
                        <Box key={key} sx={{ mb: 1 }}>
                          <Typography variant="caption" sx={{ display: 'block' }}>{label}</Typography>
                          <Stack direction="row" sx={{ gap: 0.5, flexWrap: 'wrap' }}>
                            {det.relations[key].map(r => <Chip key={r.id} size="small" clickable label={r.title} onClick={() => select(r.id)} />)}
                          </Stack>
                        </Box>
                      ))}
                      {det.requirement_chain.length > 1 && (
                        <Typography variant="caption" sx={{ display: 'block', mt: 1 }}>
                          Full prerequisite chain: {[...det.requirement_chain].sort((a, b) => b.depth - a.depth).map(r => r.title).join(' → ')} → {det.node.label}
                        </Typography>
                      )}
                    </Box>
                  ) : selectedId ? <CircularProgress size={22} /> : (
                    <Box>
                      <Stack direction="row" sx={{ alignItems: 'center', gap: 1, mb: 1 }}><HubIcon fontSize="small" /><Typography variant="subtitle1">Findings</Typography></Stack>
                      <Typography variant="body2" sx={{ color: 'text.secondary', mb: 1.5 }}>Select an option to see its relations. Meanwhile, what the graph says about this document:</Typography>
                      <Typography variant="overline">Most connected</Typography>
                      <Stack sx={{ gap: 0.25, mb: 1.5 }}>
                        {graph.findings.hubs.length === 0 && <Typography variant="body2" sx={{ color: 'text.disabled' }}>None.</Typography>}
                        {graph.findings.hubs.map(h => (
                          <Button key={h.id} size="small" onClick={() => select(h.id)} sx={{ justifyContent: 'space-between', textTransform: 'none' }}>
                            <span>{h.title}</span><span>{h.degree}</span>
                          </Button>
                        ))}
                      </Stack>
                      {graph.findings.requirement_cycles.length > 0 && (
                        <Alert severity="error" sx={{ mb: 1.5 }}>
                          <b>Prerequisite loops (these can never be bought):</b>
                          {graph.findings.requirement_cycles.map((c, i) => <div key={i}>{c.map(x => x.title).join(' ↔ ')}</div>)}
                        </Alert>
                      )}
                      {graph.findings.unresolved_rules.length > 0 && (
                        <Alert severity="warning" sx={{ mb: 1.5 }}>
                          <b>Rules that could not be linked:</b>
                          {graph.findings.unresolved_rules.map((w, i) => <div key={i}>{w}</div>)}
                        </Alert>
                      )}
                      <Divider sx={{ my: 1 }} />
                      <Typography variant="caption">
                        {stats.isolated_options} of {stats.options} options have no relations at all{graph.findings.isolated.length ? ' (turn on "Show options with no relations" to see them)' : ''}.
                      </Typography>
                    </Box>
                  )}
                </CardContent>
              </Card>
            </Grid>
          </Grid>
        </>
      )}
    </Box>
  )
}
