import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router'
import {
  Accordion, AccordionDetails, AccordionSummary, Alert, Avatar, Box, Button, Card, CardContent, Chip,
  CircularProgress, Divider, Grid, InputAdornment, MenuItem, Select, Stack, Tab, Tabs, TextField,
  Typography, alpha,
} from '@mui/material'
import ArrowBackIcon from '@mui/icons-material/ArrowBack'
import ExpandMoreIcon from '@mui/icons-material/ExpandMore'
import InventoryIcon from '@mui/icons-material/Inventory'
import PlayArrowIcon from '@mui/icons-material/PlayArrow'
import SearchIcon from '@mui/icons-material/Search'
import { CharacterOverview, DocumentRow, JumpHistoryEntry, JumpPick, characterApi } from '../api/jumpApi'
import { api, errorMessage } from '../api/client'
import { avatarColors, brand, signal, surface } from '../tokens'

const money = (m: Record<string, number>) =>
  Object.entries(m).filter(([, v]) => v).map(([k, v]) => `${Math.round(v * 100) / 100} ${k}`).join(', ') || '0'

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString() : '')

function Tile({ label, value, color }: { label: string; value: string | number; color: string }) {
  return (
    <Card sx={{ height: '100%' }}>
      <CardContent sx={{ p: 2, '&:last-child': { pb: 2 } }}>
        <Typography variant="h5" sx={{ fontWeight: 800, color }}>{value}</Typography>
        <Typography variant="caption">{label}</Typography>
      </CardContent>
    </Card>
  )
}

function PickRow({ pick, jump }: { pick: JumpPick; jump?: string }) {
  const price = pick.is_drawback
    ? `+${pick.list_price} ${pick.currency}`
    : pick.cost_paid > 0 ? `${pick.cost_paid} ${pick.currency}` : 'Free'
  return (
    <Box sx={{ py: 0.75 }}>
      <Stack direction="row" sx={{ justifyContent: 'space-between', gap: 2, alignItems: 'baseline' }}>
        <Typography variant="body2" sx={{ fontWeight: 600 }}>
          {pick.title}{pick.quantity > 1 ? ` ×${pick.quantity}` : ''}
          {jump && <Chip label={jump} size="small" variant="outlined" sx={{ ml: 1, height: 18, fontSize: 11 }} />}
        </Typography>
        <Typography variant="caption" sx={{ flexShrink: 0, color: pick.is_drawback ? 'success.main' : 'text.secondary' }}>
          {pick.discount_applied > 0 && !pick.is_drawback && `list ${pick.list_price} · `}{price}
        </Typography>
      </Stack>
      {pick.subsection && <Typography variant="caption" sx={{ display: 'block' }}>{pick.subsection}</Typography>}
      {pick.description && (
        <Typography variant="body2" sx={{ color: 'text.secondary', whiteSpace: 'pre-line', mt: 0.25 }}>{pick.description}</Typography>
      )}
    </Box>
  )
}

function JumpAccordion({ jump, index, onContinue }: { jump: JumpHistoryEntry; index: number; onContinue: () => void }) {
  const done = jump.status === 'completed'
  return (
    <Accordion disableGutters elevation={0} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: '8px !important', '&:before': { display: 'none' }, mb: 1.5 }}>
      <AccordionSummary expandIcon={<ExpandMoreIcon />} sx={{ '& .MuiAccordionSummary-content': { alignItems: 'center', gap: 1.5, flexWrap: 'wrap' } }}>
        <Typography variant="subtitle1" sx={{ fontWeight: 700 }}>{index + 1}. {jump.document_name}</Typography>
        <Chip size="small" label={done ? 'Completed' : 'In progress'} color={done ? 'success' : 'secondary'} variant="outlined" />
        <Typography variant="caption">
          {when(jump.started_at)}{done && jump.completed_at ? ` – ${when(jump.completed_at)}` : ''}
        </Typography>
        <Box sx={{ flex: 1 }} />
        <Typography variant="caption">
          spent {money(jump.spent)}{Object.keys(jump.gained).length > 0 && ` · gained ${money(jump.gained)}`} · {jump.selection_count} picks
        </Typography>
      </AccordionSummary>
      <AccordionDetails>
        {!done && (
          <Button size="small" variant="contained" startIcon={<PlayArrowIcon />} onClick={onContinue} sx={{ mb: 1.5 }}>
            Continue this jump
          </Button>
        )}
        {!jump.document_available && (
          <Alert severity="info" sx={{ mb: 1.5 }}>The parsed document is no longer available, so names and descriptions are shown as ids.</Alert>
        )}
        {jump.sections.length === 0 && <Typography variant="body2" sx={{ color: 'text.disabled' }}>Nothing picked in this jump.</Typography>}
        {jump.sections.map(sec => (
          <Box key={sec.title} sx={{ mb: 1.5 }}>
            <Typography variant="overline" sx={{ color: 'text.secondary' }}>{sec.title} ({sec.selections.length})</Typography>
            <Divider sx={{ mb: 0.5 }} />
            {sec.selections.map(p => <PickRow key={p.option_id} pick={p} />)}
          </Box>
        ))}
      </AccordionDetails>
    </Accordion>
  )
}

export default function CharacterDetail() {
  const { characterId = '' } = useParams<{ characterId: string }>()
  const navigate = useNavigate()
  const [data, setData] = useState<CharacterOverview | null>(null)
  const [failed, setFailed] = useState<string | null>(null)
  const [tab, setTab] = useState(0)
  const [perkFilter, setPerkFilter] = useState('')
  const [docs, setDocs] = useState<DocumentRow[]>([])
  const [selectedDoc, setSelectedDoc] = useState('')
  const [starting, setStarting] = useState(false)
  const [startErr, setStartErr] = useState('')

  useEffect(() => {
    let cancelled = false
    characterApi.getOverview(characterId)
      .then(d => { if (!cancelled) { setData(d); setFailed(null) } })
      .catch(e => { if (!cancelled) setFailed(e.response?.status === 404 ? 'Character not found.' : 'Could not load this character.') })
    api.get<DocumentRow[]>('/documents/?status=parsed').then(r => { if (!cancelled) setDocs(r.data) }).catch(() => {})
    return () => { cancelled = true }
  }, [characterId])

  const current = data && data.character.id === characterId ? data : null

  const perks = useMemo(() => {
    if (!current) return []
    const all = current.jumps.flatMap(j => j.sections.filter(s => s.type === 'perks')
      .flatMap(s => s.selections.filter(p => !p.is_drawback).map(p => ({ pick: p, jump: j.document_name, done: j.status === 'completed' }))))
    const q = perkFilter.trim().toLowerCase()
    return q ? all.filter(x => `${x.pick.title} ${x.pick.description} ${x.jump}`.toLowerCase().includes(q)) : all
  }, [current, perkFilter])

  const startJump = async () => {
    if (!selectedDoc) return
    setStarting(true); setStartErr('')
    try {
      const sess = await api.post('/sessions/', { character_id: characterId, doc_id: selectedDoc })
      navigate(`/jump/${sess.data.id}`)
    } catch (e) {
      setStartErr(errorMessage(e, 'Could not start the jump.'))
    } finally { setStarting(false) }
  }

  if (failed && !current) {
    return (
      <Box sx={{ p: 3 }}>
        <Alert severity="error" action={<Button color="inherit" size="small" onClick={() => navigate('/characters')}>Back</Button>}>{failed}</Alert>
      </Box>
    )
  }
  if (!current) {
    return <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}><CircularProgress /></Box>
  }

  const { character: ch, summary: s } = current
  const color = avatarColors[ch.name.charCodeAt(0) % avatarColors.length]
  const latest = current.jumps[current.jumps.length - 1]
  const inProgress = current.jumps.filter(j => j.status === 'in_progress')

  return (
    <Box sx={{ p: 3, maxWidth: 1200 }}>
      <Button size="small" startIcon={<ArrowBackIcon />} onClick={() => navigate('/characters')} sx={{ mb: 1.5 }}>Characters</Button>

      <Stack direction="row" spacing={2} sx={{ alignItems: 'center', mb: 3 }}>
        <Avatar sx={{ width: 64, height: 64, bgcolor: alpha(color, 0.2), color, fontWeight: 800, fontSize: 26 }}>{ch.name[0].toUpperCase()}</Avatar>
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="h4" sx={{ fontWeight: 800 }}>{ch.name}</Typography>
          {ch.description && <Typography sx={{ color: 'text.secondary' }}>{ch.description}</Typography>}
          {ch.notes && <Typography variant="body2" sx={{ color: 'text.secondary', whiteSpace: 'pre-line' }}>{ch.notes}</Typography>}
        </Box>
      </Stack>

      <Grid container spacing={1.5} sx={{ mb: 2.5 }}>
        {[
          { label: 'Jumps completed', value: s.completed_jumps, color: brand.primary },
          { label: 'CP available', value: Math.round(s.cp_available), color: brand.secondary },
          { label: 'Perks', value: s.perks, color: brand.primaryLight },
          { label: 'Items', value: s.items, color: signal.ok },
          { label: 'Companions', value: s.companions, color: signal.warn },
          { label: 'Drawbacks', value: s.drawbacks, color: signal.error },
        ].map(t => (
          <Grid key={t.label} size={{ xs: 6, sm: 4, md: 2 }}><Tile {...t} /></Grid>
        ))}
      </Grid>

      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2, '& .MuiTab-root': { textTransform: 'none' } }}>
        <Tab label="Overview" />
        <Tab label={`Jump history (${current.jumps.length})`} />
        <Tab label="Perks" />
        <Tab label={`Inventory (${current.items.length})`} />
      </Tabs>

      {tab === 0 && (
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, md: 6 }}>
            <Card><CardContent>
              <Typography variant="subtitle2" sx={{ mb: 1.5 }}>Currency wallets</Typography>
              {current.currencies.length === 0
                ? <Typography variant="body2" sx={{ color: 'text.disabled' }}>No currency earned yet.</Typography>
                : current.currencies.map(c => (
                  <Box key={c.name} sx={{ mb: 1.5 }}>
                    <Stack direction="row" sx={{ justifyContent: 'space-between', mb: 0.4 }}>
                      <Typography variant="caption" sx={{ fontWeight: 600 }}>{c.name}</Typography>
                      <Typography variant="caption" sx={{ color: 'primary.main' }}>{c.available.toFixed(0)} left</Typography>
                    </Stack>
                    <Box sx={{ height: 6, borderRadius: 3, bgcolor: surface.track, overflow: 'hidden' }}>
                      <Box sx={{ height: '100%', width: `${c.total > 0 ? Math.max(0, Math.min(100, (c.available / c.total) * 100)) : 0}%`, bgcolor: 'primary.main' }} />
                    </Box>
                    <Typography variant="caption">{c.spent} spent of {c.total}</Typography>
                  </Box>
                ))}
            </CardContent></Card>
          </Grid>

          <Grid size={{ xs: 12, md: 6 }}>
            <Card sx={{ height: '100%' }}><CardContent>
              <Typography variant="subtitle2" sx={{ mb: 1.5 }}>{latest ? 'Latest jump' : 'Jumps'}</Typography>
              {!latest
                ? <Typography variant="body2" sx={{ color: 'text.disabled' }}>No jumps yet. Start one below.</Typography>
                : (
                  <Box>
                    <Typography variant="body1" sx={{ fontWeight: 700 }}>{latest.document_name}</Typography>
                    <Typography variant="caption" sx={{ display: 'block', mb: 1 }}>
                      {latest.status === 'completed' ? `Completed ${when(latest.completed_at)}` : `In progress since ${when(latest.started_at)}`}
                      {' · '}{latest.selection_count} picks · spent {money(latest.spent)}
                    </Typography>
                    <Stack direction="row" sx={{ gap: 1 }}>
                      <Button size="small" variant="outlined" onClick={() => setTab(1)}>View history</Button>
                      {latest.status === 'in_progress' && (
                        <Button size="small" variant="contained" startIcon={<PlayArrowIcon />} onClick={() => navigate(`/jump/${latest.session_id}`)}>Continue</Button>
                      )}
                    </Stack>
                  </Box>
                )}
              {inProgress.length > 1 && (
                <Typography variant="caption" sx={{ display: 'block', mt: 1 }}>{inProgress.length} jumps are still in progress.</Typography>
              )}
            </CardContent></Card>
          </Grid>

          <Grid size={12}>
            <Card><CardContent>
              <Typography variant="subtitle2" sx={{ mb: 1.5 }}>Start a new jump</Typography>
              {startErr && <Alert severity="error" sx={{ mb: 1.5 }}>{startErr}</Alert>}
              {docs.length === 0
                ? <Alert severity="info">Upload and parse a document first to start a jump.</Alert>
                : (
                  <Stack direction="row" sx={{ gap: 1.5, flexWrap: 'wrap' }}>
                    <Select size="small" value={selectedDoc} displayEmpty onChange={e => setSelectedDoc(e.target.value)}
                      sx={{ minWidth: 240, flex: 1 }} renderValue={v => v ? docs.find(d => d.id === v)?.name : 'Select a document…'}>
                      {docs.map(d => <MenuItem key={d.id} value={d.id}>{d.name}</MenuItem>)}
                    </Select>
                    <Button variant="contained" disabled={!selectedDoc || starting} onClick={startJump}
                      startIcon={starting ? <CircularProgress size={14} color="inherit" /> : <PlayArrowIcon />}>Start Jump</Button>
                  </Stack>
                )}
            </CardContent></Card>
          </Grid>
        </Grid>
      )}

      {tab === 1 && (
        current.jumps.length === 0
          ? <Typography sx={{ color: 'text.secondary' }}>No jumps yet.</Typography>
          : current.jumps.map((j, i) => (
            <JumpAccordion key={j.session_id} jump={j} index={i} onContinue={() => navigate(`/jump/${j.session_id}`)} />
          ))
      )}

      {tab === 2 && (
        <Box>
          <TextField size="small" placeholder="Filter perks by name, description or jump…" value={perkFilter}
            onChange={e => setPerkFilter(e.target.value)} sx={{ width: 360, mb: 2 }}
            slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> } }} />
          {perks.length === 0
            ? <Typography sx={{ color: 'text.secondary' }}>{perkFilter ? 'No perks match.' : 'No perks picked yet.'}</Typography>
            : perks.map((x, i) => (
              <Box key={`${x.jump}-${x.pick.option_id}-${i}`} sx={{ borderBottom: '1px solid', borderColor: 'divider' }}>
                <PickRow pick={x.pick} jump={x.done ? x.jump : `${x.jump} (in progress)`} />
              </Box>
            ))}
        </Box>
      )}

      {tab === 3 && (
        current.items.length === 0
          ? <Typography sx={{ color: 'text.secondary' }}>No items acquired yet. Items, companions, bases and vehicles are added when a jump is completed.</Typography>
          : current.items.map(i => (
            <Box key={i.id} sx={{ py: 1, borderBottom: '1px solid', borderColor: 'divider' }}>
              <Stack direction="row" sx={{ alignItems: 'center', gap: 1 }}>
                <InventoryIcon sx={{ fontSize: 15, color: 'text.disabled' }} />
                <Typography variant="body2" sx={{ fontWeight: 600, flex: 1 }}>{i.name}</Typography>
                {i.quantity > 1 && <Chip label={`×${i.quantity}`} size="small" sx={{ height: 18, fontSize: 11 }} />}
              </Stack>
              {i.description && <Typography variant="body2" sx={{ color: 'text.secondary', whiteSpace: 'pre-line', mt: 0.25 }}>{i.description}</Typography>}
            </Box>
          ))
      )}
    </Box>
  )
}
