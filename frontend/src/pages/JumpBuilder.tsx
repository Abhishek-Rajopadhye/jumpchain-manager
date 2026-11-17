import { useEffect, useState } from 'react'
import { useParams, useNavigate } from 'react-router'
import {
  Alert, Box, Button, CircularProgress, Dialog, DialogContent, DialogTitle, Divider,
  IconButton, Snackbar, Stack, TextField, Tooltip, Typography,
} from '@mui/material'
import CheckIcon from '@mui/icons-material/Check'
import FilterListIcon from '@mui/icons-material/FilterList'
import RefreshIcon from '@mui/icons-material/Refresh'
import WarningIcon from '@mui/icons-material/Warning'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import { useJumpStore } from '../store/jumpStore'
import BudgetBar from '../components/jump/BudgetBar'
import SectionPanel from '../components/jump/SectionPanel'
import ViolationsPanel from '../components/jump/ViolationsPanel'
import { aiApi } from '../api/jumpApi'

const SECTION_TYPE_ORDER = ['origins', 'perks', 'items', 'transport', 'warehouse', 'companions', 'scenarios', 'drawbacks', 'general', 'stipend']

export default function JumpBuilder() {
  const { sessionId } = useParams<{ sessionId: string }>()
  const navigate = useNavigate()

  const { state, violations, loading, toggling, error, loadSession, toggleOption, checkViolations, completeSession, clearSession } = useJumpStore()

  const [filter, setFilter]       = useState('')
  const [snack, setSnack]         = useState<{ msg: string; sev: 'success' | 'error' } | null>(null)
  const [completing, setCompleting] = useState(false)
  const [expandAll, setExpandAll] = useState(false)
  const [critiqueOpen, setCritiqueOpen]   = useState(false)
  const [critiqueText, setCritiqueText]   = useState('')
  const [critiqueLoading, setCritiqueLoading] = useState(false)

  useEffect(() => {
    if (sessionId) loadSession(sessionId)
    return () => clearSession()
  }, [sessionId, loadSession, clearSession])

  const handleToggle = async (optionId: string) => {
    await toggleOption(optionId)
    if (error) setSnack({ msg: error, sev: 'error' })
  }

  const handleComplete = async () => {
    setCompleting(true)
    await checkViolations()
    const result = await completeSession()
    setCompleting(false)
    if (result) {
      setSnack({ msg: `Jump complete! ${result.items_added.length} item(s) added to inventory.`, sev: 'success' })
      setTimeout(() => navigate('/characters'), 1800)
    }
  }

  const handleCritique = async () => {
    if (!sessionId) return
    setCritiqueOpen(true)
    setCritiqueLoading(true)
    setCritiqueText('')
    try {
      const result = await aiApi.critique(sessionId)
      setCritiqueText(result.response)
    } catch (e: any) {
      setCritiqueText(e.response?.data?.detail ?? 'Could not reach the AI provider. Check your Settings configuration.')
    } finally {
      setCritiqueLoading(false)
    }
  }

  if (loading && !state) {
    return (
      <Box
        sx={{
          display: "flex",
          justifyContent: "center",
          alignItems: "center",
          minHeight: "60vh"
        }}>
        <CircularProgress />
      </Box>
    );
  }

  if (!state) {
    return <Alert severity="error">Session not found or document not parsed yet.</Alert>
  }

  // Sort sections
  const sortedSections = [...state.sections].sort((a, b) => {
    const ai = SECTION_TYPE_ORDER.indexOf(a.type)
    const bi = SECTION_TYPE_ORDER.indexOf(b.type)
    return (ai === -1 ? 99 : ai) - (bi === -1 ? 99 : bi)
  })

  // Filter options by search text
  const filterLower = filter.toLowerCase()
  const filteredOptions = filter
    ? state.option_states.filter(o => o.title.toLowerCase().includes(filterLower) || (o.description ?? '').toLowerCase().includes(filterLower))
    : state.option_states

  const selectedCount  = state.option_states.filter(o => o.selected).length
  const isCompleted    = state.status === 'completed'

  return (
    <Box sx={{ pb: 10 }}>
      {/* ── Budget Bar ──────────────────────────────────────────────── */}
      <BudgetBar currencies={state.currencies} stipends={state.stipends} />

      {/* ── Header ─────────────────────────────────────────────────── */}
      <Box sx={{ px: 3, pt: 2.5, pb: 1 }}>
        <Stack
          direction="row"
          sx={{
            alignItems: "center",
            justifyContent: "space-between",
            flexWrap: "wrap",
            gap: 1
          }}>
          <Box>
            <Typography variant="h5" sx={{
              fontWeight: 700
            }}>{state.document_name}</Typography>
            <Typography variant="body2" sx={{
              color: "text.secondary"
            }}>
              {selectedCount} option{selectedCount !== 1 ? 's' : ''} selected
              {isCompleted && ' · Completed'}
            </Typography>
          </Box>

          <Stack direction="row" spacing={1}>
            <Tooltip title="Refresh state">
              <IconButton onClick={() => loadSession(state.session_id)} size="small">
                <RefreshIcon />
              </IconButton>
            </Tooltip>
            <Tooltip title="Check violations">
              <IconButton onClick={checkViolations} size="small">
                <WarningIcon color={violations.length > 0 ? 'warning' : 'inherit'} />
              </IconButton>
            </Tooltip>
            {!isCompleted && (
              <Tooltip title="Ask AI to critique this build">
                <IconButton onClick={handleCritique} size="small">
                  <AutoAwesomeIcon sx={{ color: 'secondary.main' }} />
                </IconButton>
              </Tooltip>
            )}
            {!isCompleted && (
              <Button
                variant="contained"
                startIcon={completing ? <CircularProgress size={14} color="inherit" /> : <CheckIcon />}
                onClick={handleComplete}
                disabled={completing || loading}
                size="small"
              >
                Complete Jump
              </Button>
            )}
          </Stack>
        </Stack>

        {/* Search / filter */}
        <Stack direction="row" spacing={2} sx={{ mt: 2, alignItems: 'center', flexWrap: 'wrap' }}>
          <TextField
            placeholder="Filter by name or description…"
            size="small"
            value={filter}
            onChange={e => setFilter(e.target.value)}
            sx={{ width: 320 }}
            slotProps={{
              input: { startAdornment: <FilterListIcon sx={{ mr: 1, color: 'text.disabled' }} /> }
            }}
          />
          <Button size="small" variant="outlined" onClick={() => setExpandAll(v => !v)}>
            {expandAll ? 'Collapse long descriptions' : 'Expand all descriptions'}
          </Button>
        </Stack>
      </Box>

      <Divider sx={{ mb: 2 }} />

      {/* ── Violations ─────────────────────────────────────────────── */}
      {violations.length > 0 && (
        <Box sx={{ px: 3, mb: 1 }}>
          <ViolationsPanel violations={violations} />
        </Box>
      )}

      {/* ── Error snackbar ─────────────────────────────────────────── */}
      {error && !toggling && (
        <Box sx={{ px: 3, mb: 1 }}>
          <Alert severity="error" onClose={() => {}}>{error}</Alert>
        </Box>
      )}

      {/* ── Section panels ─────────────────────────────────────────── */}
      <Box sx={{ px: 3 }}>
        {sortedSections.map((section, i) => (
          <SectionPanel
            key={section.id}
            section={section}
            optionStates={filteredOptions}
            onToggle={handleToggle}
            togglingId={toggling}
            defaultExpanded={i < 3}
            stipend={state.stipends?.find(s => s.section_id === section.id)}
            expandAllDescriptions={expandAll}
          />
        ))}
      </Box>

      {/* ── AI Critique Dialog ─────────────────────────────────────── */}
      <Dialog open={critiqueOpen} onClose={() => setCritiqueOpen(false)} maxWidth="sm" fullWidth>
        <DialogTitle component="div">
          <Stack
            direction="row"
            sx={{
              alignItems: "center",
              gap: 1
            }}>
            <AutoAwesomeIcon sx={{ color: 'secondary.main', fontSize: 20 }} />
            <Typography variant="subtitle1" sx={{
              fontWeight: 700
            }}>AI Build Critique</Typography>
          </Stack>
        </DialogTitle>
        <DialogContent>
          {critiqueLoading
            ? <Box
            sx={{
              display: "flex",
              justifyContent: "center",
              py: 4
            }}><CircularProgress size={28} /></Box>
            : <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap', lineHeight: 1.7 }}>{critiqueText}</Typography>}
        </DialogContent>
      </Dialog>

      {/* ── Success snackbar ───────────────────────────────────────── */}
      <Snackbar
        open={!!snack}
        autoHideDuration={3000}
        onClose={() => setSnack(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      >
        <Alert severity={snack?.sev ?? 'info'} onClose={() => setSnack(null)} sx={{ width: '100%' }}>
          {snack?.msg}
        </Alert>
      </Snackbar>
    </Box>
  );
}
