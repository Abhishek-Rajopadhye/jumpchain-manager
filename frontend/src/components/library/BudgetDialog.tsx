import { useState } from 'react'
import { Alert, Button, Dialog, DialogContent, DialogTitle, Stack, TextField, Typography } from '@mui/material'
import { api, errorMessage } from '../../api/client'

export default function BudgetDialog({ docId, currency, current, onClose, onSaved }: {
  docId: string; currency: string; current: number; onClose: () => void; onSaved: (amount: number) => void
}) {
  const [amount, setAmount] = useState(String(current))
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState('')
  const save = async () => {
    setSaving(true); setErr('')
    try {
      const n = Number(amount)
      await api.put(`/documents/${docId}/budget`, { amount: n })
      onSaved(n); onClose()
    } catch (e) {
      setErr(errorMessage(e, 'Could not save the budget'))
    } finally { setSaving(false) }
  }
  return (
    <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>Starting budget</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Typography variant="body2" sx={{ color: 'text.secondary' }}>
            Points ({currency}) a character starts this jump with. Use this when the parser could not find the budget statement.
            Jumps already in progress keep the budget they were given.
          </Typography>
          {err && <Alert severity="error">{err}</Alert>}
          <TextField label={`Amount (${currency})`} type="number" size="small" value={amount} onChange={e => setAmount(e.target.value)}
            slotProps={{ htmlInput: { min: 0 } }} />
          <Button variant="contained" disabled={saving || amount === '' || Number(amount) < 0} onClick={save}>Save budget</Button>
        </Stack>
      </DialogContent>
    </Dialog>
  )
}
