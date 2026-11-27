import { useEffect, useState } from 'react'
import {
  Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, CircularProgress,
  Divider, MenuItem, Select, Stack, TextField, Tooltip, Typography, alpha,
} from '@mui/material'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import SendIcon from '@mui/icons-material/Send'
import SmartToyIcon from '@mui/icons-material/SmartToy'
import LinkIcon from '@mui/icons-material/Link'
import { AISource, CharacterRow, DocumentRow, RETRIEVAL_MODES, RetrievalInfo, RetrievalMode, aiApi } from '../api/jumpApi'
import RetrievalLab from '../components/RetrievalLab'
import { api, errorMessage } from '../api/client'
import { brand, signal, surface } from '../tokens'

interface Message {
  role: 'user' | 'assistant'
  text: string
  sources?: AISource[]
  retrieval?: RetrievalInfo
  error?: boolean
}

const SUGGESTIONS = [
  'Suggest a balanced build with a focus on combat perks',
  'What synergises well with the cheapest perk available?',
  'Give me a drawback-heavy build to maximise my budget',
  'What origins are available and which gives the best value?',
]

export default function AIAssistant() {
  const [messages, setMessages]   = useState<Message[]>([])
  const [input, setInput]         = useState('')
  const [loading, setLoading]     = useState(false)
  const [model, setModel]         = useState('ollama')
  const [mode, setMode]           = useState<RetrievalMode>('graph')
  const [labOpen, setLabOpen]     = useState(false)
  const [docs, setDocs]           = useState<DocumentRow[]>([])
  const [chars, setChars]         = useState<CharacterRow[]>([])
  const [selectedDoc, setSelectedDoc]   = useState('')
  const [selectedChar, setSelectedChar] = useState('')

  useEffect(() => {
    api.get<DocumentRow[]>('/documents/?status=parsed').then(r => {
      setDocs(r.data)
      if (r.data.length > 0) setSelectedDoc(r.data[0].id)
    })
    api.get<CharacterRow[]>('/characters/').then(r => setChars(r.data))
  }, [])

  const send = async (text: string) => {
    if (!text.trim()) return
    if (!selectedDoc) {
      setMessages(prev => [...prev, { role: 'user', text: text.trim() },
        { role: 'assistant', text: 'Select a parsed document first so I have something to ground my suggestions in.', error: true }])
      setInput('')
      return
    }
    setMessages(prev => [...prev, { role: 'user', text: text.trim() }])
    setInput('')
    setLoading(true)
    try {
      const char = chars.find(c => c.id === selectedChar)
      const result = await aiApi.build(text.trim(), [selectedDoc], selectedChar || undefined, char?.name, model, mode)
      setMessages(prev => [...prev, { role: 'assistant', text: result.response, sources: result.sources, retrieval: result.retrieval }])
    } catch (e) {
      setMessages(prev => [...prev, {
        role: 'assistant',
        text: errorMessage(e, 'Something went wrong reaching the AI provider. Check your Settings configuration.'),
        error: true,
      }])
    } finally {
      setLoading(false)
    }
  }

  return (
    <Box sx={{ p: 3, maxWidth: 900, display: 'flex', flexDirection: 'column', height: 'calc(100vh - 90px)' }}>
      <Stack
        direction="row"
        sx={{
          alignItems: "center",
          justifyContent: "space-between",
          mb: 2,
          flexWrap: "wrap",
          gap: 2
        }}>
        <Box>
          <Typography variant="h4" sx={{
            fontWeight: 800
          }}>AI Assistant</Typography>
          <Typography sx={{
            color: "text.secondary"
          }}>Build advisor grounded in your parsed documents</Typography>
        </Box>
        <Stack
          direction="row"
          sx={{
            alignItems: "center",
            gap: 1.5,
            flexWrap: "wrap"
          }}>
          <Select size="small" value={model} onChange={e => setModel(e.target.value)} sx={{ minWidth: 130 }}>
            <MenuItem value="ollama">Ollama (local)</MenuItem>
            <MenuItem value="claude">Claude</MenuItem>
            <MenuItem value="gemini">Gemini</MenuItem>
          </Select>
          <Tooltip title="How the assistant finds the options it reads before answering. Graph adds prerequisites, rules and structure to similarity search.">
            <Select size="small" value={mode} onChange={e => setMode(e.target.value as RetrievalMode)} sx={{ minWidth: 130 }} inputProps={{ 'aria-label': 'Retrieval mode' }}>
              {RETRIEVAL_MODES.map(m => <MenuItem key={m} value={m}>Retrieval: {m}</MenuItem>)}
            </Select>
          </Tooltip>
          <Button size="small" variant="outlined" disabled={!selectedDoc} onClick={() => setLabOpen(true)}>Retrieval lab</Button>
        </Stack>
      </Stack>

      <Stack
        direction="row"
        sx={{
          gap: 1.5,
          mb: 2,
          flexWrap: "wrap"
        }}>
        <Select
          size="small" value={selectedDoc} displayEmpty onChange={e => setSelectedDoc(e.target.value)}
          sx={{ minWidth: 220 }}
          renderValue={v => v ? docs.find(d => d.id === v)?.name : 'Select a document…'}
        >
          {docs.length === 0 && <MenuItem disabled value="">No parsed documents yet</MenuItem>}
          {docs.map(d => <MenuItem key={d.id} value={d.id}>{d.name}</MenuItem>)}
        </Select>
        <Select
          size="small" value={selectedChar} displayEmpty onChange={e => setSelectedChar(e.target.value)}
          sx={{ minWidth: 180 }}
          renderValue={v => v ? chars.find(c => c.id === v)?.name : 'No character (optional)'}
        >
          <MenuItem value="">No character</MenuItem>
          {chars.map(c => <MenuItem key={c.id} value={c.id}>{c.name}</MenuItem>)}
        </Select>
      </Stack>

      {docs.length === 0 && (
        <Alert severity="info" sx={{ mb: 2 }}>
          No parsed documents found. Upload and parse a CYOA PDF in the Library first.
        </Alert>
      )}

      <Box sx={{ flex: 1, overflowY: 'auto', mb: 2, display: 'flex', flexDirection: 'column', gap: 2 }}>
        {messages.length === 0 && (
          <Box>
            <Box sx={{ textAlign: 'center', py: 4 }}>
              <Box sx={{
                width: 64, height: 64, borderRadius: '50%', mx: 'auto', mb: 2,
                background: 'linear-gradient(135deg, rgba(124,77,255,0.25), rgba(0,188,212,0.25))',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                boxShadow: '0 0 32px rgba(124,77,255,0.2)',
              }}>
                <AutoAwesomeIcon sx={{ fontSize: 28, color: 'primary.light' }} />
              </Box>
              <Typography variant="h6" gutterBottom sx={{
                fontWeight: 700
              }}>What jump are you building for?</Typography>
              <Typography variant="body2" sx={{
                color: "text.secondary"
              }}>
                Ask about builds, perk synergies, or drawback strategies.
              </Typography>
            </Box>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, justifyContent: 'center' }}>
              {SUGGESTIONS.map((s, i) => (
                <Chip
                  key={i} label={s} onClick={() => send(s)} clickable
                  sx={{
                    fontSize: 12, height: 'auto', py: 0.8, px: 0.5,
                    whiteSpace: 'normal', maxWidth: 380, lineHeight: 1.4,
                    bgcolor: alpha(brand.primary, 0.1), border: '1px solid', borderColor: alpha(brand.primary, 0.25),
                    '&:hover': { bgcolor: alpha(brand.primary, 0.18) },
                  }}
                />
              ))}
            </Box>
          </Box>
        )}

        {messages.map((m, i) => (
          <Box key={i} sx={{ display: 'flex', justifyContent: m.role === 'user' ? 'flex-end' : 'flex-start' }}>
            {m.role === 'assistant' && (
              <Box sx={{ width: 28, height: 28, borderRadius: '50%', bgcolor: alpha(m.error ? signal.error : brand.primary, 0.2), display: 'flex', alignItems: 'center', justifyContent: 'center', mr: 1.5, mt: 0.5, flexShrink: 0 }}>
                <SmartToyIcon sx={{ fontSize: 15, color: m.error ? 'error.main' : 'primary.light' }} />
              </Box>
            )}
            <Box sx={{ maxWidth: '78%' }}>
              <Box sx={{
                px: 2, py: 1.5, borderRadius: 2,
                bgcolor: m.role === 'user' ? alpha(brand.primary, 0.18) : m.error ? alpha(signal.error, 0.08) : surface.faint,
                border: '1px solid',
                borderColor: m.role === 'user' ? alpha(brand.primary, 0.3) : m.error ? alpha(signal.error, 0.25) : 'rgba(255,255,255,0.07)',
                whiteSpace: 'pre-wrap',
              }}>
                <Typography variant="body2" sx={{
                  lineHeight: 1.65
                }}>{m.text}</Typography>
              </Box>

              {m.retrieval && (m.retrieval.notes.length > 0 || m.retrieval.facts.length > 0) && (
                <Accordion disableGutters elevation={0} sx={{ mt: 1, border: '1px solid', borderColor: 'divider', borderRadius: '8px !important', '&:before': { display: 'none' } }}>
                  <AccordionSummary expandIcon={<ExpandMoreIcon />} sx={{ minHeight: 32, '& .MuiAccordionSummary-content': { my: 0.5 } }}>
                    <Typography variant="caption">
                      How this was grounded: {m.retrieval.mode}{m.retrieval.mode !== m.retrieval.requested_mode ? ` (asked for ${m.retrieval.requested_mode})` : ''} · {m.sources?.length ?? 0} options · {m.retrieval.facts.length} rules
                      {m.retrieval.timings_ms.llm ? ` · model ${Math.round(m.retrieval.timings_ms.llm / 100) / 10}s` : ''}
                    </Typography>
                  </AccordionSummary>
                  <AccordionDetails sx={{ pt: 0 }}>
                    {m.retrieval.notes.map((n, k) => <Alert key={k} severity="warning" sx={{ mb: 0.5, py: 0 }}>{n}</Alert>)}
                    {m.retrieval.facts.length > 0 && <Typography variant="overline">Rules the model was given</Typography>}
                    {m.retrieval.facts.map((f, k) => <Typography key={k} variant="caption" sx={{ display: 'block' }}>{f}</Typography>)}
                  </AccordionDetails>
                </Accordion>
              )}

              {m.sources && m.sources.length > 0 && (
                <Stack
                  direction="row"
                  sx={{
                    gap: 0.6,
                    mt: 1,
                    flexWrap: "wrap"
                  }}>
                  {m.sources.map((s, j) => (
                    <Tooltip key={j} title={`${s.section_title} · ${s.reason ? s.reason + ' · ' : ''}via ${s.retrieval_method}`}>
                      <Chip
                        icon={<LinkIcon sx={{ fontSize: 11 }} />}
                        label={s.option_title}
                        size="small"
                        sx={{ fontSize: 11, height: 20, bgcolor: surface.faint }}
                      />
                    </Tooltip>
                  ))}
                </Stack>
              )}
            </Box>
          </Box>
        ))}

        {loading && (
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
            <Box sx={{ width: 28, height: 28, borderRadius: '50%', bgcolor: alpha(brand.primary, 0.2), display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <SmartToyIcon sx={{ fontSize: 15, color: 'primary.light' }} />
            </Box>
            <Box sx={{ px: 2, py: 1.5, borderRadius: 2, bgcolor: surface.faint, border: `1px solid ${surface.hairline}` }}>
              <CircularProgress size={14} />
            </Box>
          </Box>
        )}
      </Box>

      <Divider sx={{ mb: 2, borderColor: 'divider' }} />
      <Stack direction="row" sx={{
        gap: 1.5
      }}>
        <TextField
          fullWidth multiline maxRows={4} size="small"
          placeholder="Ask about builds, synergies, drawback strategies…"
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(input) } }}
        />
        <Button
          variant="contained" disabled={!input.trim() || loading}
          onClick={() => send(input)}
          sx={{ alignSelf: 'flex-end', minWidth: 48, px: 1.5 }}
        >
          <SendIcon fontSize="small" />
        </Button>
      </Stack>
      <RetrievalLab open={labOpen} onClose={() => setLabOpen(false)} docId={selectedDoc} docName={docs.find(d => d.id === selectedDoc)?.name ?? ''}
        llmPlugin={model} initialQuery={[...messages].reverse().find(m => m.role === 'user')?.text} />
    </Box>
  );
}
