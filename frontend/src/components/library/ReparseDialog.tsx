import { useState } from 'react'
import { Box, Button, Dialog, DialogContent, DialogTitle, MenuItem, Select, Stack, Typography } from '@mui/material'
import { DocumentRow } from '../../api/jumpApi'
import StructurerSelect from './StructurerSelect'

export default function ReparseDialog({ doc, onClose, onConfirm }: {
  doc: DocumentRow | null; onClose: () => void; onConfirm: (parser: string, structurer: string, llm: string) => void
}) {
  const [parser, setParser] = useState('pymupdf')
  const [structurer, setStructurer] = useState('auto')
  const [llm, setLlm] = useState('')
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
          <StructurerSelect value={structurer} onChange={setStructurer} llm={llm} onLlmChange={setLlm} />
          <Button variant="contained" onClick={() => onConfirm(parser, structurer, llm)}>Re-parse</Button>
        </Stack>
      </DialogContent>
    </Dialog>
  )
}
