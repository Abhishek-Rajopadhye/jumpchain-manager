import { useState } from 'react'
import {
  Alert, Box, Button, Checkbox, Chip, CircularProgress, Dialog, DialogContent, DialogTitle, Divider, FormControlLabel,
  Grid, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material'
import { errorMessage } from '../api/client'
import { EvalReport, RETRIEVAL_MODES, RetrievalComparison, RetrievalMode, ragApi } from '../api/jumpApi'
import { brand } from '../tokens'

interface Props { open: boolean; onClose: () => void; docId: string; docName: string; llmPlugin: string; initialQuery?: string }

const MODE_HELP: Record<RetrievalMode, string> = {
  keyword: 'BM25 word matching',
  vector: 'embedding similarity (needs embeddings)',
  hybrid: 'keyword + vector, rank-fused',
  graph: 'hybrid + the knowledge graph: named options, prerequisites, section lists, rules',
}

/** Run the same question through each retrieval mode and compare what the LLM would be shown; score modes on generated questions. */
export default function RetrievalLab({ open, onClose, docId, docName, llmPlugin, initialQuery = '' }: Props) {
  const [query, setQuery] = useState(initialQuery || 'What do I need before taking the most expensive perk?')
  const [modes, setModes] = useState<RetrievalMode[]>(['keyword', 'hybrid', 'graph'])
  const [cmp, setCmp] = useState<RetrievalComparison | null>(null)
  const [report, setReport] = useState<EvalReport | null>(null)
  const [busy, setBusy] = useState<'cmp' | 'eval' | null>(null)
  const [error, setError] = useState('')

  const run = async (kind: 'cmp' | 'eval') => {
    setBusy(kind); setError('')
    try {
      if (kind === 'cmp') setCmp(await ragApi.compare(query, [docId], modes, llmPlugin))
      else setReport(await ragApi.evaluate(docId, modes, llmPlugin))
    } catch (e) { setError(errorMessage(e, 'The request failed.')) } finally { setBusy(null) }
  }

  const ran = cmp ? Object.keys(cmp.results) : []
  const inAll = new Set<string>(ran.length > 1 ? cmp!.results[ran[0]].sources.map(s => s.option_id).filter(id => ran.every(m => cmp!.results[m].sources.some(s => s.option_id === id))) : [])
  const pct = (x: number) => `${Math.round(x * 100)}%`

  return (
    <Dialog open={open} onClose={onClose} maxWidth="lg" fullWidth>
      <DialogTitle>Retrieval lab <Typography component="span" variant="caption">on “{docName}”</Typography></DialogTitle>
      <DialogContent>
        <Typography variant="body2" sx={{ color: 'text.secondary', mb: 2 }}>
          Retrieval decides what the model gets to read. Try one question in several modes (no model is called), or score the modes on questions generated from the document.
        </Typography>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

        <Stack direction="row" sx={{ gap: 1, flexWrap: 'wrap', mb: 1 }}>
          {RETRIEVAL_MODES.map(m => (
            <Tooltip key={m} title={MODE_HELP[m]}>
              <FormControlLabel label={m} control={<Checkbox size="small" checked={modes.includes(m)}
                onChange={e => setModes(e.target.checked ? [...modes, m] : modes.filter(x => x !== m))} />} />
            </Tooltip>
          ))}
        </Stack>
        <Stack direction="row" sx={{ gap: 1.5, mb: 2 }}>
          <TextField fullWidth size="small" label="Question" value={query} onChange={e => setQuery(e.target.value)} />
          <Button variant="contained" disabled={!query.trim() || modes.length === 0 || busy !== null} onClick={() => run('cmp')}
            startIcon={busy === 'cmp' ? <CircularProgress size={14} color="inherit" /> : undefined}>Compare</Button>
        </Stack>

        {cmp && (
          <Grid container spacing={1.5} sx={{ mb: 3 }}>
            {ran.map(m => {
              const r = cmp.results[m]
              return (
                <Grid key={m} size={{ xs: 12, md: 12 / Math.min(ran.length, 4) }}>
                  <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, p: 1.5, height: '100%' }}>
                    <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'baseline' }}>
                      <Typography variant="subtitle2" sx={{ color: 'text.primary' }}>{m}{r.mode !== r.requested_mode ? ` → ${r.mode}` : ''}</Typography>
                      <Typography variant="caption">{r.sources.length} options · {r.facts.length} rules · {r.timings_ms.total} ms</Typography>
                    </Stack>
                    {r.notes.map((n, i) => <Alert key={i} severity="warning" sx={{ my: 0.5, py: 0, fontSize: 12 }}>{n}</Alert>)}
                    {r.sources.map((s, i) => (
                      <Box key={s.option_id} sx={{ py: 0.4, borderBottom: '1px solid', borderColor: 'divider' }}>
                        <Typography variant="body2" sx={{ fontWeight: inAll.has(s.option_id) ? 400 : 700, color: inAll.has(s.option_id) ? 'text.secondary' : brand.primaryLight }}>
                          {i + 1}. {s.option_title}
                        </Typography>
                        <Typography variant="caption">{s.reason || s.retrieval_method} · {s.section_title}</Typography>
                      </Box>
                    ))}
                    {r.facts.length > 0 && (
                      <Box sx={{ mt: 1 }}>
                        <Typography variant="overline">Rules sent with it</Typography>
                        {r.facts.slice(0, 8).map((f, i) => <Typography key={i} variant="caption" sx={{ display: 'block' }}>{f}</Typography>)}
                        {r.facts.length > 8 && <Typography variant="caption">+{r.facts.length - 8} more</Typography>}
                      </Box>
                    )}
                  </Box>
                </Grid>
              )
            })}
            <Grid size={12}><Typography variant="caption">Options shown in colour were found by only some of the modes; grey ones by all of them.</Typography></Grid>
          </Grid>
        )}

        <Divider sx={{ mb: 2 }} />
        <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
          <Typography variant="subtitle1">Score the modes</Typography>
          <Button variant="outlined" size="small" disabled={modes.length === 0 || busy !== null} onClick={() => run('eval')}
            startIcon={busy === 'eval' ? <CircularProgress size={14} /> : undefined}>Run on generated questions</Button>
        </Stack>
        <Typography variant="caption" sx={{ display: 'block', mb: 1 }}>
          Questions are generated from the document's own rules (what does X need, what does X unlock, which origins change its price, list a section, cheapest perk, tell me about X).
          That favours the graph by construction, so read it as a sanity check; the fair test is your own questions with the command-line tool.
        </Typography>
        {report && (
          <>
            <Typography variant="body2" sx={{ mb: 1 }}>{report.questions} questions, k = {report.k}</Typography>
            <Table size="small" aria-label="Retrieval scores">
              <TableHead><TableRow>
                <TableCell>Mode</TableCell><TableCell align="right">Recall@{report.k}</TableCell><TableCell align="right">Recall in full context</TableCell>
                <TableCell align="right">MRR</TableCell><TableCell align="right">Options sent</TableCell><TableCell align="right">Context chars</TableCell><TableCell align="right">ms</TableCell>
              </TableRow></TableHead>
              <TableBody>
                {report.modes.map(m => (
                  <TableRow key={m.mode}>
                    <TableCell>{m.mode}{m.fell_back > 0 && <Chip size="small" color="warning" label={`${m.fell_back} fell back`} sx={{ ml: 1 }} />}</TableCell>
                    <TableCell align="right">{pct(m.recall_at_k)}</TableCell><TableCell align="right">{pct(m.recall_at_context)}</TableCell>
                    <TableCell align="right">{m.mrr.toFixed(2)}</TableCell><TableCell align="right">{m.context_options}</TableCell>
                    <TableCell align="right">{m.context_chars}</TableCell><TableCell align="right">{m.avg_ms}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            {report.notes.map((n, i) => <Alert key={i} severity="warning" sx={{ mt: 1 }}>{n}</Alert>)}
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}
