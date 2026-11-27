import { useEffect, useRef, useState } from 'react'
import { Box, Button, CircularProgress, Grid, Stack, Tab, Tabs, TextField, Typography } from '@mui/material'
import UploadFileIcon from '@mui/icons-material/UploadFile'
import SearchIcon from '@mui/icons-material/Search'
import LibraryBooksIcon from '@mui/icons-material/LibraryBooks'
import { api, errorMessage } from '../api/client'
import { DocumentRow } from '../api/jumpApi'
import ConfirmDialog from '../components/ConfirmDialog'
import DocCard from '../components/library/DocCard'
import ReparseDialog from '../components/library/ReparseDialog'
import UploadDialog from '../components/library/UploadDialog'
import DocDetailDialog from '../components/library/DocDetailDialog'

export default function Library() {
  const [docs, setDocs]       = useState<DocumentRow[]>([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch]   = useState('')
  const [tab, setTab]         = useState(0)
  const [uploadOpen, setUploadOpen] = useState(false)
  const [detailDoc, setDetailDoc]   = useState<DocumentRow | null>(null)
  const [reparseDoc, setReparseDoc] = useState<DocumentRow | null>(null)
  const pollerRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const load = () => api.get<DocumentRow[]>('/documents/').then(r => setDocs(r.data)).catch(() => {}).finally(() => setLoading(false))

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

  const [deleteDoc, setDeleteDoc] = useState<DocumentRow | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [deleteErr, setDeleteErr] = useState('')

  const confirmDelete = async () => {
    if (!deleteDoc) return
    setDeleting(true); setDeleteErr('')
    try {
      await api.delete(`/documents/${deleteDoc.id}`)
      setDocs(prev => prev.filter(d => d.id !== deleteDoc.id))
      setDeleteDoc(null)
    } catch (e) {
      setDeleteErr(errorMessage(e, 'Could not delete this document.'))    // e.g. it is still used by a character's jump
    } finally { setDeleting(false) }
  }

  const handleReparse = async (id: string, parser: string, structurer: string, llm = '') => {
    const form = new FormData()
    form.append('parser', parser)
    form.append('structurer', structurer)
    if (llm) form.append('llm', llm)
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
              {search ? 'No documents match your search.' : 'No documents yet. Upload a CYOA PDF or page images to get started.'}
            </Typography>
            {!search && <Button variant="contained" startIcon={<UploadFileIcon />} onClick={() => setUploadOpen(true)}>Upload PDF</Button>}
          </Box>
        : <Grid container spacing={2}>
            {visible.map(doc => (
              <Grid key={doc.id} size={{ xs: 12, sm: 6, md: 4 }}>
                <DocCard
                  doc={doc}
                  onClick={() => setDetailDoc(doc)}
                  onDelete={() => { setDeleteErr(''); setDeleteDoc(doc) }}
                  onReparse={() => setReparseDoc(doc)}
                  onVision={() => handleReparse(doc.id, 'pymupdf', 'vision')}
                />
              </Grid>
            ))}
          </Grid>
      }

      <ConfirmDialog
        open={!!deleteDoc} busy={deleting} error={deleteErr}
        title={`Delete “${deleteDoc?.name ?? ''}”?`}
        body="This removes the document, its parsed data and its search index. It cannot be undone."
        onConfirm={confirmDelete} onCancel={() => setDeleteDoc(null)}
      />
      <UploadDialog open={uploadOpen} onClose={() => setUploadOpen(false)} onSuccess={load} />
      <DocDetailDialog doc={detailDoc} open={!!detailDoc} onClose={() => setDetailDoc(null)} />
      <ReparseDialog
        doc={reparseDoc}
        onClose={() => setReparseDoc(null)}
        onConfirm={(parser, structurer, llm) => { if (reparseDoc) handleReparse(reparseDoc.id, parser, structurer, llm); setReparseDoc(null) }}
      />
    </Box>
  );
}
