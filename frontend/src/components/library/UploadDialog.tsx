import { useRef, useState } from 'react'
import { Alert, Box, Button, CircularProgress, Dialog, DialogContent, DialogTitle, MenuItem, Select, Stack, TextField, Typography, alpha } from '@mui/material'
import UploadFileIcon from '@mui/icons-material/UploadFile'
import { api, errorMessage } from '../../api/client'
import { brand } from '../../tokens'
import StructurerSelect from './StructurerSelect'

export default function UploadDialog({ open, onClose, onSuccess }: { open: boolean; onClose: () => void; onSuccess: () => void }) {
  const [files, setFiles]     = useState<File[]>([])
  const [name, setName]       = useState('')
  const [docType, setDocType] = useState('jumpchain')
  const [parser, setParser]   = useState('pymupdf')
  const [structurer, setStructurer] = useState('auto')
  const [llm, setLlm]         = useState('')
  const [autoVision, setAutoVision] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [err, setErr]         = useState('')
  const inputRef = useRef<HTMLInputElement>(null)

  const isImage = (f: File) => f.type.startsWith('image/') || /\.(png|jpe?g|webp|gif|bmp|tiff?)$/i.test(f.name)
  const stem = (f: File) => f.name.replace(/\.[^.]+$/, '')

  // A PDF stands alone; images are merged, in the order chosen, into one document.
  const choose = (picked: File[]) => {
    if (picked.length === 0) return
    const pdf = picked.find(f => !isImage(f))
    const next = pdf ? [pdf] : picked
    setFiles(next)
    if (!name) setName(stem(next[0]))
    const allImages = next.every(isImage)
    if (allImages) { setStructurer('vision'); setAutoVision(true) }
    else if (autoVision) { setStructurer('auto'); setAutoVision(false) }
  }
  const imagesOnly = files.length > 0 && files.every(isImage)
  const totalKb = files.reduce((a, f) => a + f.size, 0) / 1024

  const handleSubmit = async () => {
    if (files.length === 0) return
    setUploading(true); setErr('')
    const form = new FormData()
    if (imagesOnly) files.forEach(f => form.append('files', f))
    else form.append('file', files[0])
    form.append('name', name || stem(files[0]))
    form.append('doc_type', docType)
    form.append('parser', parser)
    form.append('structurer', structurer)
    if (llm) form.append('llm', llm)
    try {
      await api.post('/documents/upload', form)
      onSuccess(); onClose()
      setFiles([]); setName(''); setErr(''); setLlm(''); setStructurer('auto'); setAutoVision(false)
    } catch (e) {
      setErr(errorMessage(e, 'Upload failed'))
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
            onDrop={e => { e.preventDefault(); choose(Array.from(e.dataTransfer.files)) }}
            sx={{
              border: '2px dashed', borderColor: files.length ? 'primary.main' : 'divider',
              borderRadius: 2, p: 3, textAlign: 'center', cursor: 'pointer',
              bgcolor: files.length ? alpha(brand.primary, 0.07) : 'transparent',
              transition: 'all 0.15s',
              '&:hover': { borderColor: 'primary.main', bgcolor: alpha(brand.primary, 0.05) },
            }}
          >
            <input ref={inputRef} type="file" accept=".pdf,image/*" multiple style={{ display: 'none' }}
              onChange={e => { choose(Array.from(e.target.files ?? [])); e.target.value = '' }} />
            <UploadFileIcon sx={{ fontSize: 36, color: files.length ? 'primary.main' : 'text.disabled', mb: 1 }} />
            <Typography variant="body2" color={files.length ? 'primary.light' : 'text.secondary'}>
              {files.length === 0 ? 'Click or drag a PDF or page images here'
                : files.length === 1 ? files[0].name : `${files.length} images, merged in this order`}
            </Typography>
            {files.length > 1 && (
              <Box component="ol" aria-label="Chosen images" sx={{ textAlign: 'left', display: 'inline-block', m: 0, mt: 0.5, pl: 2.5, maxHeight: 120, overflowY: 'auto' }}>
                {files.map((f, i) => <li key={i}><Typography variant="caption" sx={{ color: 'text.secondary' }}>{f.name}</Typography></li>)}
              </Box>
            )}
            {files.length > 0 && <Typography variant="caption" sx={{
              color: "text.secondary", display: 'block'
            }}>{totalKb.toFixed(0)} KB</Typography>}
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

          {autoVision && imagesOnly && (
            <Alert severity="info">
              These are images with no text layer, so “AI vision” was selected: a vision model reads each page.
            </Alert>
          )}
          <StructurerSelect value={structurer} onChange={v => { setStructurer(v); setAutoVision(false) }} llm={llm} onLlmChange={setLlm} />

          <Button variant="contained" disabled={files.length === 0 || uploading} onClick={handleSubmit}
            startIcon={uploading ? <CircularProgress size={14} color="inherit" /> : <UploadFileIcon />}>
            {uploading ? 'Uploading…' : 'Upload & Parse'}
          </Button>
        </Stack>
      </DialogContent>
    </Dialog>
  );
}
