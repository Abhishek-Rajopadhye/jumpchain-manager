import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import {
  Alert, Avatar, Box, Button, Card, CardContent, Chip,
  CircularProgress, Dialog, DialogContent, DialogTitle, Divider,
  Grid, IconButton, MenuItem, Select, Stack, TextField, Tooltip, Typography, alpha,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import PersonIcon from '@mui/icons-material/Person'
import FlashOnIcon from '@mui/icons-material/FlashOn'
import DeleteIcon from '@mui/icons-material/Delete'
import AccountBalanceWalletIcon from '@mui/icons-material/AccountBalanceWallet'
import InventoryIcon from '@mui/icons-material/Inventory'
import PlayArrowIcon from '@mui/icons-material/PlayArrow'
import { CharacterRow, CharacterSummary, UserRow } from '../api/jumpApi'
import { api, errorMessage } from '../api/client'
import { avatarColors } from '../tokens'
import { pressable } from '../a11y'
import ConfirmDialog from '../components/ConfirmDialog'

function CharCard({ char, onDelete, onSelect }: { char: CharacterRow; onDelete: () => void; onSelect: () => void }) {
  const color = avatarColors[char.name.charCodeAt(0) % avatarColors.length]
  const stats: Pick<CharacterSummary, 'completed_jumps' | 'cp_available' | 'items'> =
    char.summary ?? { completed_jumps: 0, cp_available: 0, items: 0 }
  return (
    <Card
      {...pressable(onSelect, { nested: true })}
      sx={{ cursor: 'pointer', transition: 'all 0.15s', '&:hover': { borderColor: alpha(color, 0.5), boxShadow: `0 0 0 1px ${alpha(color, 0.25)}` } }}
    >
      <CardContent sx={{ p: 2.5 }}>
        <Stack direction="row" spacing={2} sx={{
          alignItems: "flex-start"
        }}>
          <Avatar sx={{ width: 48, height: 48, bgcolor: alpha(color, 0.2), color, fontWeight: 800, fontSize: 18 }}>
            {char.name[0].toUpperCase()}
          </Avatar>
          <Box
            sx={{
              flex: 1,
              minWidth: 0
            }}>
            <Typography variant="subtitle1" noWrap sx={{
              fontWeight: 700
            }}>{char.name}</Typography>
            <Typography variant="caption" noWrap sx={{
              color: "text.secondary"
            }}>
              {char.description || 'No description'}
            </Typography>
          </Box>
          <Tooltip title="Delete character">
            <IconButton size="small" color="error" onClick={e => { e.stopPropagation(); onDelete() }}>
              <DeleteIcon sx={{ fontSize: 15 }} />
            </IconButton>
          </Tooltip>
        </Stack>

        <Divider sx={{ my: 1.5, borderColor: 'divider' }} />

        <Stack
          direction="row"
          sx={{
            gap: 1,
            flexWrap: "wrap"
          }}>
          <Chip icon={<FlashOnIcon />} label={`${stats.completed_jumps} ${stats.completed_jumps === 1 ? 'jump' : 'jumps'}`} size="small" sx={{ fontSize: 11, height: 20 }} />
          <Chip icon={<AccountBalanceWalletIcon />} label={`${Math.round(stats.cp_available)} CP`} size="small" sx={{ fontSize: 11, height: 20 }} />
          <Chip icon={<InventoryIcon />} label={`${stats.items} ${stats.items === 1 ? 'item' : 'items'}`} size="small" sx={{ fontSize: 11, height: 20 }} />
        </Stack>

        <Button
          fullWidth variant="outlined" size="small" startIcon={<PlayArrowIcon />}
          onClick={e => { e.stopPropagation(); onSelect() }}
          sx={{ mt: 1.5, fontSize: 12 }}
        >
          View Character
        </Button>
      </CardContent>
    </Card>
  );
}

function CreateCharDialog({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: () => void }) {
  const [name, setName]     = useState('')
  const [desc, setDesc]     = useState('')
  const [userId, setUserId] = useState('')
  const [users, setUsers]   = useState<UserRow[]>([])
  const [saving, setSaving] = useState(false)
  const [err, setErr]       = useState('')

  useEffect(() => {
    if (open) api.get<UserRow[]>('/users/').then(r => {
      setUsers(r.data)
      if (r.data.length > 0) setUserId(r.data[0].id)
    })
  }, [open])

  const handleSave = async () => {
    if (!name.trim()) return
    let uid = userId
    // Auto-create a default user if none exist
    if (!uid) {
      const u = await api.post('/users/', { username: 'default', display_name: 'Jumper' })
      uid = u.data.id
    }
    setSaving(true); setErr('')
    try {
      await api.post('/characters/', { user_id: uid, name: name.trim(), description: desc })
      onCreated(); onClose(); setName(''); setDesc('')
    } catch (e) {
      setErr(errorMessage(e, 'Failed to create character'))
    } finally { setSaving(false) }
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>New Character</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{
          mt: 1
        }}>
          {err && <Alert severity="error">{err}</Alert>}
          {users.length > 1 && (
            <Box>
              <Typography
                variant="caption"
                sx={{
                  color: "text.secondary",
                  mb: 0.5,
                  display: "block"
                }}>User</Typography>
              <Select size="small" fullWidth value={userId} onChange={e => setUserId(e.target.value)}>
                {users.map(u => <MenuItem key={u.id} value={u.id}>{u.display_name}</MenuItem>)}
              </Select>
            </Box>
          )}
          <TextField label="Name" size="small" value={name} onChange={e => setName(e.target.value)} autoFocus />
          <TextField label="Description (optional)" size="small" multiline rows={2} value={desc} onChange={e => setDesc(e.target.value)} />
          <Button variant="contained" disabled={!name.trim() || saving} onClick={handleSave}
            startIcon={saving ? <CircularProgress size={14} color="inherit" /> : <AddIcon />}>
            {saving ? 'Creating…' : 'Create Character'}
          </Button>
        </Stack>
      </DialogContent>
    </Dialog>
  );
}

export default function Characters() {
  const navigate = useNavigate()
  const [chars, setChars]       = useState<CharacterRow[]>([])
  const [loading, setLoading]   = useState(true)
  const [createOpen, setCreateOpen] = useState(false)

  const load = () => api.get<CharacterRow[]>('/characters/').then(r => setChars(r.data)).catch(() => {}).finally(() => setLoading(false))
  useEffect(() => { load() }, [])

  const [deleteChar, setDeleteChar] = useState<CharacterRow | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [deleteErr, setDeleteErr] = useState('')

  const confirmDelete = async () => {
    if (!deleteChar) return
    setDeleting(true); setDeleteErr('')
    try {
      await api.delete(`/characters/${deleteChar.id}`)
      setChars(prev => prev.filter(c => c.id !== deleteChar.id))
      setDeleteChar(null)
    } catch (e) {
      setDeleteErr(errorMessage(e, 'Could not delete this character.'))
    } finally { setDeleting(false) }
  }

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
          }}>Characters</Typography>
          <Typography sx={{
            color: "text.secondary"
          }}>{chars.length} jumper{chars.length !== 1 ? 's' : ''}</Typography>
        </Box>
        <Button variant="contained" startIcon={<AddIcon />} onClick={() => setCreateOpen(true)}>New Character</Button>
      </Stack>

      {loading
        ? <Box
        sx={{
          display: "flex",
          justifyContent: "center",
          py: 6
        }}><CircularProgress /></Box>
        : chars.length === 0
        ? <Box sx={{ textAlign: 'center', py: 8 }}>
            <PersonIcon sx={{ fontSize: 52, color: 'text.disabled', mb: 2 }} />
            <Typography
              sx={{
                color: "text.secondary",
                mb: 2
              }}>No characters yet. Create one to start jumping.</Typography>
            <Button variant="contained" startIcon={<AddIcon />} onClick={() => setCreateOpen(true)}>Create Character</Button>
          </Box>
        : <Grid container spacing={2}>
            {chars.map(c => (
              <Grid key={c.id} size={{ xs: 12, sm: 6, md: 4 }}>
                <CharCard char={c} onDelete={() => { setDeleteErr(''); setDeleteChar(c) }} onSelect={() => navigate(`/characters/${c.id}`)} />
              </Grid>
            ))}
          </Grid>
      }

      <ConfirmDialog
        open={!!deleteChar} busy={deleting} error={deleteErr}
        title={`Delete ${deleteChar?.name ?? 'this character'}?`}
        body="This permanently removes the character with all of their jumps, wallets and inventory. It cannot be undone."
        onConfirm={confirmDelete} onCancel={() => setDeleteChar(null)}
      />
      <CreateCharDialog open={createOpen} onClose={() => setCreateOpen(false)} onCreated={load} />
    </Box>
  );
}
