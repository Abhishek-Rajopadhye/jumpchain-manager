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
import axios from 'axios'

const api = axios.create({ baseURL: '/api' })

const AVATAR_COLORS = ['#7c4dff','#00bcd4','#4caf50','#ff9800','#f44336','#e91e63']

function CharCard({ char, onDelete, onSelect }: { char: any; onDelete: () => void; onSelect: () => void }) {
  const color = AVATAR_COLORS[char.name.charCodeAt(0) % AVATAR_COLORS.length]
  return (
    <Card
      onClick={onSelect}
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

        <Divider sx={{ my: 1.5, borderColor: 'rgba(255,255,255,0.06)' }} />

        <Stack
          direction="row"
          sx={{
            gap: 1,
            flexWrap: "wrap"
          }}>
          <Chip icon={<FlashOnIcon />} label="0 jumps" size="small" sx={{ fontSize: 10, height: 20 }} />
          <Chip icon={<AccountBalanceWalletIcon />} label="0 CP" size="small" sx={{ fontSize: 10, height: 20 }} />
          <Chip icon={<InventoryIcon />} label="0 items" size="small" sx={{ fontSize: 10, height: 20 }} />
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
  const [users, setUsers]   = useState<any[]>([])
  const [saving, setSaving] = useState(false)
  const [err, setErr]       = useState('')

  useEffect(() => {
    if (open) api.get('/users/').then(r => {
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
    } catch (e: any) {
      setErr(e.response?.data?.detail ?? 'Failed to create character')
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

function CharDetailDialog({ char, open, onClose }: { char: any; open: boolean; onClose: () => void }) {
  const navigate = useNavigate()
  const [currencies, setCurrencies] = useState<any[]>([])
  const [items, setItems]           = useState<any[]>([])
  const [history, setHistory]       = useState<any>(null)
  const [docs, setDocs]             = useState<any[]>([])
  const [selectedDoc, setSelectedDoc] = useState('')
  const [openingSession, setOpeningSession] = useState(false)

  useEffect(() => {
    if (!open || !char) return
    api.get(`/characters/${char.id}/currencies`).then(r => setCurrencies(r.data))
    api.get(`/characters/${char.id}/items`).then(r => setItems(r.data))
    api.get(`/characters/${char.id}/history`).then(r => setHistory(r.data))
    api.get('/documents/?status=parsed').then(r => setDocs(r.data))
  }, [open, char])

  const startJump = async () => {
    if (!selectedDoc) return
    setOpeningSession(true)
    const sess = await api.post('/sessions/', { character_id: char.id, doc_id: selectedDoc })
    setOpeningSession(false)
    onClose()
    navigate(`/jump/${sess.data.id}`)
  }

  if (!char) return null

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle component="div">
        <Stack
          direction="row"
          sx={{
            alignItems: "center",
            gap: 2
          }}>
          <Avatar sx={{ bgcolor: alpha('#7c4dff', 0.2), color: 'primary.light', fontWeight: 800 }}>
            {char.name[0].toUpperCase()}
          </Avatar>
          <Box>
            <Typography variant="h6" sx={{
              fontWeight: 700
            }}>{char.name}</Typography>
            <Typography variant="caption" sx={{
              color: "text.secondary"
            }}>{history?.completed_jumps ?? 0} jumps completed</Typography>
          </Box>
        </Stack>
      </DialogTitle>
      <DialogContent>
        <Grid container spacing={2}>
          {/* Currencies */}
          <Grid size={{ xs: 12, md: 6 }}>
            <Typography variant="subtitle2" sx={{
              mb: 1
            }}>Currency Wallets</Typography>
            {currencies.length === 0
              ? <Typography variant="body2" sx={{
              color: "text.disabled"
            }}>No currency earned yet.</Typography>
              : currencies.map(c => (
                <Box key={c.name} sx={{ mb: 1.5 }}>
                  <Stack
                    direction="row"
                    sx={{
                      justifyContent: "space-between",
                      mb: 0.4
                    }}>
                    <Typography variant="caption" sx={{
                      fontWeight: 600
                    }}>{c.name}</Typography>
                    <Typography variant="caption" sx={{
                      color: "primary.main"
                    }}>{c.available.toFixed(0)} left</Typography>
                  </Stack>
                  <Box sx={{ height: 6, borderRadius: 3, bgcolor: 'rgba(255,255,255,0.08)', overflow: 'hidden' }}>
                    <Box sx={{ height: '100%', width: `${Math.max(0, Math.min(100, (c.available / c.total) * 100))}%`, bgcolor: 'primary.main', borderRadius: 3 }} />
                  </Box>
                  <Typography variant="caption" sx={{
                    color: "text.secondary"
                  }}>{c.spent} spent of {c.total}</Typography>
                </Box>
              ))}
          </Grid>

          {/* Items */}
          <Grid size={{ xs: 12, md: 6 }}>
            <Typography variant="subtitle2" sx={{
              mb: 1
            }}>Inventory ({items.length})</Typography>
            <Box sx={{ maxHeight: 180, overflowY: 'auto' }}>
              {items.length === 0
                ? <Typography variant="body2" sx={{
                color: "text.disabled"
              }}>No items acquired yet.</Typography>
                : items.map(i => (
                  <Stack
                    key={i.id}
                    direction="row"
                    sx={{
                      alignItems: "center",
                      gap: 1,
                      mb: 0.8
                    }}>
                    <InventoryIcon sx={{ fontSize: 14, color: 'text.disabled' }} />
                    <Typography variant="body2" noWrap sx={{
                      flex: 1
                    }}>{i.name}</Typography>
                    {i.quantity > 1 && <Chip label={`×${i.quantity}`} size="small" sx={{ fontSize: 10, height: 16 }} />}
                  </Stack>
                ))}
            </Box>
          </Grid>

          {/* Start a jump */}
          <Grid size={12}>
            <Divider sx={{ mb: 2, borderColor: 'rgba(255,255,255,0.07)' }} />
            <Typography variant="subtitle2" sx={{
              mb: 1.5
            }}>Start a New Jump</Typography>
            {docs.length === 0
              ? <Alert severity="info">Upload and parse a document first to start a jump.</Alert>
              : (
                <Stack
                  direction="row"
                  sx={{
                    gap: 1.5,
                    flexWrap: "wrap"
                  }}>
                  <Select
                    size="small" value={selectedDoc} displayEmpty
                    onChange={e => setSelectedDoc(e.target.value)}
                    sx={{ minWidth: 240, flex: 1 }}
                    renderValue={v => v ? docs.find(d => d.id === v)?.name : 'Select a document…'}
                  >
                    {docs.map(d => <MenuItem key={d.id} value={d.id}>{d.name}</MenuItem>)}
                  </Select>
                  <Button
                    variant="contained" startIcon={openingSession ? <CircularProgress size={14} color="inherit" /> : <PlayArrowIcon />}
                    disabled={!selectedDoc || openingSession} onClick={startJump}
                  >
                    Start Jump
                  </Button>
                </Stack>
              )}
          </Grid>
        </Grid>
      </DialogContent>
    </Dialog>
  );
}

export default function Characters() {
  const [chars, setChars]       = useState<any[]>([])
  const [loading, setLoading]   = useState(true)
  const [createOpen, setCreateOpen] = useState(false)
  const [detailChar, setDetailChar] = useState<any>(null)

  const load = () => api.get('/characters/').then(r => setChars(r.data)).catch(() => {}).finally(() => setLoading(false))
  useEffect(() => { load() }, [])

  const handleDelete = async (id: string) => {
    await api.delete(`/characters/${id}`)
    setChars(prev => prev.filter(c => c.id !== id))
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
                <CharCard char={c} onDelete={() => handleDelete(c.id)} onSelect={() => setDetailChar(c)} />
              </Grid>
            ))}
          </Grid>
      }

      <CreateCharDialog open={createOpen} onClose={() => setCreateOpen(false)} onCreated={load} />
      <CharDetailDialog char={detailChar} open={!!detailChar} onClose={() => setDetailChar(null)} />
    </Box>
  );
}
