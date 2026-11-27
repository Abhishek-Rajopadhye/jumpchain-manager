import { useState } from 'react'
import { Alert, Button, Dialog, DialogContent, DialogTitle, Stack, TextField, Typography } from '@mui/material'
import { api, errorMessage } from '../../api/client'
import { ParsedSectionView } from '../../api/jumpApi'

export default function StipendDialog({ docId, section, mainCurrency, onClose, onSaved }: {
  docId: string; section: ParsedSectionView; mainCurrency: string; onClose: () => void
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
    } catch (e) {
      setErr(errorMessage(e, 'Could not save the stipend'))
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
