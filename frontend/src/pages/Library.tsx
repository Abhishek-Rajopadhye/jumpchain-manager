import { useEffect, useRef, useState } from 'react'
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Collapse,
  Dialog, DialogContent, DialogTitle, Grid, IconButton,
  LinearProgress, MenuItem, Select, Stack, Tab, Tabs, TextField,
  Tooltip, Typography, alpha,
} from '@mui/material'
import UploadFileIcon from '@mui/icons-material/UploadFile'
import RefreshIcon from '@mui/icons-material/Refresh'
import DeleteIcon from '@mui/icons-material/Delete'
import SearchIcon from '@mui/icons-material/Search'
import EditIcon from '@mui/icons-material/Edit'
import LibraryBooksIcon from '@mui/icons-material/LibraryBooks'
import CheckCircleIcon from '@mui/icons-material/CheckCircle'
import ErrorIcon from '@mui/icons-material/Error'
import PendingIcon from '@mui/icons-material/Pending'
import axios from 'axios'

const api = axios.create({ baseURL: '/api' })

const STATUS_META: Record<string, { color: string; icon: React.ReactNode; label: string }> = {
  parsed:  { color: '#4caf50', icon: <CheckCircleIcon sx={{ fontSize: 14 }} />, label: 'Parsed' },
  parsing: { color: '#ff9800', icon: <PendingIcon sx={{ fontSize: 14 }} />,     label: 'Parsing…' },
  pending: { color: '#8892a4', icon: <PendingIcon sx={{ fontSize: 14 }} />,     label: 'Pending' },
  failed:  { color: '#f44336', icon: <ErrorIcon sx={{ fontSize: 14 }} />,       label: 'Failed' },
}

function DocCard({ doc, onDelete, onReparse, onClick }: {
  doc: any; onDelete: () => void; onReparse: () => void; onClick: () => void
}) {
  const meta = STATUS_META[doc.status] ?? STATUS_META.pending
  return (
    <Card
      onClick={onClick}
      sx={{ cursor: 'pointer', transition: 'all 0.15s', '&:hover': { borderColor: 'primary.dark', boxShadow: '0 0 0 1px rgba(124,77,255,0.3)' } }}
    >
      <CardContent sx={{ p: 2 }}>
        <Stack direction="row" spacing={1.5} sx={{
          alignItems: "flex-start"
        }}>
          <Box sx={{
            width: 42, height: 42, borderRadius: '10px', flexShrink: 0,
            bgcolor: alpha('#7c4dff', 0.14),
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}>
            <LibraryBooksIcon sx={{ color: 'primary.light', fontSize: 20 }} />
          </Box>
          <Box
            sx={{
              flex: 1,
              minWidth: 0
            }}>
            <Typography variant="body2" noWrap title={doc.name} sx={{
              fontWeight: 700
            }}>{doc.name}</Typography>
            <Stack
              direction="row"
              sx={{
                alignItems: "center",
                gap: 0.8,
                mt: 0.4,
                flexWrap: "wrap"
              }}>
              <Chip
                label={doc.doc_type}
                size="small"
                sx={{ fontSize: 10, height: 16, bgcolor: alpha('#00bcd4', 0.12), color: '#00bcd4' }}
              />
              <Chip
                icon={meta.icon as any}
                label={meta.label}
                size="small"
                sx={{ fontSize: 10, height: 16, bgcolor: alpha(meta.color, 0.12), color: meta.color,
                  '& .MuiChip-icon': { color: meta.color, ml: '4px' } }}
              />
            </Stack>
            {doc.status === 'parsing' && <LinearProgress sx={{ mt: 1, height: 3 }} color="warning" />}
            {doc.parsed_at && (
              <Typography
                variant="caption"
                sx={{
                  color: "text.secondary",
                  mt: 0.5,
                  display: "block"
                }}>
                Parsed {new Date(doc.parsed_at).toLocaleDateString()}
              </Typography>
            )}
            {doc.error_msg && (
              <Typography
                variant="caption"
                noWrap
                title={doc.error_msg}
                sx={{
                  color: "error.main",
                  mt: 0.5,
                  display: "block"
                }}>
                {doc.error_msg}
              </Typography>
            )}
          </Box>
        </Stack>

        <Stack
          direction="row"
          sx={{
            justifyContent: "flex-end",
            gap: 0.5,
            mt: 1.5
          }}>
          <Tooltip title="Re-parse">
            <IconButton size="small" onClick={e => { e.stopPropagation(); onReparse() }}>
              <RefreshIcon sx={{ fontSize: 15 }} />
            </IconButton>
          </Tooltip>
          <Tooltip title="Delete">
            <IconButton size="small" color="error" onClick={e => { e.stopPropagation(); onDelete() }}>
              <DeleteIcon sx={{ fontSize: 15 }} />
            </IconButton>
          </Tooltip>
        </Stack>
      </CardContent>
    </Card>
  );
}

const STRUCTURER_HELP: Record<string, string> = {
  auto: "Uses the PDF's own formatting (bold titles, headings) when it has any, otherwise plain-text rules. Never calls an AI model.",
  layout: "Formatting only: fast, free and repeatable. Needs a text PDF with the PyMuPDF parser.",
  heuristic: "Plain-text rules for documents written like “[100 CP] Name”.",
  llm: 'An AI model reads the text and picks out the options. Use it for scanned PDFs or odd layouts. Slower; uses the AI provider set in Settings.',
}

function StructurerSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <Box>
      <Typography variant="caption" sx={{ color: 'text.secondary', mb: 0.5, display: 'block' }}>
        How to find the individual options
      </Typography>
      <Select size="small" fullWidth value={value} onChange={e => onChange(e.target.value)} inputProps={{ 'aria-label': 'Structuring' }}>
        <MenuItem value="auto">Auto (recommended)</MenuItem>
        <MenuItem value="layout">Layout / formatting</MenuItem>
        <MenuItem value="heuristic">Plain-text rules</MenuItem>
        <MenuItem value="llm">AI model (LLM)</MenuItem>
      </Select>
      <Typography variant="caption" sx={{ color: 'text.secondary', mt: 0.5, display: 'block' }}>
        {STRUCTURER_HELP[value]}
      </Typography>
    </Box>
  )
}

function ReparseDialog({ doc, onClose, onConfirm }: {
  doc: any; onClose: () => void; onConfirm: (parser: string, structurer: string) => void
}) {
  const [parser, setParser] = useState('pymupdf')
  const [structurer, setStructurer] = useState('auto')
  return (
    <Dialog open={!!doc} onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>Re-parse “{doc?.name}”</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Box>
            <Typography variant="caption" sx={{ color: 'text.secondary', mb: 0.5, display: 'block' }}>Parser</Typography>
            <Select size="small" fullWidth value={parser} onChange={e => setParser(e.target.value)}>
              <MenuItem value="pymupdf">PyMuPDF (fast)</MenuItem>
              <MenuItem value="tesseract">Tesseract (OCR)</MenuItem>
            </Select>
          </Box>
          <StructurerSelect value={structurer} onChange={setStructurer} />
          <Button variant="contained" onClick={() => onConfirm(parser, structurer)}>Re-parse</Button>
        </Stack>
      </DialogContent>
    </Dialog>
  )
}

function UploadDialog({ open, onClose, onSuccess }: { open: boolean; onClose: () => void; onSuccess: () => void }) {
  const [file, setFile]       = useState<File | null>(null)
  const [name, setName]       = useState('')
  const [docType, setDocType] = useState('jumpchain')
  const [parser, setParser]   = useState('pymupdf')
  const [structurer, setStructurer] = useState('auto')
  const [uploading, setUploading] = useState(false)
  const [err, setErr]         = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  const handleFile = (f: File) => { setFile(f); if (!name) setName(f.name.replace(/\.pdf$/i, '')) }

  const handleSubmit = async () => {
    if (!file) return
    setUploading(true); setErr('')
    const form = new FormData()
    form.append('file', file)
    form.append('name', name || file.name)
    form.append('doc_type', docType)
    form.append('parser', parser)
    form.append('structurer', structurer)
    try {
      await api.post('/documents/upload', form)
      onSuccess(); onClose()
      setFile(null); setName(''); setErr('')
    } catch (e: any) {
      setErr(e.response?.data?.detail ?? 'Upload failed')
    } finally {
      setUploading(false)
    }
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Upload Document</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{
          mt: 1
        }}>
          {err && <Alert severity="error">{err}</Alert>}

          {/* Drop zone */}
          <Box
            onClick={() => inputRef.current?.click()}
            onDragOver={e => e.preventDefault()}
            onDrop={e => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) handleFile(f) }}
            sx={{
              border: '2px dashed', borderColor: file ? 'primary.main' : 'divider',
              borderRadius: 2, p: 3, textAlign: 'center', cursor: 'pointer',
              bgcolor: file ? alpha('#7c4dff', 0.07) : 'transparent',
              transition: 'all 0.15s',
              '&:hover': { borderColor: 'primary.main', bgcolor: alpha('#7c4dff', 0.05) },
            }}
          >
            <input ref={inputRef} type="file" accept=".pdf" style={{ display: 'none' }}
              onChange={e => { const f = e.target.files?.[0]; if (f) handleFile(f) }} />
            <UploadFileIcon sx={{ fontSize: 36, color: file ? 'primary.main' : 'text.disabled', mb: 1 }} />
            <Typography variant="body2" color={file ? 'primary.light' : 'text.secondary'}>
              {file ? file.name : 'Click or drag a PDF here'}
            </Typography>
            {file && <Typography variant="caption" sx={{
              color: "text.secondary"
            }}>{(file.size / 1024).toFixed(0)} KB</Typography>}
          </Box>

          <TextField label="Display name" size="small" value={name} onChange={e => setName(e.target.value)} />

          <Stack direction="row" spacing={2}>
            <Box sx={{
              flex: 1
            }}>
              <Typography
                variant="caption"
                sx={{
                  color: "text.secondary",
                  mb: 0.5,
                  display: "block"
                }}>Document type</Typography>
              <Select size="small" fullWidth value={docType} onChange={e => setDocType(e.target.value)}>
                <MenuItem value="jumpchain">Jumpchain</MenuItem>
                <MenuItem value="cyoa">CYOA</MenuItem>
                <MenuItem value="persistent">Persistent</MenuItem>
              </Select>
            </Box>
            <Box sx={{
              flex: 1
            }}>
              <Typography
                variant="caption"
                sx={{
                  color: "text.secondary",
                  mb: 0.5,
                  display: "block"
                }}>Parser</Typography>
              <Select size="small" fullWidth value={parser} onChange={e => setParser(e.target.value)}>
                <MenuItem value="pymupdf">PyMuPDF (fast)</MenuItem>
                <MenuItem value="tesseract">Tesseract (OCR)</MenuItem>
              </Select>
            </Box>
          </Stack>

          <StructurerSelect value={structurer} onChange={setStructurer} />

          <Button variant="contained" disabled={!file || uploading} onClick={handleSubmit}
            startIcon={uploading ? <CircularProgress size={14} color="inherit" /> : <UploadFileIcon />}>
            {uploading ? 'Uploading…' : 'Upload & Parse'}
          </Button>
        </Stack>
      </DialogContent>
    </Dialog>
  );
}

function StipendDialog({ docId, section, mainCurrency, onClose, onSaved }: {
  docId: string; section: any; mainCurrency: string; onClose: () => void
  onSaved: (sectionId: string, amount: number, currency: string) => void
}) {
  const [amount, setAmount] = useState(String(section?.stipend ?? 0))
  const [currency, setCurrency] = useState(section?.stipend_currency || mainCurrency)
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState('')

  const save = async () => {
    setSaving(true); setErr('')
    try {
      const n = Number(amount)
      await api.put(`/documents/${docId}/sections/${section.id}/stipend`, { amount: n, currency })
      onSaved(section.id, n, currency.toUpperCase() === mainCurrency ? '' : currency.toUpperCase())
      onClose()
    } catch (e: any) {
      setErr(e.response?.data?.detail?.[0]?.msg ?? e.response?.data?.detail ?? 'Could not save the stipend')
    } finally { setSaving(false) }
  }

  return (
    <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>Stipend for “{section.title}”</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            Points that can only be spent on options in this section. They are used before the main budget; once they run
            out, purchases fall back to the main budget. Set 0 to remove it.
          </Typography>
          {err && <Alert severity="error">{String(err)}</Alert>}
          <Stack direction="row" spacing={2}>
            <TextField label="Amount" type="number" size="small" value={amount} onChange={e => setAmount(e.target.value)}
              slotProps={{ htmlInput: { min: 0 } }} sx={{ flex: 1 }} />
            <TextField label="Currency" size="small" value={currency} onChange={e => setCurrency(e.target.value)} sx={{ width: 110 }} />
          </Stack>
          <Button variant="contained" disabled={saving || amount === '' || Number(amount) < 0} onClick={save}>Save stipend</Button>
        </Stack>
      </DialogContent>
    </Dialog>
  )
}

function DocDetailDialog({ doc, open, onClose }: { doc: any; open: boolean; onClose: () => void }) {
  const [openSec, setOpenSec] = useState<string | null>(null)
  const [stipendFor, setStipendFor] = useState<any>(null)
  // Keyed by document id so switching documents never shows the previous one's data, and
  // state is only set from the request callbacks (not synchronously inside the effect).
  const [loaded, setLoaded] = useState<{ id: string; payload: any } | null>(null)

  useEffect(() => {
    if (!open || doc?.status !== 'parsed') return
    let cancelled = false
    api.get(`/documents/${doc.id}/data`)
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
              <Chip label={`${data.sections?.reduce((a: number, s: any) => a + s.options.length, 0)} options`} size="small" />
              {data.currencies?.map((c: any) => (
                <Chip key={c.name} label={`${c.starting_budget} ${c.name}`} size="small" color="primary" variant="outlined" />
              ))}
            </Stack>
            {data.parse_warnings?.length > 0 && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                {data.parse_warnings.map((w: string, i: number) => <div key={i}>{w}</div>)}
              </Alert>
            )}
            <Stack spacing={1}>
              {data.sections?.map((s: any) => (
                <Box key={s.id} sx={{ p: 1.5, borderRadius: 2, bgcolor: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.06)' }}>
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
                      <Chip label={s.type} size="small" sx={{ fontSize: 10, height: 16 }} />
                      <Chip label={`${s.options.length} options`} size="small" sx={{ fontSize: 10, height: 16 }} />
                      {s.stipend > 0 && (
                        <Chip label={`stipend ${s.stipend} ${s.stipend_currency || data.currencies?.[0]?.name || 'CP'}`}
                          size="small" color="success" variant="outlined" sx={{ fontSize: 10, height: 16 }} />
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
                      {s.options.map((o: any, i: number) => (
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
                sections: prev.payload.sections.map((x: any) => (x.id === id ? { ...x, stipend: amount, stipend_currency: currency } : x)),
              },
            }))}
        />
      )}
    </Dialog>
  );
}

export default function Library() {
  const [docs, setDocs]       = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch]   = useState('')
  const [tab, setTab]         = useState(0)
  const [uploadOpen, setUploadOpen] = useState(false)
  const [detailDoc, setDetailDoc]   = useState<any>(null)
  const [reparseDoc, setReparseDoc] = useState<any>(null)
  const pollerRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const load = () => api.get('/documents/').then(r => setDocs(r.data)).catch(() => {}).finally(() => setLoading(false))

  useEffect(() => {
    load()
    pollerRef.current = setInterval(() => {
      // Only poll if there's something processing
      setDocs(prev => {
        if (prev.some(d => ['pending', 'parsing'].includes(d.status))) load()
        return prev
      })
    }, 4000)
    return () => { if (pollerRef.current) clearInterval(pollerRef.current) }
  }, [])

  const handleDelete = async (id: string) => {
    await api.delete(`/documents/${id}`)
    setDocs(prev => prev.filter(d => d.id !== id))
  }

  const handleReparse = async (id: string, parser: string, structurer: string) => {
    const form = new FormData()
    form.append('parser', parser)
    form.append('structurer', structurer)
    await api.post(`/documents/${id}/reparse`, form)
    load()
  }

  const TABS = ['All', 'Parsed', 'Pending', 'Failed']
  const statusFilter: Record<number, string | null> = { 0: null, 1: 'parsed', 2: 'pending', 3: 'failed' }

  const visible = docs.filter(d => {
    const sf = statusFilter[tab]
    if (sf && d.status !== sf && !(sf === 'pending' && d.status === 'parsing')) return false
    if (search && !d.name.toLowerCase().includes(search.toLowerCase())) return false
    return true
  })

  return (
    <Box sx={{ p: 3, maxWidth: 1200 }}>
      <Stack
        direction="row"
        sx={{
          alignItems: "center",
          justifyContent: "space-between",
          mb: 3,
          flexWrap: "wrap",
          gap: 2
        }}>
        <Box>
          <Typography variant="h4" sx={{
            fontWeight: 800
          }}>Library</Typography>
          <Typography sx={{
            color: "text.secondary"
          }}>{docs.length} document{docs.length !== 1 ? 's' : ''}</Typography>
        </Box>
        <Button variant="contained" startIcon={<UploadFileIcon />} onClick={() => setUploadOpen(true)}>
          Upload PDF
        </Button>
      </Stack>

      <Stack
        direction="row"
        sx={{
          gap: 2,
          mb: 2.5,
          flexWrap: "wrap",
          alignItems: "center"
        }}>
        <TextField
          size="small" placeholder="Search documents…"
          value={search} onChange={e => setSearch(e.target.value)}
          sx={{ width: 260 }}
          slotProps={{
            input: { startAdornment: <SearchIcon sx={{ mr: 1, color: 'text.disabled', fontSize: 18 }} /> }
          }}
        />
        <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ '& .MuiTab-root': { fontSize: 12, minWidth: 60 } }}>
          {TABS.map(t => <Tab key={t} label={t} />)}
        </Tabs>
      </Stack>

      {loading
        ? <Box
        sx={{
          display: "flex",
          justifyContent: "center",
          py: 6
        }}><CircularProgress /></Box>
        : visible.length === 0
        ? <Box sx={{ textAlign: 'center', py: 8 }}>
            <LibraryBooksIcon sx={{ fontSize: 48, color: 'text.disabled', mb: 2 }} />
            <Typography
              sx={{
                color: "text.secondary",
                mb: 2
              }}>
              {search ? 'No documents match your search.' : 'No documents yet. Upload a CYOA PDF to get started.'}
            </Typography>
            {!search && <Button variant="contained" startIcon={<UploadFileIcon />} onClick={() => setUploadOpen(true)}>Upload PDF</Button>}
          </Box>
        : <Grid container spacing={2}>
            {visible.map(doc => (
              <Grid key={doc.id} size={{ xs: 12, sm: 6, md: 4 }}>
                <DocCard
                  doc={doc}
                  onClick={() => setDetailDoc(doc)}
                  onDelete={() => handleDelete(doc.id)}
                  onReparse={() => setReparseDoc(doc)}
                />
              </Grid>
            ))}
          </Grid>
      }

      <UploadDialog open={uploadOpen} onClose={() => setUploadOpen(false)} onSuccess={load} />
      <DocDetailDialog doc={detailDoc} open={!!detailDoc} onClose={() => setDetailDoc(null)} />
      <ReparseDialog
        doc={reparseDoc}
        onClose={() => setReparseDoc(null)}
        onConfirm={(parser, structurer) => { handleReparse(reparseDoc.id, parser, structurer); setReparseDoc(null) }}
      />
    </Box>
  );
}
