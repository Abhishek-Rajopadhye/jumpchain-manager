import { Alert, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle } from '@mui/material'

interface Props {
  open: boolean
  title: string
  body: string
  confirmLabel?: string
  busy?: boolean
  error?: string
  onConfirm: () => void
  onCancel: () => void
}

/** Confirmation for destructive actions. Shows the server's reason when the action is refused. */
export default function ConfirmDialog({ open, title, body, confirmLabel = 'Delete', busy = false, error = '', onConfirm, onCancel }: Props) {
  return (
    <Dialog open={open} onClose={busy ? undefined : onCancel} maxWidth="xs" fullWidth>
      <DialogTitle>{title}</DialogTitle>
      <DialogContent>
        <DialogContentText>{body}</DialogContentText>
        {error && <Alert severity="error" sx={{ mt: 2 }}>{error}</Alert>}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button color="error" variant="contained" onClick={onConfirm} disabled={busy}
          startIcon={busy ? <CircularProgress size={14} color="inherit" /> : undefined}>{confirmLabel}</Button>
      </DialogActions>
    </Dialog>
  )
}
