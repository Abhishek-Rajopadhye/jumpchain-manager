import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { Alert, Box, Button, Chip, CircularProgress, Collapse, Dialog, DialogContent, DialogTitle, IconButton, Stack, Typography } from '@mui/material'
import EditIcon from '@mui/icons-material/Edit'
import HubIcon from '@mui/icons-material/Hub'
import { api } from '../../api/client'
import { DocumentRow, ParsedDocView, ParsedSectionView } from '../../api/jumpApi'
import { surface } from '../../tokens'
import BudgetDialog from './BudgetDialog'
import StipendDialog from './StipendDialog'

export default function DocDetailDialog({ doc, open, onClose }: { doc: DocumentRow | null; open: boolean; onClose: () => void }) {
  const [openSec, setOpenSec] = useState<string | null>(null)
  const [stipendFor, setStipendFor] = useState<ParsedSectionView | null>(null)
  const [editBudget, setEditBudget] = useState(false)
  const navigate = useNavigate()
  // Keyed by document id so switching documents never shows the previous one's data, and
  // state is only set from the request callbacks (not synchronously inside the effect).
  const [loaded, setLoaded] = useState<{ id: string; payload: ParsedDocView | null } | null>(null)

  useEffect(() => {
    if (!open || doc?.status !== 'parsed') return
    let cancelled = false
    api.get<ParsedDocView>(`/documents/${doc.id}/data`)
      .then(r => { if (!cancelled) setLoaded({ id: doc.id, payload: r.data }) })
      .catch(() => { if (!cancelled) setLoaded({ id: doc.id, payload: null }) })
    return () => { cancelled = true }
  }, [open, doc])

  const settled = !!(loaded && doc && loaded.id === doc.id)
  const data    = settled ? loaded!.payload : null
  const loading = open && doc?.status === 'parsed' && !settled

  if (!doc) return null
  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle component="div">
        <Typography variant="h6" sx={{
          fontWeight: 700
        }}>{doc.name}</Typography>
        <Typography variant="caption" sx={{
          color: "text.secondary"
        }}>{doc.doc_type} · {doc.parser_used ?? 'not parsed'}</Typography>
        {doc.status === 'parsed' && (
          <Button size="small" startIcon={<HubIcon sx={{ fontSize: 16 }} />} sx={{ ml: 2 }}
            onClick={() => { onClose(); navigate(`/graph?doc=${doc.id}`) }}>View graph</Button>
        )}
      </DialogTitle>
      <DialogContent>
        {loading && <CircularProgress size={24} />}
        {data && (
          <Box>
            <Stack
              direction="row"
              sx={{
                gap: 2,
                mb: 2,
                flexWrap: "wrap"
              }}>
              <Chip label={`${data.raw_page_count} pages`} size="small" />
              <Chip label={`${data.sections?.length ?? 0} sections`} size="small" />
              <Chip label={`${data.sections?.reduce((a: number, s) => a + s.options.length, 0)} options`} size="small" />
              {data.currencies?.map((c, i) => (
                <Chip key={c.name} label={`${c.starting_budget} ${c.name}`} size="small" color="primary" variant="outlined"
                  onDelete={i === 0 ? () => setEditBudget(true) : undefined}
                  deleteIcon={i === 0 ? <EditIcon aria-label="Edit starting budget" /> : undefined} />
              ))}
            </Stack>
            {(data.parse_warnings?.length ?? 0) > 0 && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                {data.parse_warnings?.map((w, i) => <div key={i}>{w}</div>)}
              </Alert>
            )}
            <Stack spacing={1}>
              {data.sections?.map(s => (
                <Box key={s.id} sx={{ p: 1.5, borderRadius: 2, bgcolor: surface.faint, border: `1px solid ${surface.hairline}` }}>
                  <Stack
                    onClick={() => s.options.length > 0 && setOpenSec(openSec === s.id ? null : s.id)}
                    role={s.options.length > 0 ? 'button' : undefined}
                    direction="row"
                    sx={{
                      alignItems: "center",
                      justifyContent: "space-between"
                    }}>
                    <Typography variant="body2" sx={{
                      fontWeight: 700
                    }}>{s.title}</Typography>
                    <Stack direction="row" sx={{
                      gap: 0.5
                    }}>
                      <Chip label={s.type} size="small" sx={{ fontSize: 11, height: 18 }} />
                      <Chip label={`${s.options.length} options`} size="small" sx={{ fontSize: 11, height: 18 }} />
                      {(s.stipend ?? 0) > 0 && (
                        <Chip label={`stipend ${s.stipend} ${s.stipend_currency || data.currencies?.[0]?.name || 'CP'}`}
                          size="small" color="success" variant="outlined" sx={{ fontSize: 11, height: 18 }} />
                      )}
                      {s.options.length > 0 && (
                        <IconButton size="small" aria-label={`Edit stipend for ${s.title}`} sx={{ p: 0.25 }}
                          onClick={e => { e.stopPropagation(); setStipendFor(s) }}>
                          <EditIcon sx={{ fontSize: 13 }} />
                        </IconButton>
                      )}
                    </Stack>
                  </Stack>
                  <Collapse in={openSec === s.id} unmountOnExit>
                    <Box sx={{ mt: 1, maxHeight: 280, overflowY: 'auto' }}>
                      {s.options.map((o, i) => (
                        <Box key={o.id} sx={{ pt: o.subsection && o.subsection !== s.options[i - 1]?.subsection ? 1 : 0 }}>
                          {o.subsection && o.subsection !== s.options[i - 1]?.subsection && (
                            <Typography variant="overline" sx={{ color: 'text.secondary', display: 'block', lineHeight: 1.6 }}>{o.subsection}</Typography>
                          )}
                          <Stack direction="row" sx={{ justifyContent: 'space-between', gap: 2, py: 0.25 }}>
                            <Typography variant="body2" noWrap title={o.title}>{o.title}</Typography>
                            <Typography variant="caption" sx={{ color: o.is_drawback ? 'success.main' : 'text.secondary', flexShrink: 0 }}>
                              {o.is_free ? 'Free' : `${o.is_drawback ? '+' : ''}${o.cost} ${o.currency}`}
                              {o.annotation ? ` · ${o.annotation}` : ''}
                            </Typography>
                          </Stack>
                        </Box>
                      ))}
                    </Box>
                  </Collapse>
                </Box>
              ))}
            </Stack>
          </Box>
        )}
        {!loading && !data && doc.status !== 'parsed' && (
          <Typography variant="body2" sx={{
            color: "text.secondary"
          }}>Document is {doc.status} — no data to preview yet.</Typography>
        )}
      </DialogContent>
      {editBudget && data?.currencies?.[0] && (
        <BudgetDialog
          docId={doc.id} currency={data.currencies[0].name} current={data.currencies[0].starting_budget}
          onClose={() => setEditBudget(false)}
          onSaved={amount => setLoaded(prev => prev && prev.payload && ({
            ...prev,
            payload: {
              ...prev.payload,
              currencies: prev.payload.currencies?.map((c, i) => (i === 0 ? { ...c, starting_budget: amount } : c)),
              parse_warnings: prev.payload.parse_warnings?.filter(w => !w.includes('starting-budget statement')),
            },
          }))}
        />
      )}
      {stipendFor && (
        <StipendDialog
          key={stipendFor.id}
          docId={doc.id}
          section={stipendFor}
          mainCurrency={data?.currencies?.[0]?.name || 'CP'}
          onClose={() => setStipendFor(null)}
          onSaved={(id, amount, currency) =>
            setLoaded(prev => prev && ({
              ...prev,
              payload: prev.payload && {
                ...prev.payload,
                sections: (prev.payload.sections ?? []).map(x => (x.id === id ? { ...x, stipend: amount, stipend_currency: currency } : x)),
              },
            }))}
        />
      )}
    </Dialog>
  );
}
